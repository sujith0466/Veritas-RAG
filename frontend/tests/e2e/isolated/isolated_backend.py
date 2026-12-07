"""Isolated FastAPI ASGI server for Playwright E2E verification.

Runs against disposable `raguard_db_e2e_verify`, Redis DB 15, Qdrant `raguard_e2e_` prefix,
and temporary local storage. Uses deterministic in-process embeddings/reranker/LLM doubles
so E2E runs cleanly on an 8 GB host without loading 2+ GB neural weights or paid APIs.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_env_with_e2e_overrides() -> None:
    env_file = REPO_ROOT / ".env"
    base_env: dict[str, str] = {}
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            base_env[k.strip()] = v.strip().strip('"').strip("'")

    for k, v in base_env.items():
        os.environ.setdefault(k, v)

    e2e_db = os.environ["E2E_DB_NAME"]
    e2e_storage = os.environ["E2E_STORAGE_DIR"]

    def _rewrite_db(url: str) -> str:
        if "/raguard_db" in url:
            return url.replace("/raguard_db", f"/{e2e_db}")
        return url

    if "DATABASE_URL" in os.environ:
        os.environ["DATABASE_URL"] = _rewrite_db(os.environ["DATABASE_URL"])
    if "ALEMBIC_DATABASE_URL" in os.environ:
        os.environ["ALEMBIC_DATABASE_URL"] = _rewrite_db(os.environ["ALEMBIC_DATABASE_URL"])

    os.environ["ENVIRONMENT"] = "development"
    os.environ["COOKIE_SECURE"] = "false"
    os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/15"
    os.environ["CELERY_BROKER_URL"] = "redis://127.0.0.1:6379/15"
    os.environ["CELERY_RESULT_BACKEND"] = "redis://127.0.0.1:6379/15"
    os.environ["COLLECTION_PREFIX"] = "raguard_e2e_"
    os.environ["USE_SHARED_VECTOR_COLLECTION"] = "false"
    os.environ["STORAGE_PROVIDER"] = "local"
    os.environ["LOCAL_STORAGE_PATH"] = e2e_storage
    os.environ["QDRANT_URL"] = "http://127.0.0.1:6333"
    os.environ["DEFAULT_EMBEDDING_PROVIDER"] = "local"
    os.environ["LOCAL_EMBEDDING_MODEL"] = "all-MiniLM-L6-v2"
    os.environ["ENABLE_TOKEN_AWARE_CHUNKING"] = "true"


def _deterministic_vector(text: str, dim: int = 384) -> list[float]:
    seed = hashlib.sha256(text.encode("utf-8", errors="replace")).digest()
    vals = []
    for i in range(dim):
        b = seed[i % len(seed)]
        vals.append(((b ^ ((i * 31) & 0xFF)) / 127.5) - 1.0)
    norm = sum(v * v for v in vals) ** 0.5 or 1.0
    return [v / norm for v in vals]


def _install_isolated_hooks() -> None:
    from backend.ai.manager import LLMProviderManager
    from backend.database.engine import get_session_factory
    from backend.database.rls import reset_rls_context, set_rls_context
    from backend.document.models.document import Document
    from backend.document.models.job import DispatchState
    from backend.document.models.status import DocumentStatus
    from backend.document.services.job_dispatcher import DispatchResult, JobDispatcher
    from backend.document.workers.ingestion import _do_process_job
    from backend.modules.chunking.repositories.chunk_repository import DocumentChunkRepository
    from backend.modules.chunking.workers.tasks import _async_process_chunking
    from backend.modules.embedding.models.chunk_embedding import ChunkEmbedding
    from backend.modules.embedding.providers.local_provider import LocalEmbeddingProvider
    from backend.modules.embedding.repositories.embedding_repository import EmbeddingRepository
    from backend.modules.retrieval.providers.reranker.local_reranker import LocalCrossEncoderProvider
    from backend.modules.retrieval.services.bm25_manager import SparseIndexManager
    from backend.modules.vector.services.vector_service import VectorStorageService

    _bg_tasks: set[asyncio.Task[Any]] = set()

    async def _run_pipeline_in_process(job_id: str, doc_id: uuid.UUID, ver_id: uuid.UUID | None) -> None:
        from backend.document.models.job import ProcessingJob

        sf = get_session_factory()
        tenant_id = ""
        for _ in range(50):
            bypass_tok = set_rls_context(bypass=True)
            try:
                async with sf() as pre_sess:
                    doc_row = await pre_sess.get(Document, doc_id)
                    job_row = await pre_sess.get(ProcessingJob, uuid.UUID(job_id))
                    if doc_row and job_row:
                        tenant_id = str(doc_row.tenant_id)
                        ver_id = ver_id or doc_row.latest_version_id
                        break
            finally:
                reset_rls_context(bypass_tok)
            await asyncio.sleep(0.1)
        if not tenant_id or not ver_id:
            return
        rls_tok = set_rls_context(tenant_id=tenant_id)
        try:
            await _do_process_job(None, job_id, sf)
            async with sf() as check_sess:
                doc_row = await check_sess.get(Document, doc_id)
                if not doc_row or doc_row.status in (DocumentStatus.FAILED, DocumentStatus.DELETED):
                    return

            await _async_process_chunking(None, tenant_id, doc_id, ver_id, None, 1000, 200)

            async with sf() as emb_sess:
                chunk_repo = DocumentChunkRepository(emb_sess)
                chunks = await chunk_repo.get_chunks_by_version(tenant_id, ver_id, skip=0, limit=500)
                emb_repo = EmbeddingRepository(emb_sess)
                for ch in chunks:
                    vec = _deterministic_vector(ch.content, 384)
                    emb = ChunkEmbedding(
                        id=uuid.uuid4(),
                        tenant_id=tenant_id,
                        chunk_id=ch.id,
                        document_version_id=ver_id,
                        content_hash=ch.content_hash,
                        provider="local",
                        model_name="all-MiniLM-L6-v2",
                        dimension=384,
                        embedding_vector=vec,
                    )
                    emb_sess.add(emb)
                await emb_sess.flush()
                if chunks:
                    await emb_repo.mark_chunks_as_embedded([c.id for c in chunks], tenant_id)
                await emb_sess.commit()

            async with sf() as vec_sess:
                vec_svc = VectorStorageService(vec_sess)
                await vec_svc.sync_document_vectors(
                    document_id=doc_id,
                    document_version_id=ver_id,
                    tenant_id=tenant_id,
                )
                doc_row = await vec_sess.get(Document, doc_id)
                if doc_row and doc_row.status != DocumentStatus.FAILED:
                    doc_row.status = DocumentStatus.READY
                await vec_sess.commit()

            try:
                await SparseIndexManager.get_instance().invalidate_tenant(tenant_id)
            except Exception:
                pass
        except Exception as exc:
            print(f"[E2E-PIPELINE-ERR] doc={doc_id} err={exc!r}", flush=True)
            try:
                async with sf() as fail_sess:
                    doc_row = await fail_sess.get(Document, doc_id)
                    if doc_row and doc_row.status != DocumentStatus.READY:
                        doc_row.status = DocumentStatus.FAILED
                        await fail_sess.commit()
            except Exception:
                pass
        finally:
            reset_rls_context(rls_tok)

    async def _e2e_dispatch_job(
        job: Any,
        session: Any = None,
        queue: str = "ingestion",
        force: bool = False,
        correlation_id: str | None = None,
    ) -> DispatchResult:
        task = asyncio.create_task(
            _run_pipeline_in_process(
                str(job.id),
                job.document_id,
                job.version_id,
            )
        )
        _bg_tasks.add(task)
        task.add_done_callback(_bg_tasks.discard)
        return DispatchResult(
            success=True,
            task_id=f"e2e-{job.id}",
            dispatch_state=DispatchState.DISPATCHED.value,
        )

    JobDispatcher.dispatch_job = staticmethod(_e2e_dispatch_job)  # type: ignore[method-assign]

    async def _fake_embed_docs(self: Any, texts: list[str]) -> list[list[float]]:
        return [_deterministic_vector(t, 384) for t in texts]

    async def _fake_embed_query(self: Any, text: str) -> list[float]:
        return _deterministic_vector(text, 384)

    LocalEmbeddingProvider.embed_documents = _fake_embed_docs  # type: ignore[method-assign]
    LocalEmbeddingProvider.embed_query = _fake_embed_query  # type: ignore[method-assign]

    async def _fake_rerank(self: Any, query: str, documents: list[str], top_k: int | None = None) -> list[tuple[int, float]]:
        q_terms = {w.lower() for w in query.split() if len(w) >= 3}
        scored = []
        for idx, doc in enumerate(documents):
            dl = doc.lower()
            hits = sum(1 for t in q_terms if t in dl)
            scored.append((idx, 0.9 if hits > 0 else 0.1))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k] if top_k else scored

    LocalCrossEncoderProvider.rerank = _fake_rerank  # type: ignore[method-assign]

    async def _fake_llm_stream(self: Any, prompt: str, **kwargs: Any):
        lower = prompt.lower()
        if "moon_cheese_xyz_999" in lower or "mars_unicorns_404" in lower:
            text = "I do not have sufficient evidence in the provided documents to answer that question."
        else:
            text = "Based on the indexed workspace knowledge base, the verified policy specifies strict compliance [1]."
        for token in text.split(" "):
            yield token + " "

    async def _fake_llm_generate(self: Any, prompt: Any, **kwargs: Any) -> Any:
        from backend.ai.interfaces.llm_provider import LLMResponse

        text_prompt = getattr(prompt, "prompt", prompt)
        lower = str(text_prompt).lower()
        if "topic title" in lower:
            content = "Veritas E2E Policy Summary"
        elif "moon_cheese_xyz_999" in lower:
            content = "I do not have sufficient evidence in the provided documents to answer that question."
        else:
            content = "Based on the indexed workspace knowledge base, the verified policy specifies strict compliance [1]."

        if hasattr(prompt, "prompt"):
            return LLMResponse(
                content=content,
                input_tokens=16,
                output_tokens=6,
                model_used="e2e-mock",
            )
        return content

    LLMProviderManager.generate_stream = _fake_llm_stream  # type: ignore[method-assign]
    LLMProviderManager.generate = _fake_llm_generate  # type: ignore[method-assign]


if __name__ == "__main__":
    _load_env_with_e2e_overrides()
    _install_isolated_hooks()
    import uvicorn
    from backend.main import app

    uvicorn.run(app, host="127.0.0.1", port=18000, log_level="warning")
