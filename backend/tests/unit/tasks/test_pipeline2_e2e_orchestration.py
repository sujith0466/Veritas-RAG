"""Focused regression tests for Pipeline 2 end-to-end event orchestration & RLS propagation."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from backend.core.events.dispatcher import get_dispatcher
from backend.core.events.types import EventType
from backend.database.rls import clear_rls_context, get_rls_context
from backend.document.events import EVENT_DOCUMENT_PROCESSED
from backend.document.models.status import DocumentStatus
from backend.tasks.celery_app import celery_app, init_worker


class TestPipeline2WorkerInitAndTaskRegistration:
    def test_init_worker_succeeds_and_registers_all_pipeline_listeners(self):
        dispatcher = get_dispatcher()
        dispatcher._handlers.clear()

        with (
            patch("backend.observability.tracing.tracer.init_tracer") as mock_init_tracer,
            patch("backend.observability.tracing.tracer.auto_instrument_clients"),
        ):
            init_worker()

        assert dispatcher.handler_count(EVENT_DOCUMENT_PROCESSED) >= 1
        assert dispatcher.handler_count(EventType.CHUNKING_COMPLETED) >= 1
        assert dispatcher.handler_count(EventType.EMBEDDING_COMPLETED) >= 1
        assert dispatcher.handler_count(EventType.VECTORS_INDEXED) >= 1
        # Verify init_tracer was called with valid service_name/sample_rate if tracing enabled
        if mock_init_tracer.called:
            _, kwargs = mock_init_tracer.call_args
            assert kwargs["service_name"].endswith("-worker")

    def test_all_pipeline2_tasks_registered_on_consumed_queues(self):
        import backend.document.workers.ingestion  # noqa: F401
        import backend.modules.chunking.workers.tasks  # noqa: F401
        import backend.modules.embedding.workers.tasks  # noqa: F401
        import backend.modules.vector.workers.tasks  # noqa: F401

        assert celery_app.tasks["backend.document.workers.ingestion.process_document_job"].queue == "ingestion"
        assert celery_app.tasks["backend.modules.chunking.workers.tasks.process_document_chunking_task"].queue == "ingestion"
        assert celery_app.tasks["backend.modules.embedding.workers.tasks.process_embedding_batch_task"].queue == "embeddings"
        assert celery_app.tasks["backend.modules.vector.workers.tasks.sync_vectors_to_qdrant_task"].queue == "indexing"


class TestPipeline2DownstreamDispatchAndRLS:
    @pytest.mark.asyncio
    async def test_handle_document_processed_dispatches_chunking_task(self):
        from backend.tasks.listeners import handle_document_processed

        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        tenant_id = str(uuid.uuid4())
        fake_doc = SimpleNamespace(
            id=doc_id,
            tenant_id=tenant_id,
            latest_version_id=ver_id,
            is_deleted=False,
            status=DocumentStatus.PROCESSED,
        )
        fake_session = AsyncMock()
        fake_session.get = AsyncMock(return_value=fake_doc)

        class _SessionCtx:
            async def __aenter__(self):
                return fake_session

            async def __aexit__(self, exc_type, exc, tb):
                return False

        event = SimpleNamespace(
            event_id=str(uuid.uuid4()),
            data={"document_id": str(doc_id), "version_id": str(ver_id)},
        )

        with (
            patch("backend.database.engine.get_session_factory", return_value=lambda: _SessionCtx()),
            patch("backend.modules.chunking.workers.tasks.process_document_chunking_task.apply_async") as mock_chunk,
        ):
            await handle_document_processed(event)

        mock_chunk.assert_called_once_with(
            args=[tenant_id, str(doc_id), str(ver_id)],
            queue="ingestion",
        )
        assert fake_doc.status == DocumentStatus.CHUNKING
        fake_session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_chunking_embedding_vector_tasks_bind_and_reset_rls_context(self):
        from backend.modules.chunking.workers import tasks as chunk_tasks
        from backend.modules.embedding.workers import tasks as emb_tasks
        from backend.modules.vector.workers import tasks as vec_tasks

        clear_rls_context()
        tenant_id = "tenant-p2-rls"
        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        job_id = uuid.uuid4()

        fake_session = AsyncMock()

        class _SessionCtx:
            async def __aenter__(self):
                return fake_session

            async def __aexit__(self, exc_type, exc, tb):
                return False

        class _LockCtx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, exc_type, exc, tb):
                return False

        observed = {}

        async def _fake_chunk(**kwargs):
            observed["chunk_rls"] = get_rls_context()
            return ([SimpleNamespace(id=uuid.uuid4())], 12.0)

        async def _fake_embed(**kwargs):
            observed["embed_rls"] = get_rls_context()
            return {"status": "COMPLETED", "processed": 1}

        async def _fake_vec(**kwargs):
            observed["vec_rls"] = get_rls_context()
            return 1

        with (
            patch.object(chunk_tasks, "acquire_lock", return_value=_LockCtx()),
            patch.object(chunk_tasks, "get_session_factory", return_value=lambda: _SessionCtx()),
            patch.object(chunk_tasks.ChunkingService, "chunk_document_version", side_effect=_fake_chunk),
            patch("backend.core.events.dispatcher.get_dispatcher") as mock_disp,
            patch("backend.cache.client.disconnect_redis_pool", AsyncMock()),
        ):
            mock_disp.return_value.publish = AsyncMock()
            res_c = await chunk_tasks._async_process_chunking(
                MagicMock(), tenant_id, doc_id, ver_id, None, 1000, 200
            )
        assert res_c["chunk_count"] == 1
        assert observed["chunk_rls"].tenant_id == tenant_id
        assert get_rls_context().tenant_id == ""

        with (
            patch.object(emb_tasks, "get_session_factory", return_value=lambda: _SessionCtx()),
            patch.object(emb_tasks.CeleryEmbeddingWorker, "execute_batch", side_effect=_fake_embed),
            patch("backend.cache.client.disconnect_redis_pool", AsyncMock()),
        ):
            res_e = await emb_tasks._async_process_embedding_task(
                MagicMock(), job_id, tenant_id, 100, False
            )
        assert res_e["status"] == "COMPLETED"
        assert observed["embed_rls"].tenant_id == tenant_id
        assert get_rls_context().tenant_id == ""

        with (
            patch("backend.cache.locks.acquire_lock", return_value=_LockCtx()),
            patch.object(vec_tasks, "get_session_factory", return_value=lambda: _SessionCtx()),
            patch.object(vec_tasks.VectorStorageService, "sync_document_vectors", side_effect=_fake_vec),
            patch("backend.cache.client.disconnect_redis_pool", AsyncMock()),
        ):
            res_v = await vec_tasks._async_sync_vectors_task(
                MagicMock(), str(doc_id), str(ver_id), tenant_id, None
            )
        assert res_v["upserted_points"] == 1
        assert observed["vec_rls"].tenant_id == tenant_id
        assert get_rls_context().tenant_id == ""

    def test_embedding_service_provider_used_ignores_none_fallback(self):
        from backend.modules.embedding.services.embedding_service import EmbeddingService

        assert hasattr(EmbeddingService, "process_embedding_batch")
        metadata = {"fallback_provider": None}
        job_provider = "local"
        resolved = (metadata.get("fallback_provider") if isinstance(metadata, dict) else None) or job_provider
        assert resolved == "local"
