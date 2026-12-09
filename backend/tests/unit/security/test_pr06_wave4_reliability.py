"""Wave 4 targeted tests for PR05-005 / PR06-005 (LLM retries/sanitization) and PR06-003 (ingestion)."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.ai.interfaces.llm_provider import LLMRequest
from backend.ai.manager import LLMProviderManager
from backend.ai.providers.openrouter import OpenRouterProvider
from backend.core.exceptions import LLMProviderException
from backend.document.workers.ingestion import _do_process_job


@pytest.mark.asyncio
async def test_pr05_005_and_pr06_005_openrouter_429_stops_loop_and_manager_sanitizes():
    mock_resp = MagicMock()
    mock_resp.status_code = 429
    mock_resp.text = "upstream quota key sk-secret-key exhausted"
    mock_resp.headers = {"Retry-After": "1"}

    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    provider = OpenRouterProvider()
    provider._settings = SimpleNamespace(
        models=["m1", "m2", "m3"],
        lite_models=["m1"],
        base_url="https://openrouter.ai/api/v1",
        request_timeout=10.0,
        temperature=0.2,
        max_tokens=512,
        max_output_tokens=512,
    )
    provider._http_client = mock_client
    provider._headers = {"Authorization": "Bearer sk-secret-key"}

    req = LLMRequest(prompt="hello", system_instruction="sys", model="m1")
    with pytest.raises(LLMProviderException) as exc:
        await provider.generate(req)
    # 429 must break out immediately after 1st model (no 3x amplification)
    assert mock_client.post.await_count == 1
    assert exc.value.status_code == 429
    assert "sk-secret-key" not in exc.value.message

    # Manager must sanitize final LLMProviderException and not retry exhausted 429
    mgr = LLMProviderManager(
        circuit_breaker=MagicMock(
            check_state=AsyncMock(return_value="CLOSED"),
            is_allowed=AsyncMock(return_value=True),
            record_failure=AsyncMock(),
            release_canary_lock=AsyncMock(),
        )
    )
    mgr._get_priority_list = MagicMock(return_value=["openrouter"])
    mgr._get_retry_config = MagicMock(return_value=(3, 0.01))

    mock_provider = MagicMock()
    mock_provider.generate = AsyncMock(side_effect=exc.value)

    with patch("backend.ai.manager.ProviderRegistry.get_provider", return_value=mock_provider):
        with pytest.raises(LLMProviderException) as mgr_exc:
            await mgr.generate(req)
    # Each configured provider is called at most once (no 429 retry amplification)
    assert mock_provider.generate.await_count <= 2
    assert "openrouter" not in mgr_exc.value.message.lower()
    assert mgr_exc.value.detail == {"error_code": "LLM_UNAVAILABLE"}


@pytest.mark.asyncio
async def test_pr06_003_ingestion_uses_fresh_error_session_after_rollback():
    job_id = str(uuid.uuid4())
    doc_id = uuid.uuid4()
    ver_id = uuid.uuid4()
    tenant_id = str(uuid.uuid4())

    job = SimpleNamespace(
        id=uuid.UUID(job_id),
        document_id=doc_id,
        version_id=ver_id,
        status="PENDING",
        current_step="upload",
        retry_count=0,
        max_retries=3,
        error_code=None,
        error_message=None,
        completed_at=None,
        dispatch_state=None,
        claimed_at=None,
    )
    doc = SimpleNamespace(
        id=doc_id,
        tenant_id=tenant_id,
        status="UPLOADED",
        source_type="file",
        filename="test.pdf",
        original_filename="test.pdf",
        versions=[
            SimpleNamespace(
                id=ver_id,
                is_active_vector=False,
                storage_object=SimpleNamespace(object_key="k1"),
            )
        ],
    )

    main_session = MagicMock()
    main_session.rollback = AsyncMock()
    main_session.commit = AsyncMock()
    main_session.close = AsyncMock()
    err_session = MagicMock()
    err_session.get = AsyncMock(return_value=doc)
    err_session.commit = AsyncMock()

    sessions = [main_session, err_session]

    @asynccontextmanager
    async def fake_factory():
        yield sessions.pop(0)

    mock_task = MagicMock()
    mock_task.retry = MagicMock(side_effect=RuntimeError("celery_retry_triggered"))

    mock_job_repo = MagicMock()
    mock_job_repo.get_by_id = AsyncMock(return_value=job)
    mock_doc_repo = MagicMock()
    mock_doc_repo.get_by_id_with_versions = AsyncMock(side_effect=RuntimeError("boom in main_session"))

    @asynccontextmanager
    async def fake_lock(*args, **kwargs):
        yield "tok"

    with (
        patch("backend.document.workers.ingestion.JobRepository", return_value=mock_job_repo),
        patch("backend.document.workers.ingestion.DocumentRepository", return_value=mock_doc_repo),
        patch("backend.document.workers.ingestion.DocumentEventRepository", return_value=MagicMock(append_event=AsyncMock())),
        patch("backend.document.storage.factory.StorageProviderFactory.get_provider", return_value=MagicMock()),
        patch("backend.cache.client.get_redis_client", return_value=None),
        patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock),
    ):
        with pytest.raises(RuntimeError, match="celery_retry_triggered"):
            await _do_process_job(mock_task, job_id, fake_factory)

    main_session.rollback.assert_awaited_once()
    err_session.commit.assert_awaited_once()
    assert job.status == "RETRYING"
    assert job.retry_count == 1


@pytest.mark.asyncio
async def test_pr06_007_lifecycle_exception_maps_to_canonical_error_response():
    from fastapi import Request
    from backend.core.exceptions.base import ApplicationException
    from backend.core.exceptions.handlers import raguard_exception_handler
    from backend.services.user_lifecycle import (
        LifecycleException,
        ReauthenticationFailedException,
        SoleWorkspaceOwnerConflictException,
    )

    assert issubclass(LifecycleException, ApplicationException)
    req = Request({"type": "http", "method": "POST", "path": "/api/v1/users/me/deactivate", "headers": []})
    req.state.correlation_id = "cid-lifecycle-1"

    exc = SoleWorkspaceOwnerConflictException(["Acme"])
    resp = await raguard_exception_handler(req, exc)
    assert resp.status_code == 409
    assert b"WORKSPACE_CONFLICT" in resp.body

    reauth_exc = ReauthenticationFailedException("Invalid password")
    reauth_resp = await raguard_exception_handler(req, reauth_exc)
    assert reauth_resp.status_code == 401
    assert b"AUTH_001" in reauth_resp.body


@pytest.mark.asyncio
async def test_reviewer_mid_stream_llm_exception_sanitized():
    mgr = LLMProviderManager(
        circuit_breaker=MagicMock(
            check_state=AsyncMock(return_value="CLOSED"),
            is_allowed=AsyncMock(return_value=True),
            record_success=AsyncMock(),
            record_failure=AsyncMock(),
            release_canary_lock=AsyncMock(),
        )
    )
    mgr._get_priority_list = MagicMock(return_value=["openrouter"])
    mgr._get_retry_config = MagicMock(return_value=(1, 0.01))

    async def failing_stream(_req):
        yield "partial chunk"
        raise RuntimeError("upstream secret-token-xyz failure on api.openrouter.ai")

    mock_provider = MagicMock()
    mock_provider.stream = failing_stream

    req = LLMRequest(prompt="hello", system_instruction="sys", model="m1")
    with patch("backend.ai.manager.ProviderRegistry.get_provider", return_value=mock_provider):
        gen = mgr.stream(req)
        first = await gen.__anext__()
        assert first == "partial chunk"
        with pytest.raises(LLMProviderException) as exc:
            await gen.__anext__()

    assert "openrouter" not in exc.value.message.lower()
    assert "secret-token-xyz" not in exc.value.message
    assert exc.value.detail == {
        "error_code": "LLM_STREAM_INTERRUPTED",
        "chunks_yielded": 1,
        "is_interrupted": True,
    }
