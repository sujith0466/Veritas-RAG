"""Wave 4 targeted tests for SCALE-001, SCALE-002, and SCALE-008."""

from __future__ import annotations

import os
import pathlib
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.config.qdrant import QdrantSettings
from backend.document.storage.factory import StorageProviderFactory
from backend.modules.retrieval.providers.reranker.remote_reranker import RemoteHTTPRerankerProvider
from backend.modules.retrieval.providers.sparse.bm25_provider import BM25SparseSearchProvider
from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO
from backend.modules.vector.providers.qdrant_provider import QdrantVectorDBProvider
from backend.modules.vector.schemas.payload import CollectionConfigDTO


def _make_candidate(idx: int, text: str) -> RankedEvidenceDTO:
    return RankedEvidenceDTO(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id="t1",
        content=text,
        content_hash=f"hash-{idx}",
        score=0.5,
        rrf_score=0.5,
        final_rank=idx + 1,
        rerank_score=0.0,
        metadata={"tenant_id": "t1"},
    )


@pytest.mark.asyncio
async def test_scale_001_remote_reranker_and_bm25_memory_budget():
    cands = [_make_candidate(0, "alpha text"), _make_candidate(1, "beta text")]
    fake_resp = MagicMock()
    fake_resp.raise_for_status = MagicMock()
    fake_resp.json.return_value = {
        "results": [
            {"index": 1, "relevance_score": 0.95},
            {"index": 0, "relevance_score": 0.25},
        ]
    }
    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.post = AsyncMock(return_value=fake_resp)

    with patch("backend.modules.retrieval.providers.reranker.remote_reranker.httpx.AsyncClient", return_value=fake_client):
        provider = RemoteHTTPRerankerProvider(service_url="http://reranker:8080/rerank")
        ranked = await provider.rerank("test query", cands, top_k=2)
        assert ranked[0].content == "beta text"
        assert ranked[0].rerank_score == 0.95

    # BM25 memory-bounded LRU eviction
    bm25 = BM25SparseSearchProvider(max_tenants=10, max_memory_bytes=400)
    for t_idx in range(3):
        chunk = SimpleNamespace(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            document_version_id=uuid.uuid4(),
            tenant_id=f"tenant-{t_idx}",
            content="word " * 80,
            chunk_index=0,
            strategy_used="flat",
            token_count=80,
            metadata_json={},
            document=None,
            created_at=None,
            page_numbers=None,
            section_path=None,
        )
        await bm25.index_chunks(f"tenant-{t_idx}", [chunk])

    assert len(bm25._indices) < 3
    assert "tenant-2" in bm25._indices


def test_scale_002_storage_guard_and_redis_maxmemory():
    StorageProviderFactory._instances.clear()
    fake_settings = SimpleNamespace(app=SimpleNamespace(is_production_like=True))
    with (
        patch("backend.document.storage.factory.get_settings", return_value=fake_settings),
        patch.dict(os.environ, {"STORAGE_PROVIDER": "local", "REQUIRE_SHARED_STORAGE": "true"}, clear=False),
    ):
        with pytest.raises(RuntimeError, match="SCALE-002"):
            StorageProviderFactory.get_provider()

    compose_path = pathlib.Path(__file__).resolve().parents[4] / "docker-compose.yml"
    compose_txt = compose_path.read_text(encoding="utf-8")
    assert "--maxmemory" in compose_txt
    assert "--maxmemory-policy noeviction" in compose_txt

    from backend.document.storage.cloud import S3StorageProvider
    with patch("backend.document.storage.cloud.aioboto3", None):
        with pytest.raises(RuntimeError, match="aioboto3 is required"):
            S3StorageProvider(bucket="test-bucket")


@pytest.mark.asyncio
async def test_scale_008_qdrant_prod_shared_collection_and_on_disk():
    with patch.dict(os.environ, {"APP_ENVIRONMENT": "production"}, clear=False):
        os.environ.pop("USE_SHARED_VECTOR_COLLECTION", None)
        os.environ.pop("QDRANT_VECTORS_ON_DISK", None)
        s = QdrantSettings()
        assert s.use_shared_collection is True
        assert s.vectors_on_disk is True

    mock_client = MagicMock()
    mock_client.collection_exists = AsyncMock(return_value=False)
    mock_client.create_collection = AsyncMock()
    provider = QdrantVectorDBProvider(client=mock_client)

    await provider.ensure_collection(
        CollectionConfigDTO(
            collection_name="raguard_shared_test_1536_v1",
            dimension=1536,
            vectors_on_disk=True,
        )
    )
    kwargs = mock_client.create_collection.call_args.kwargs
    assert kwargs["vectors_config"].on_disk is True
