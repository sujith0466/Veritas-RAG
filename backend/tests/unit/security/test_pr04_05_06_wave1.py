"""Wave 1 targeted tests for PR04-001, PR05-001, PR06-004, PR06-007, PR06-008, PR06-009."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError
import structlog

from backend.api.v1.routes import auth as auth_routes
from backend.api.v1.routes.knowledge_base import rollback_reindex_job
from backend.cache.locks import acquire_lock
from backend.core.auth.middleware import JWTAuthenticationMiddleware
from backend.core.exceptions.handlers import get_exception_handlers
from backend.core.exceptions.infrastructure import CacheConnectionException
from backend.core.middleware.concurrency import SSEConcurrencyLimiterMiddleware
from backend.core.middleware.correlation import CorrelationIDMiddleware


def test_pr04_001_refresh_cookie_path_includes_logout_route():
    # Set cookie on login/refresh must use path="/api/v1/auth" so /api/v1/auth/logout receives it
    import inspect

    src = inspect.getsource(auth_routes)
    assert 'path="/api/v1/auth/refresh"' not in src
    assert 'path="/api/v1/auth"' in src


def test_pr05_001_http_exception_handler_preserves_429_headers_and_correlation_id():
    app = FastAPI()
    app.add_middleware(CorrelationIDMiddleware)
    for exc_type, handler in get_exception_handlers():
        app.add_exception_handler(exc_type, handler)

    @app.get("/limited")
    async def _limited():
        raise HTTPException(
            status_code=429,
            detail="Too many requests",
            headers={
                "Retry-After": "42",
                "X-RateLimit-Limit": "5",
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": "42",
            },
        )

    client = TestClient(app)
    resp = client.get("/limited", headers={"X-Correlation-ID": "cid-429-test"})
    assert resp.status_code == 429
    assert resp.headers["Retry-After"] == "42"
    assert resp.headers["X-RateLimit-Limit"] == "5"
    assert resp.headers["X-RateLimit-Remaining"] == "0"
    assert resp.headers["X-RateLimit-Reset"] == "42"
    assert resp.headers["X-Correlation-ID"] == "cid-429-test"
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "RATE_001"
    assert body["error"]["request_id"] == "cid-429-test"


def test_pr06_004_sqlalchemy_operational_error_maps_to_503_db_001():
    app = FastAPI()
    app.add_middleware(CorrelationIDMiddleware)
    for exc_type, handler in get_exception_handlers():
        app.add_exception_handler(exc_type, handler)

    @app.get("/db-fail")
    async def _db_fail():
        raise OperationalError("SELECT 1", {}, Exception("connection refused postgres:secret"))

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/db-fail")
    assert resp.status_code == 503
    assert resp.headers.get("Retry-After") == "5"
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "DB_001"
    assert "secret" not in str(body)
    assert "SELECT 1" not in str(body)


@pytest.mark.asyncio
async def test_pr06_004_knowledge_base_rollback_sanitizes_runtime_error():
    mock_db = AsyncMock()
    with patch("backend.api.v1.routes.knowledge_base.VectorReindexService") as mock_svc_cls:
        mock_svc_cls.return_value.rollback_job = AsyncMock(
            side_effect=RuntimeError("internal secret path /var/lib/pg")
        )
        with pytest.raises(HTTPException) as exc:
            await rollback_reindex_job(uuid.uuid4(), uuid.uuid4(), db=mock_db, current_user=MagicMock())
    assert exc.value.status_code == 500
    assert "/var/lib/pg" not in str(exc.value.detail)
    assert exc.value.detail == "Failed to rollback reindex job"


def test_pr06_007_and_008_middleware_envelopes_and_correlation_binding():
    app = FastAPI()
    # Register innermost first (LIFO): SSE -> JWT -> CorrelationID
    app.add_middleware(SSEConcurrencyLimiterMiddleware, max_concurrent_streams=0)
    app.add_middleware(JWTAuthenticationMiddleware)
    app.add_middleware(CorrelationIDMiddleware)

    @app.post("/api/v1/chat/sessions/abc/stream")
    async def _stream():
        return {"ok": True}

    @app.get("/api/v1/protected")
    async def _protected():
        return {"ok": True}

    client = TestClient(app)

    # 1. SSEConcurrencyLimiterMiddleware returns canonical ErrorResponse + X-Correlation-ID
    r_sse = client.post(
        "/api/v1/chat/sessions/abc/stream",
        headers={"X-Correlation-ID": "cid-sse-1"},
    )
    assert r_sse.status_code == 503
    assert r_sse.headers["Retry-After"] == "5"
    assert r_sse.headers["X-Correlation-ID"] == "cid-sse-1"
    b_sse = r_sse.json()
    assert b_sse["success"] is False
    assert b_sse["error"]["code"] == "RATE_002"
    assert b_sse["error"]["request_id"] == "cid-sse-1"
    assert "detail" in b_sse["error"]

    # 2. JWTAuthenticationMiddleware invalid token returns canonical ErrorResponse
    r_jwt = client.get(
        "/api/v1/protected",
        headers={"Authorization": "Bearer invalid.jwt.token", "X-Correlation-ID": "cid-jwt-1"},
    )
    assert r_jwt.status_code == 401
    assert r_jwt.headers["X-Correlation-ID"] == "cid-jwt-1"
    b_jwt = r_jwt.json()
    assert b_jwt["success"] is False
    assert b_jwt["error"]["code"] == "AUTH_001"
    assert b_jwt["error"]["request_id"] == "cid-jwt-1"
    # Verify contextvars unbound after dispatch
    assert "correlation_id" not in structlog.contextvars.get_contextvars()


@pytest.mark.asyncio
async def test_pr06_009_acquire_lock_translates_redis_error_to_cache_connection_exception():
    mock_redis = MagicMock()
    mock_redis.set = AsyncMock(side_effect=RedisConnectionError("redis down"))
    with patch("backend.cache.locks.get_redis_client", return_value=mock_redis):
        with pytest.raises(CacheConnectionException):
            async with acquire_lock("wave1-test-lock"):
                pass


@pytest.mark.asyncio
async def test_pr06_009_notifications_ws_handles_none_redis_client():
    import json
    from backend.api.v1.routes.notifications import websocket_notifications

    ws = MagicMock()
    ws.accept = AsyncMock()
    ws.receive_text = AsyncMock(return_value=json.dumps({"type": "auth", "token": "tok"}))
    ws.close = AsyncMock()

    user_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    mock_user = SimpleNamespace(id=user_id, tenant_id=tenant_id, email="u@example.com")

    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=uuid.uuid4())))
    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("backend.api.v1.routes.notifications.get_user_from_token", new_callable=AsyncMock, return_value=mock_user),
        patch("backend.database.engine.get_session_factory", return_value=MagicMock(return_value=mock_ctx)),
        patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock),
        patch("backend.api.v1.routes.notifications.get_redis_client", return_value=None),
    ):
        await websocket_notifications(ws)

    ws.close.assert_awaited_once()
    assert ws.close.call_args.kwargs["code"] == 1013


@pytest.mark.asyncio
async def test_pr06_008_chat_orchestrator_sse_active_streams_decrements_on_pre_stream_exception():
    from backend.modules.chat.services.chat_orchestrator import ChatOrchestrator, SSE_ACTIVE_STREAMS

    before = SSE_ACTIVE_STREAMS._value.get()
    orchestrator = ChatOrchestrator(ai_wrapper_service=MagicMock())
    uid = uuid.uuid4()
    tid = uuid.uuid4()

    default_res = MagicMock(
        scalar_one_or_none=MagicMock(
            return_value=SimpleNamespace(
                id=tid,
                tenant_id=tid,
                user_id=uid,
                workspace_id=tid,
                role="MEMBER",
                status="ACTIVE",
                preferences={},
            )
        ),
        scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))),
    )
    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=default_res)
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    mock_session.commit = AsyncMock()
    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("backend.modules.chat.services.chat_orchestrator.get_session_factory", return_value=MagicMock(return_value=mock_ctx)),
        patch("backend.modules.chat.services.chat_orchestrator.get_redis_client", return_value=None),
        patch("backend.modules.chat.services.chat_orchestrator.AIWrapperRequest", side_effect=RuntimeError("pre-stream failure")),
    ):
        with pytest.raises(RuntimeError, match="pre-stream failure"):
            async for _ in orchestrator.stream_chat(
                session_id="s1",
                tenant_id=str(tid),
                user_id=str(uid),
                query="hello",
                correlation_id="cid-sse-gauge",
            ):
                pass

    after = SSE_ACTIVE_STREAMS._value.get()
    assert after == before
