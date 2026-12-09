"""Wave 3 targeted tests for PR05-002, PR05-003, PR05-004, PR05-006, PR05-007, PR05-008."""

import os
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request

from backend.ai.api import routes as ai_routes
from backend.api.v1.routes import admin_documents as admin_doc_routes
from backend.api.v1.routes import auth as auth_routes
from backend.api.v1.routes import storage as storage_routes
from backend.core.dependencies.rate_limit import AUTH_ACTIONS, RateLimit
from backend.core.middleware.concurrency import SSEConcurrencyLimiterMiddleware
from backend.core.middleware.correlation import CorrelationIDMiddleware
from backend.modules.embedding.api import routes as emb_routes
from backend.modules.generation.api import routes as gen_routes
from backend.modules.retrieval.api import routes as ret_routes
from backend.services.auth.password_reset_service import PasswordResetService
from backend.services.workspace.invitation_service import (
    InvitationRateLimitError,
    InvitationRateLimiter,
)


def _route_has_rate_limit(router, path_suffix: str, method: str = "POST") -> bool:
    for r in router.routes:
        methods = getattr(r, "methods", set())
        if getattr(r, "path", "").endswith(path_suffix) and method in methods:
            for dep in getattr(r, "dependencies", []):
                fn = getattr(dep, "dependency", None)
                if fn and "rate_limit" in fn.__code__.co_name:
                    return True
    return False


def test_pr05_002_003_008_endpoints_have_rate_limit_and_auth_actions_fail_closed():
    for action in ("refresh", "logout", "sso-login", "sso-callback", "join-intent"):
        assert action in AUTH_ACTIONS

    assert _route_has_rate_limit(auth_routes.router, "/logout", "POST")
    assert _route_has_rate_limit(auth_routes.router, "/refresh", "POST")
    assert _route_has_rate_limit(auth_routes.router, "/join-intent", "POST")
    assert _route_has_rate_limit(auth_routes.router, "/join-intent/{intent_id}", "GET")
    assert _route_has_rate_limit(auth_routes.router, "/sso/login/{provider}", "GET")
    assert _route_has_rate_limit(auth_routes.router, "/sso/callback/{provider}", "GET")

    from pathlib import Path
    bulk_src = Path("backend/api/v1/endpoints/bulk_uploads.py").read_text(encoding="utf-8")
    assert 'RateLimit("bulk_uploads", 10, 60, domain="documents")' in bulk_src
    assert 'RateLimit("bulk_uploads_progress", 60, 60, domain="documents")' in bulk_src
    assert 'RateLimit("bulk_uploads_cancel", 30, 60, domain="documents")' in bulk_src
    assert "bulk_uploads" not in Path("backend/api/v1/router.py").read_text(encoding="utf-8")
    assert _route_has_rate_limit(emb_routes.router, "/jobs", "POST")
    assert _route_has_rate_limit(gen_routes.router, "/generate/grounded", "POST")
    assert _route_has_rate_limit(gen_routes.router, "/generate/stream", "POST")
    assert _route_has_rate_limit(ai_routes.router, "/stream", "POST")
    assert _route_has_rate_limit(ai_routes.router, "/generate", "POST")
    assert _route_has_rate_limit(ret_routes.router, "/sandbox", "POST")
    assert _route_has_rate_limit(admin_doc_routes.router, "/pipeline-health", "GET")
    assert _route_has_rate_limit(storage_routes.router, "/{bucket}/{filename:path}", "GET")


@pytest.mark.asyncio
async def test_pr05_004_distributed_invitation_rate_limiter_uses_redis():
    limiter = InvitationRateLimiter()
    ws_id = uuid.uuid4()
    inv_id = uuid.uuid4()
    mock_redis = MagicMock()

    with (
        patch("backend.cache.client.get_redis_client", return_value=mock_redis),
        patch("backend.cache.rate_limit.RateLimiter.check_limit", new_callable=AsyncMock) as mock_check,
    ):
        await limiter.check_and_record_async(ws_id, inv_id, "Invitee@Example.com")
    assert mock_check.await_count == 3

    from backend.cache.rate_limit import RateLimitExceeded

    with (
        patch("backend.cache.client.get_redis_client", return_value=mock_redis),
        patch(
            "backend.cache.rate_limit.RateLimiter.check_limit",
            new_callable=AsyncMock,
            side_effect=RateLimitExceeded("limit hit", retry_after=60),
        ),
    ):
        with pytest.raises(InvitationRateLimitError):
            await limiter.check_and_record_async(ws_id, inv_id, "Invitee@Example.com")


def test_pr05_004_distributed_sse_concurrency_per_tenant_rejection():
    app = FastAPI()
    app.add_middleware(SSEConcurrencyLimiterMiddleware, max_concurrent_streams=10, max_tenant_streams=2)
    app.add_middleware(CorrelationIDMiddleware)

    @app.post("/api/v1/ai/stream")
    async def _ai_stream():
        return {"ok": True}

    mock_redis = MagicMock()
    mock_redis.eval = AsyncMock(return_value=[0, 2])
    mock_redis.zrem = AsyncMock()

    client = TestClient(app)
    with patch("backend.core.middleware.concurrency.get_redis_client", return_value=mock_redis):
        resp = client.post("/api/v1/ai/stream")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "RATE_002"
    mock_redis.eval.assert_awaited_once()


@pytest.mark.asyncio
async def test_pr05_006_password_reset_fails_closed_when_redis_none_in_production():
    session = MagicMock()
    with patch("backend.services.auth.password_reset_service.get_redis_client", return_value=None):
        svc = PasswordResetService(session)

    with patch.dict(os.environ, {"APP_ENVIRONMENT": "production", "ENVIRONMENT": "production"}, clear=False):
        from backend.core.config import get_settings

        get_settings.cache_clear()
        try:
            with pytest.raises(HTTPException) as exc:
                await svc._enforce_redis_cooldown_and_velocity(
                    cooldown_key="cd",
                    velocity_key="vel",
                    cooldown_detail="wait",
                    velocity_detail="too many",
                    log_context={},
                    redis_error_log="err",
                )
            assert exc.value.status_code == 503
            assert exc.value.headers.get("Retry-After") == "30"
        finally:
            get_settings.cache_clear()


def test_pr05_007_streaming_response_preserves_rate_limit_headers():
    app = FastAPI()
    app.add_middleware(CorrelationIDMiddleware)

    from fastapi import Depends

    @app.get("/stream-rl", dependencies=[Depends(RateLimit("stream_rl", 10, 60))])
    async def _stream():
        async def _gen():
            yield b"data: {}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    mock_redis = MagicMock()
    mock_redis.eval = AsyncMock(return_value=[1, 9, 0])

    client = TestClient(app)
    with patch("backend.cache.rate_limit.get_redis_client", return_value=mock_redis):
        resp = client.get("/stream-rl")
    assert resp.status_code == 200
    assert resp.headers["X-RateLimit-Limit"] == "10"
    assert resp.headers["X-RateLimit-Remaining"] == "9"
    assert resp.headers["X-RateLimit-Reset"] == "60"
