"""Integration tests for Job DLQ endpoints (F6.6, F6.7)."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient

from backend.core.auth.context import UserContext
from backend.core.dependencies.auth import get_current_user
from backend.core.dependencies.database import get_db
from backend.core.permissions.rbac import Role
from backend.database.engine import get_async_session
from backend.document.models.job import ProcessingJob
import backend.document.workers.ingestion  # noqa: F401
from backend.main import create_app
from backend.models.entities.workspace_member import MemberStatus, WorkspaceMember

app = create_app()

MOCK_ADMIN_USER_ID = uuid.uuid4()


def get_mock_admin_user():
    return UserContext(
        id=MOCK_ADMIN_USER_ID,
        email="admin@example.com",
        role=Role.ADMIN,
        is_active=True,
        is_verified=True,
        supabase_id="mock-admin-id",
    )


async def override_get_db():
    yield AsyncMock()


def _mock_redis_admission_patch():
    mock_redis = AsyncMock()
    mock_redis.eval = AsyncMock(return_value=1)
    return patch(
        "backend.core.middleware.admission_control.AdmissionControlMiddleware._get_redis",
        AsyncMock(return_value=mock_redis),
    )


def _authorized_membership_patch(workspace_id: uuid.UUID, user_id: uuid.UUID = MOCK_ADMIN_USER_ID, role: str = "ADMIN"):
    async def _fake_get_membership(self, workspace_id: uuid.UUID, user_id: uuid.UUID, include_suspended: bool = False, include_relations: bool = False):
        if workspace_id == target_workspace_id and user_id == target_user_id:
            return WorkspaceMember(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                user_id=user_id,
                role=role,
                status=MemberStatus.ACTIVE.value,
                is_deleted=False,
            )
        return None

    target_workspace_id = workspace_id
    target_user_id = user_id
    return patch(
        "backend.repositories.workspace_member.WorkspaceMemberRepository.get_membership",
        new=_fake_get_membership,
    )


def test_list_dlq_jobs_endpoint():
    workspace_id = uuid.uuid4()
    mock_job = ProcessingJob(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        status="DLQ",
        current_step="extraction",
        error_code="PARSE_ERR",
        error_message="Bad format",
        dlq_reason="[extraction] PARSE_ERR: Bad format",
        priority=1,
        retry_count=0,
        max_retries=3,
        dlq_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    with (
        _authorized_membership_patch(workspace_id),
        patch("backend.document.repositories.job_repository.JobRepository.list_dlq_jobs", AsyncMock(return_value=[mock_job])),
    ):
        app.dependency_overrides[get_current_user] = get_mock_admin_user
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_async_session] = override_get_db
        client = TestClient(app)

        try:
            response = client.get(f"/api/v1/workspaces/{workspace_id}/jobs/dlq")
        finally:
            app.dependency_overrides.clear()

        assert response.status_code == 200
        jobs = response.json()
        assert len(jobs) == 1
        assert jobs[0]["status"] == "DLQ"
        assert jobs[0]["error_code"] == "PARSE_ERR"


def test_retry_dlq_job_endpoint():
    workspace_id = uuid.uuid4()
    job_id = uuid.uuid4()

    mock_job = ProcessingJob(
        id=job_id,
        document_id=uuid.uuid4(),
        status="DLQ",
        current_step="ocr",
        error_code="OCR_FAIL",
        error_message="Tesseract failure",
        dlq_reason="[ocr] OCR_FAIL: Tesseract failure",
        priority=1,
        retry_count=0,
        max_retries=3,
    )

    with (
        _mock_redis_admission_patch(),
        _authorized_membership_patch(workspace_id),
        patch("backend.document.repositories.job_repository.JobRepository.get_by_id", AsyncMock(return_value=mock_job)),
        patch("backend.document.repositories.job_repository.JobRepository.reset_job_for_retry", AsyncMock(return_value=mock_job)),
        patch("backend.document.repositories.failed_job_repository.FailedJobRepository.update_remediation_status", AsyncMock()),
        patch("backend.document.repositories.job_audit_repository.JobAuditRepository.append", AsyncMock()),
        patch("backend.document.workers.ingestion.process_document_job.apply_async", MagicMock()),
    ):

        app.dependency_overrides[get_current_user] = get_mock_admin_user
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_async_session] = override_get_db
        client = TestClient(app)

        try:
            response = client.post(
                f"/api/v1/workspaces/{workspace_id}/jobs/{job_id}/retry",
                json={"resume_from_step": "ocr"},
            )
        finally:
            app.dependency_overrides.clear()

        assert response.status_code == 200
        assert response.json()["message"] == "Job successfully queued for retry"


def test_bulk_dismiss_dlq_jobs_endpoint():
    workspace_id = uuid.uuid4()
    job_id1 = uuid.uuid4()
    job_id2 = uuid.uuid4()

    with (
        _mock_redis_admission_patch(),
        _authorized_membership_patch(workspace_id),
        patch("backend.document.repositories.failed_job_repository.FailedJobRepository.bulk_dismiss", AsyncMock(return_value=2)),
    ):
        app.dependency_overrides[get_current_user] = get_mock_admin_user
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_async_session] = override_get_db
        client = TestClient(app)

        try:
            response = client.post(
                f"/api/v1/workspaces/{workspace_id}/jobs/dlq/bulk-dismiss",
                json={"job_ids": [str(job_id1), str(job_id2)]},
            )
        finally:
            app.dependency_overrides.clear()

        assert response.status_code == 200
        assert response.json()["count"] == 2


def test_dlq_endpoints_deny_non_member_with_403():
    authorized_workspace_id = uuid.uuid4()
    unauthorized_workspace_id = uuid.uuid4()
    job_id = uuid.uuid4()

    with _mock_redis_admission_patch(), _authorized_membership_patch(authorized_workspace_id):
        app.dependency_overrides[get_current_user] = get_mock_admin_user
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_async_session] = override_get_db
        client = TestClient(app)

        try:
            list_resp = client.get(f"/api/v1/workspaces/{unauthorized_workspace_id}/jobs/dlq")
            retry_resp = client.post(
                f"/api/v1/workspaces/{unauthorized_workspace_id}/jobs/{job_id}/retry",
                json={"resume_from_step": "ocr"},
            )
            dismiss_resp = client.post(
                f"/api/v1/workspaces/{unauthorized_workspace_id}/jobs/dlq/bulk-dismiss",
                json={"job_ids": [str(job_id)]},
            )
        finally:
            app.dependency_overrides.clear()

        assert list_resp.status_code == 403
        assert retry_resp.status_code == 403
        assert dismiss_resp.status_code == 403
