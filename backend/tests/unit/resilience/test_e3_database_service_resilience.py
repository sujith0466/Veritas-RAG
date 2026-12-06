"""Enterprise-3 Database, Service & Data Integrity Regression Tests (Docker-free)."""

from __future__ import annotations

import importlib
import inspect
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from backend.cache.manager import CacheManager
from backend.cache.streams import StreamManager
from backend.core.dependencies.database import get_db, get_workspace_management_service
from backend.core.security.jwt import JWTService, TokenStoreUnavailableError
from backend.database.engine import is_transient_db_error, with_db_retry
from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode
from backend.document.services.document_service import DocumentService
from backend.modules.retrieval.services.retrieval_service import RetrievalOrchestrator
from backend.modules.vector.schemas.errors import QdrantConnectionError
from backend.services.auth.auth_service import AuthService
from backend.services.workspace.management_service import WorkspaceManagementService


@pytest.mark.parametrize(
    "module_path",
    [
        "backend.modules.evaluation.api.routes",
        "backend.modules.health.api.routes",
        "backend.modules.reflection.api.routes",
        "backend.modules.scoring.api.routes",
        "backend.modules.knowledge_base.workers.reindex_worker",
        "backend.modules.knowledge_base.workers.staleness_worker",
    ],
)
def test_previously_broken_db_imports_load_cleanly(module_path: str) -> None:
    mod = importlib.import_module(module_path)
    assert mod is not None


def test_get_workspace_management_service_uses_single_db_dependency() -> None:
    sig = inspect.signature(get_workspace_management_service)
    session_param = sig.parameters["session"]
    assert session_param.default.dependency is get_db


@pytest.mark.asyncio
async def test_with_db_retry_retries_transient_and_fails_fast_on_non_transient() -> None:
    attempts = 0

    async def flaky_op() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OperationalError("SELECT 1", {}, Exception("connection lost"))
        return "ok"

    assert await with_db_retry(flaky_op, max_attempts=3, base_delay=0.001) == "ok"
    assert attempts == 3
    assert is_transient_db_error(OperationalError("SELECT 1", {}, Exception("lost"))) is True

    non_transient_attempts = 0

    async def bad_op() -> str:
        nonlocal non_transient_attempts
        non_transient_attempts += 1
        raise ValueError("deterministic bug")

    with pytest.raises(ValueError, match="deterministic bug"):
        await with_db_retry(bad_op, max_attempts=3, base_delay=0.001)
    assert non_transient_attempts == 1


@pytest.mark.asyncio
async def test_auth_logout_revokes_pg_sessions_even_on_redis_outage() -> None:
    session = AsyncMock()
    jwt_service = MagicMock()
    jwt_service.revoke_token = AsyncMock(side_effect=RedisConnectionError("redis down"))
    jwt_service.revoke_user_tokens = AsyncMock(side_effect=RedisConnectionError("redis down"))

    svc = AuthService(session=session)
    svc.jwt_service = jwt_service
    await svc.logout(
        user_id=uuid.uuid4(),
        jti="jti-1",
        exp=9999999999,
        family_id=uuid.uuid4(),
    )
    session.execute.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_cache_manager_fails_open_and_stream_manager_handles_str() -> None:
    fake_client = MagicMock()
    fake_client.get = AsyncMock(side_effect=RedisConnectionError("redis down"))
    fake_client.set = AsyncMock(side_effect=RedisConnectionError("redis down"))
    fake_client.delete = AsyncMock(side_effect=RedisConnectionError("redis down"))

    with patch("backend.cache.manager.get_redis_client", return_value=fake_client):
        assert await CacheManager.get("t1", "doc", "meta", "1") is None
        await CacheManager.set("t1", "doc", "meta", "1", {"a": 1})
        await CacheManager.delete("t1", "doc", "meta", "1")

    from backend.cache.keys import CacheKeyBuilder

    expected_stream_key = CacheKeyBuilder.build("t1", "rag", "stream", "events")
    fake_stream_client = MagicMock()
    fake_stream_client.xread = AsyncMock(
        return_value=[[expected_stream_key, [("1-0", {"payload": '{"ok": true}'})]]]
    )
    with patch("backend.cache.streams.get_redis_client", return_value=fake_stream_client):
        msgs = await StreamManager.xread("t1", "rag", "events")
        assert msgs == [("1-0", {"payload": {"ok": True}})]


@pytest.mark.asyncio
async def test_jwt_verify_token_raises_503_error_on_redis_outage_in_prod(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    fake_redis = MagicMock()
    fake_redis.get = AsyncMock(side_effect=RedisConnectionError("redis down"))

    svc = JWTService(signing_algorithm="HS256", allowed_algorithms=["HS256"], hmac_secret_key="x" * 32)
    svc.redis = fake_redis
    fake_user = MagicMock()
    fake_user.id = uuid.uuid4()
    fake_user.email = "a@example.com"
    fake_user.role = "MEMBER"
    fake_user.tenant_id = uuid.uuid4()
    token, _, _ = await svc.issue_tokens(
        user=fake_user,
        workspace_id=fake_user.tenant_id,
        role="MEMBER",
    )
    with pytest.raises(TokenStoreUnavailableError):
        await svc.verify_token(token)


@pytest.mark.asyncio
async def test_hard_delete_workspace_propagates_s3_failure_before_pg_delete() -> None:
    ws_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    ws = MagicMock()
    ws.id = ws_id
    ws.slug = "test-ws"
    ws.status = "deleting"

    ws_repo = MagicMock()
    ws_repo.get_by_id = AsyncMock(return_value=ws)
    ws_repo.delete = AsyncMock()
    member_repo = MagicMock()
    session = AsyncMock()

    svc = WorkspaceManagementService(ws_repo, member_repo)
    bad_storage = MagicMock()
    bad_storage.delete_prefix = AsyncMock(side_effect=RuntimeError("s3 outage"))

    with (
        patch("backend.document.storage.factory.StorageProviderFactory.get_provider", return_value=bad_storage),
        patch("backend.vector_db.client.get_qdrant_client", return_value=MagicMock(delete_collection=AsyncMock())),
        patch("backend.cache.client.get_redis_client", return_value=None),
        pytest.raises(RuntimeError, match="External workspace cleanup incomplete"),
    ):
        await svc.hard_delete_workspace(
            session=session,
            workspace_id=ws_id,
            admin_id=admin_id,
            confirmation_slug="test-ws",
            reason="retention",
            force_immediate=True,
        )

    ws_repo.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_upload_document_validates_path_before_saving_to_storage() -> None:
    storage = MagicMock()
    storage.save_stream = AsyncMock()
    storage.delete_object = AsyncMock()

    svc = DocumentService(
        storage_provider=storage,
        doc_repo=MagicMock(),
        storage_repo=MagicMock(),
        job_repo=MagicMock(),
        event_repo=MagicMock(),
    )
    with pytest.raises(DocumentDomainException) as exc_info:
        await svc.upload_document(
            stream=BytesIO(b"%PDF-1.4\nhello"),
            filename="test.pdf",
            declared_mime="application/pdf",
            tenant_id="tenant-1",
            owner_user_id=uuid.uuid4(),
            session=AsyncMock(),
            relative_path="../../etc/passwd",
        )
    assert exc_info.value.code == DocumentErrorCode.VAL_004
    storage.save_stream.assert_not_awaited()


@pytest.mark.asyncio
async def test_hybrid_retrieval_degrades_to_bm25_on_qdrant_error_and_rrf_on_rerank_error() -> None:
    from backend.modules.retrieval.schemas.retrieval_dto import CandidatePointDTO, SearchRequestDTO

    sparse_candidate = CandidatePointDTO(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id="tenant-1",
        score=0.9,
        content="sparse hit",
        source="bm25",
        rank=1,
    )

    emb_provider = MagicMock()
    emb_provider.embed_query = AsyncMock(return_value=[0.1, 0.2])
    vec_provider = MagicMock()
    vec_provider.search_points = AsyncMock(side_effect=QdrantConnectionError("qdrant down", detail={}))
    bm25_provider = MagicMock()
    bm25_provider.search_keywords = AsyncMock(return_value=[sparse_candidate])
    reranker = MagicMock()
    reranker.rerank = AsyncMock(side_effect=RuntimeError("reranker down"))

    repo = MagicMock()
    repo.validate_active_candidates = AsyncMock(
        return_value={(sparse_candidate.chunk_id, sparse_candidate.document_id, sparse_candidate.document_version_id)}
    )
    repo.log_query = AsyncMock()

    orch = RetrievalOrchestrator(
        embedding_provider=emb_provider,
        vector_provider=vec_provider,
        sparse_provider=bm25_provider,
        reranker_provider=reranker,
        repository=repo,
    )
    res = await orch.execute_hybrid_search(
        options=SearchRequestDTO(query="test query", top_k=5),
        tenant_id="tenant-1",
    )
    assert len(res.final_evidence) == 1
    assert res.final_evidence[0].content == "sparse hit"
