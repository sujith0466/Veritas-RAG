"""Targeted unit tests verifying Phase 1 data-infrastructure remediations (VR-P1-MASTER-AUDIT-001)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest


def test_gap02_gap05_dependency_manifests_aligned():
    """GAP-02 & GAP-05: requirements.txt and requirements/base.txt declare aioboto3 and identical qdrant-client."""
    root = Path(__file__).resolve().parents[3]
    req_txt = (root / "requirements.txt").read_text(encoding="utf-8")
    base_txt = (root / "requirements" / "base.txt").read_text(encoding="utf-8")

    assert "aioboto3>=13.0.0,<15.0.0" in req_txt
    assert "aioboto3>=13.0.0,<15.0.0" in base_txt
    assert "qdrant-client>=1.8.2,<1.17.0" in req_txt
    assert "qdrant-client>=1.8.2,<1.17.0" in base_txt


def test_gap03_env_example_uses_raguard_app_and_correct_vars():
    """GAP-03: .env.example uses non-superuser raguard_app for runtime DB and defines ALEMBIC_DATABASE_URL & LLM_PROVIDER_PRIORITY."""
    root = Path(__file__).resolve().parents[3]
    env_text = (root / ".env.example").read_text(encoding="utf-8")

    assert "DATABASE_URL=postgresql+asyncpg://raguard_app:" in env_text
    assert "PGBOUNCER_URL=postgresql+asyncpg://raguard_app:" in env_text
    assert "ALEMBIC_DATABASE_URL=postgresql+asyncpg://raguard:" in env_text
    assert "LLM_PROVIDER_PRIORITY=" in env_text
    assert "LLM_PRIORITY_LIST=" not in env_text


@pytest.mark.asyncio
async def test_gap08_s3_streaming_and_addressing_style():
    """GAP-08: S3StorageProvider streams chunks into SpooledTemporaryFile and supports addressing_style."""
    import backend.document.storage.cloud as cloud_mod

    class _FakeConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class _FakeBody:
        def __init__(self, chunks: list[bytes], fail_on_second: bool = False):
            self._chunks = list(chunks)
            self._idx = 0
            self._fail = fail_on_second
            self.closed = False

        async def read(self, _n: int = -1) -> bytes:
            if self._fail and self._idx == 1:
                raise ConnectionError("stream interrupted")
            if self._idx >= len(self._chunks):
                return b""
            out = self._chunks[self._idx]
            self._idx += 1
            return out

        def close(self) -> None:
            self.closed = True

    body_ok = _FakeBody([b"hello ", b"world!"])
    fake_client = AsyncMock()
    fake_client.get_object = AsyncMock(return_value={"Body": body_ok})
    fake_client_cm = AsyncMock()
    fake_client_cm.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client_cm.__aexit__ = AsyncMock(return_value=False)

    fake_session = MagicMock()
    fake_session.client = MagicMock(return_value=fake_client_cm)
    fake_aioboto3 = MagicMock()
    fake_aioboto3.Session = MagicMock(return_value=fake_session)

    with (
        patch.object(cloud_mod, "aioboto3", fake_aioboto3),
        patch.object(cloud_mod, "Config", _FakeConfig),
    ):
        with pytest.raises(ValueError, match="addressing_style"):
            cloud_mod.S3StorageProvider(bucket="b", addressing_style="invalid")

        provider = cloud_mod.S3StorageProvider(
            bucket="b",
            region="auto",
            endpoint_url="https://example.supabase.co/storage/v1/s3",
            addressing_style="path",
        )
        assert provider._config.kwargs["s3"] == {"addressing_style": "path"}

        stream = await provider.get_stream("documents/t1/d1/v1/original/test.txt")
        try:
            assert stream.read() == b"hello world!"
            assert body_ok.closed is True
        finally:
            stream.close()


def test_gap04_celery_tls_and_visibility_timeout(monkeypatch):
    """GAP-04: Celery configures SSL for rediss:// and aligns visibility_timeout >= 7200s."""
    from backend.core.config import get_settings
    from backend.tasks.celery_app import create_celery_app

    monkeypatch.setenv("CELERY_BROKER_URL", "rediss://user:pass@redis.example.com:6379/1")
    monkeypatch.setenv("CELERY_RESULT_BACKEND", "rediss://user:pass@redis.example.com:6379/2")
    get_settings.cache_clear()
    try:
        app = create_celery_app()
        assert app.conf.broker_transport_options["visibility_timeout"] >= 7200
        assert app.conf.broker_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}
        assert app.conf.redis_backend_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}
        assert "backend.tasks.dlq_recovery" in app.conf.include
        assert "redis-dlq-recovery" in app.conf.beat_schedule
        assert "abandoned-pending-uploads-sweep" in app.conf.beat_schedule
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_gap06b_dlq_recovery_replay_and_quarantine():
    """GAP-06B: process_redis_dlqs replays document cleanups and quarantines after max_replay_attempts."""
    from backend.tasks.dlq_recovery import process_redis_dlqs

    lists: dict[str, list[str]] = {
        "document:cleanup:dlq": [
            json.dumps({"tenant_id": "t1", "document_id": str(uuid.uuid4())}),
            json.dumps({"tenant_id": "t2", "document_id": str(uuid.uuid4()), "_replay_attempts": 2}),
            json.dumps({"tenant_id": "t3", "document_id": str(uuid.uuid4()), "_replay_attempts": 0}),
        ],
        "folder:purge:dlq": ["folder1:ws1:boom"],
    }

    fake_redis = AsyncMock()
    fake_redis.set = AsyncMock(return_value=True)
    fake_redis.delete = AsyncMock(return_value=1)

    async def _lpop(key: str):
        q = lists.get(key, [])
        return q.pop(0) if q else None

    async def _rpush(key: str, *vals: str):
        lists.setdefault(key, []).extend(vals)
        return len(lists[key])

    fake_redis.lpop = AsyncMock(side_effect=_lpop)
    fake_redis.rpush = AsyncMock(side_effect=_rpush)

    call_idx = 0

    async def _replay(tenant_id: str, _doc_id: str):
        nonlocal call_idx
        call_idx += 1
        if tenant_id in ("t2", "t3"):
            raise RuntimeError("qdrant unavailable")

    with patch("backend.tasks.dlq_recovery._replay_document_cleanup", side_effect=_replay):
        stats = await process_redis_dlqs(redis_client=fake_redis, batch_size=10, max_replay_attempts=3)

    assert stats["replayed"] == 1
    assert stats["requeued"] == 1
    assert stats["quarantined"] == 2
    assert len(lists.get("document:cleanup:dlq", [])) == 1  # t3 deferred to next Beat run, not retried in same loop
    assert len(lists.get("document:cleanup:dlq:quarantine", [])) == 1
    assert len(lists.get("folder:purge:dlq:quarantine", [])) == 1


@pytest.mark.asyncio
async def test_gap06c_abandoned_pending_uploads_sweep():
    """GAP-06C: sweep_abandoned_pending_uploads expires missing uploads and skips existing/errored ones."""
    from backend.document.models.status import DocumentStatus
    from backend.document.workers.watchdog_worker import sweep_abandoned_pending_uploads

    doc_missing = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id="t1",
        status=DocumentStatus.PENDING,
        latest_version_id=uuid.uuid4(),
        created_at=datetime.now(UTC) - timedelta(hours=3),
    )
    doc_exists = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id="t1",
        status=DocumentStatus.PENDING,
        latest_version_id=uuid.uuid4(),
        created_at=datetime.now(UTC) - timedelta(hours=3),
    )
    doc_storage_err = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id="t1",
        status=DocumentStatus.PENDING,
        latest_version_id=uuid.uuid4(),
        created_at=datetime.now(UTC) - timedelta(hours=3),
    )

    ver_missing = SimpleNamespace(
        id=doc_missing.latest_version_id,
        storage_object=SimpleNamespace(object_key="k/missing"),
    )
    ver_exists = SimpleNamespace(
        id=doc_exists.latest_version_id,
        storage_object=SimpleNamespace(object_key="k/exists"),
    )
    ver_err = SimpleNamespace(
        id=doc_storage_err.latest_version_id,
        storage_object=SimpleNamespace(object_key="k/err"),
    )

    res_docs = MagicMock()
    res_docs.scalars.return_value.all.return_value = [doc_missing, doc_exists, doc_storage_err]
    res_vers = MagicMock()
    res_vers.scalars.return_value.all.return_value = [ver_missing, ver_exists, ver_err]

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[res_docs, res_vers])
    session.flush = AsyncMock()

    fake_redis = AsyncMock()
    fake_redis.set = AsyncMock(return_value=True)
    fake_redis.delete = AsyncMock(return_value=1)

    async def _object_exists(key: str) -> bool:
        if key == "k/exists":
            return True
        if key == "k/err":
            raise ConnectionError("S3 timeout")
        return False

    fake_storage = MagicMock()
    fake_storage.object_exists = AsyncMock(side_effect=_object_exists)

    with patch(
        "backend.document.workers.watchdog_worker.PipelineFailureSynchronizer.record_pipeline_failure",
        new_callable=AsyncMock,
    ) as mock_fail:
        count = await sweep_abandoned_pending_uploads(
            pending_threshold_minutes=120,
            session=session,
            redis_client=fake_redis,
            storage_provider=fake_storage,
        )

    assert count == 1
    mock_fail.assert_awaited_once()
    assert mock_fail.await_args.kwargs["document_id"] == doc_missing.id
    assert mock_fail.await_args.kwargs["error_code"] == "PRESIGNED_UPLOAD_EXPIRED"


@pytest.mark.asyncio
async def test_gap06d_bm25_bounded_degraded_consistency():
    """GAP-06D: SparseIndexManager.is_stale() falls back within grace TTL then forces refresh after TTL."""
    from backend.modules.retrieval.providers.sparse.bm25_provider import BM25SparseSearchProvider
    from backend.modules.retrieval.services.bm25_manager import SparseIndexManager

    failing_redis = MagicMock()
    failing_redis.get.side_effect = ConnectionError("Redis down")
    provider = BM25SparseSearchProvider()
    manager = SparseIndexManager(sparse_provider=provider, redis=failing_redis, degraded_ttl_seconds=10.0)
    idx = provider._get_or_create_index("t1")
    idx.version = 1

    with patch("backend.modules.retrieval.services.bm25_manager.time.monotonic", side_effect=[100.0, 105.0, 115.0]):
        assert await manager.is_stale("t1") is False  # First failure starts grace window
        assert await manager.is_stale("t1") is False  # Within 10s grace window
        assert await manager.is_stale("t1") is True   # Past 10s grace window -> triggers refresh


@pytest.mark.asyncio
async def test_gap05_dimension_and_query_points_support():
    """GAP-05: text-embedding-3-large resolves to 1536 and QdrantVectorDBProvider supports query_points()."""
    from backend.modules.vector.collection_resolver import resolve_dimension_for_model
    from backend.modules.vector.providers.qdrant_provider import QdrantVectorDBProvider

    assert resolve_dimension_for_model("text-embedding-3-large") == 1536

    class _QueryPointsClient:
        async def query_points(self, **_kwargs):
            return SimpleNamespace(
                points=[SimpleNamespace(id="pt-1", score=0.91, payload={"tenant_id": "t1"})]
            )

    provider = QdrantVectorDBProvider(client=_QueryPointsClient())
    hits = await provider.search_points(
        collection_name="raguard_shared_all_minilm_l6_v2_384_v1",
        query_vector=[0.1] * 384,
        filter_conditions={"tenant_id": "t1"},
    )
    assert len(hits) == 1
    assert hits[0]["point_id"] == "pt-1"
    assert hits[0]["score"] == pytest.approx(0.91)


@pytest.mark.asyncio
async def test_workstream_d_dlq_replay_commits_session_and_flushes_requeue_on_error():
    """Workstream D: _replay_document_cleanup commits DB session and process_redis_dlqs flushes requeue_buffer on mid-batch error."""
    from backend.tasks.dlq_recovery import _replay_document_cleanup, process_redis_dlqs

    mock_session = AsyncMock()
    mock_session.commit = AsyncMock()
    mock_session_cm = AsyncMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)
    mock_factory = MagicMock(return_value=mock_session_cm)

    mock_storage = MagicMock()
    mock_storage.delete_prefix = AsyncMock(return_value=1)
    mock_vec_svc = MagicMock()
    mock_vec_svc.delete_document_points = AsyncMock()

    with (
        patch("backend.document.storage.factory.StorageProviderFactory.get_provider", return_value=mock_storage),
        patch("backend.database.engine.get_session_factory", return_value=mock_factory),
        patch("backend.modules.vector.services.vector_service.VectorStorageService", return_value=mock_vec_svc),
    ):
        await _replay_document_cleanup("t1", str(uuid.uuid4()))

    mock_vec_svc.delete_document_points.assert_awaited_once()
    mock_session.commit.assert_awaited_once()

    # Mid-batch error after first item is added to requeue_buffer must still flush requeue_buffer
    lists: dict[str, list[str]] = {
        "document:cleanup:dlq": [
            json.dumps({"tenant_id": "t1", "document_id": str(uuid.uuid4()), "_replay_attempts": 0}),
            json.dumps({"tenant_id": "t2", "document_id": str(uuid.uuid4()), "_replay_attempts": 0}),
        ]
    }
    fake_redis = AsyncMock()
    fake_redis.set = AsyncMock(return_value=True)
    fake_redis.delete = AsyncMock(return_value=1)
    lpop_calls = 0

    async def _lpop(key: str):
        nonlocal lpop_calls
        lpop_calls += 1
        if key == "document:cleanup:dlq" and lpop_calls == 2:
            raise ConnectionError("transient redis read error")
        q = lists.get(key, [])
        return q.pop(0) if q else None

    async def _rpush(key: str, *vals: str):
        lists.setdefault(key, []).extend(vals)
        return len(lists[key])

    fake_redis.lpop = AsyncMock(side_effect=_lpop)
    fake_redis.rpush = AsyncMock(side_effect=_rpush)

    with patch("backend.tasks.dlq_recovery._replay_document_cleanup", side_effect=RuntimeError("qdrant down")):
        with pytest.raises(ConnectionError, match="transient redis read error"):
            await process_redis_dlqs(redis_client=fake_redis, batch_size=10, max_replay_attempts=3)

    # First item must have been flushed back into document:cleanup:dlq by the finally block
    assert len(lists["document:cleanup:dlq"]) == 2


def test_workstream_f_database_config_validation_no_secret_leak():
    """Workstream F: DatabaseSettings validates drivers, PgBouncer, superuser role, and TLS without leaking secrets."""
    from backend.core.config.database import DatabaseSettings

    secret_pw = "SuperSecretProdPass99!"
    cfg = DatabaseSettings(
        DATABASE_URL=f"postgresql+asyncpg://raguard:{secret_pw}@db.example.com:5432/raguard_prod",
        ALEMBIC_DATABASE_URL=f"postgresql+asyncpg://raguard:{secret_pw}@db.example.com:5432/raguard_prod",
        USE_PGBOUNCER=True,
        PGBOUNCER_URL=None,
    )
    errors = cfg.validate_configuration(is_production_like=True)
    assert any("PGBOUNCER_URL is required" in e for e in errors)
    warnings = cfg.check_production_warnings(is_production_like=True)
    assert any("privileged role 'raguard'" in w for w in warnings)
    assert any("explicit TLS" in w for w in warnings)
    for msg in errors + warnings:
        assert secret_pw not in msg

    safe_cfg = DatabaseSettings(
        DATABASE_URL=f"postgresql+asyncpg://raguard_app:{secret_pw}@db.example.com:5432/raguard_prod?ssl=require",
        ALEMBIC_DATABASE_URL=f"postgresql+asyncpg://raguard:{secret_pw}@db.example.com:5432/raguard_prod?ssl=require",
        USE_PGBOUNCER=True,
        PGBOUNCER_URL=f"postgresql+asyncpg://raguard_app:{secret_pw}@pool.example.com:6432/raguard_prod?ssl=require",
    )
    assert safe_cfg.validate_configuration(is_production_like=True) == []
    assert safe_cfg.check_production_warnings(is_production_like=True) == []
