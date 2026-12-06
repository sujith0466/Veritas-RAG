"""Focused regression tests for Pre-Release Defects 1 & 2."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from backend.database.rls import clear_rls_context, get_rls_context, rls_context_scope
from backend.document.services.job_dispatcher import JobDispatcher
from backend.modules.knowledge_base.services.health_score_service import (
    KnowledgeHealthScoreService,
)


class TestDefect1IngestionWorkerTenantContext:
    @pytest.mark.asyncio
    async def test_job_dispatcher_forwards_rls_tenant_id_in_headers(self):
        job = SimpleNamespace(
            id=uuid.uuid4(),
            dispatch_state="PENDING",
            dispatched_at=None,
            status="PENDING",
            celery_task_id=None,
            dispatch_error=None,
        )
        session = AsyncMock()
        dispatcher = JobDispatcher()
        mock_task = SimpleNamespace(id="celery-task-123")

        with (
            rls_context_scope(tenant_id="tenant-abc-123"),
            patch(
                "backend.document.workers.ingestion.process_document_job.apply_async",
                return_value=mock_task,
            ) as mock_apply,
        ):
            res = JobDispatcher._execute_dispatch(job, session=session, correlation_id="corr-1")

        assert res.success is True
        _, kwargs = mock_apply.call_args
        assert kwargs["headers"]["tenant_id"] == "tenant-abc-123"
        assert kwargs["headers"]["correlation_id"] == "corr-1"

    @pytest.mark.asyncio
    async def test_ingestion_worker_sets_and_resets_rls_context_from_header(self):
        from backend.document.workers import ingestion as ingestion_mod

        clear_rls_context()
        job_id = str(uuid.uuid4())
        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        tenant_id = "tenant-rls-456"

        fake_job = SimpleNamespace(
            id=uuid.UUID(job_id),
            document_id=doc_id,
            version_id=ver_id,
            status="UPLOADED",
            retry_count=3,
            max_retries=3,
        )
        fake_session = AsyncMock()
        fake_session.get_bind = MagicMock(return_value=None)
        fake_session.scalar = AsyncMock(return_value=None)
        fake_session.get = AsyncMock(return_value=None)

        class _SessionCtx:
            async def __aenter__(self):
                return fake_session

            async def __aexit__(self, exc_type, exc, tb):
                return False

        fake_task = SimpleNamespace(
            request=SimpleNamespace(headers={"tenant_id": tenant_id}, retries=0)
        )

        observed_tenant = {}

        async def _fake_get_doc(self_repo, did, tid, sess):
            observed_tenant["ctx"] = get_rls_context()
            return None  # triggers clean controlled exit without running full OCR/storage

        with (
            patch.object(ingestion_mod.JobRepository, "get_by_id", AsyncMock(return_value=fake_job)),
            patch.object(ingestion_mod.DocumentRepository, "get_by_id_with_versions", _fake_get_doc),
            patch.object(
                ingestion_mod.DocumentRepository,
                "get_versions_by_document_id",
                AsyncMock(return_value=[]),
            ),
            patch("backend.cache.client.get_redis_client", side_effect=RuntimeError("no redis")),
        ):
            await ingestion_mod._do_process_job(fake_task, job_id, lambda: _SessionCtx())

        assert observed_tenant["ctx"].tenant_id == tenant_id
        assert observed_tenant["ctx"].bypass is False
        # Must clean up ContextVar after task exits
        assert get_rls_context().tenant_id == ""


class TestDefect2KnowledgeBaseHealthScore:
    @pytest.mark.asyncio
    async def test_calculate_coverage_builds_valid_sqlalchemy_query(self):
        fake_res = MagicMock()
        fake_res.one_or_none.return_value = (4, 3)

        session = AsyncMock()
        session.execute = AsyncMock(return_value=fake_res)

        svc = KnowledgeHealthScoreService(session)
        dim = await svc._calculate_coverage(uuid.uuid4())

        assert dim.score == 75.0
        assert dim.raw_metric == pytest.approx(0.75)
        assert "3/4 documents" in dim.description
        session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_workspace_health_executes_all_dimensions(self):
        cov_res = MagicMock()
        cov_res.one_or_none.return_value = (2, 2)
        fresh_res = MagicMock()
        fresh_res.scalars.return_value.all.return_value = [{"freshness_score": 100.0}]
        qual_res = MagicMock()
        qual_res.one_or_none.return_value = (10, 0)
        rel_res = MagicMock()
        rel_res.scalar.return_value = 0

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[cov_res, fresh_res, qual_res, rel_res])

        svc = KnowledgeHealthScoreService(session)
        health = await svc.get_workspace_health(uuid.uuid4())

        assert health.overall_score == 100.0
        assert health.tier == "EXCELLENT"
        assert session.execute.await_count == 4
