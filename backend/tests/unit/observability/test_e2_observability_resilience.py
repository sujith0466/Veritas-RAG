"""Enterprise-2 Observability & Telemetry Regression Tests (Docker-free)."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
import pytest
import structlog

from backend.core.config.logging import LoggingSettings
from backend.core.logging.config import configure_logging
from backend.core.logging.middleware import RequestLoggingMiddleware
from backend.core.middleware.observability import ObservabilityMiddleware, _resolve_route_template
from backend.observability.logging.pii_masker import mask_string_value
from backend.observability.metrics.prometheus import (
    DB_QUERY_DURATION_SECONDS,
    REDIS_COMMAND_DURATION_SECONDS,
    RETRIEVAL_VALIDATION_ERRORS_TOTAL,
)
from backend.tasks.celery_app import (
    cleanup_task_trace_context,
    extract_task_trace_context,
    inject_task_trace_context,
)


def test_retrieval_validation_counter_has_no_tenant_id_label() -> None:
    assert "tenant_id" not in RETRIEVAL_VALIDATION_ERRORS_TOTAL._labelnames
    assert list(RETRIEVAL_VALIDATION_ERRORS_TOTAL._labelnames) == ["stage"]


def test_db_and_redis_latency_histograms_registered() -> None:
    assert list(DB_QUERY_DURATION_SECONDS._labelnames) == ["operation"]
    assert list(REDIS_COMMAND_DURATION_SECONDS._labelnames) == ["command"]


def test_observability_middleware_normalizes_routes_and_streams() -> None:
    app = FastAPI()
    app.add_middleware(ObservabilityMiddleware)

    @app.get("/api/v1/workspaces/{workspace_id}/items")
    async def get_items(workspace_id: str) -> dict[str, str]:
        return {"ws": workspace_id}

    @app.get("/api/v1/stream-test")
    async def stream_test() -> StreamingResponse:
        async def _gen():
            yield b"data: hello\n\n"
            yield b"data: world\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    client = TestClient(app)
    resp = client.get("/api/v1/workspaces/11111111-1111-1111-1111-111111111111/items")
    assert resp.status_code == 200

    # Unmatched path must normalize to /__unmatched__ (bounded cardinality)
    scope_404 = {"type": "http", "method": "GET", "path": "/nonexistent/uuid/12345", "app": app}
    assert _resolve_route_template(scope_404) == "/__unmatched__"

    stream_resp = client.get("/api/v1/stream-test")
    assert stream_resp.status_code == 200
    assert "hello" in stream_resp.text


def test_logging_defaults_json_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    assert LoggingSettings().format == "json"

    monkeypatch.setenv("APP_ENVIRONMENT", "development")
    assert LoggingSettings().format == "console"


def test_pii_masker_redacts_dsn_credentials() -> None:
    raw = "Connection failed to postgresql+asyncpg://raguard_app:SuperSecretPass123@db.internal:5432/raguard_db"
    masked = mask_string_value(raw)
    assert "SuperSecretPass123" not in masked
    assert "[DSN_PASSWORD_MASKED]" in masked

    redis_raw = "Error on redis://default:RedisSecret99@redis:6379/0"
    redis_masked = mask_string_value(redis_raw)
    assert "RedisSecret99" not in redis_masked
    assert "[DSN_PASSWORD_MASKED]" in redis_masked


def test_stdlib_logging_uses_processor_formatter(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(log_level="INFO", log_format="json")
    std_logger = logging.getLogger("test.stdlib.masking")
    std_logger.info("DB error postgresql+asyncpg://u:TopSecret@host:5432/db")
    out = capsys.readouterr().out
    assert "TopSecret" not in out
    assert "[DSN_PASSWORD_MASKED]" in out


def test_request_logging_middleware_clears_contextvars_on_error() -> None:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/boom")
    async def boom() -> None:
        structlog.contextvars.bind_contextvars(leaked_key="should_clear")
        raise RuntimeError("boom")

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/boom")
    assert resp.status_code == 500
    assert "leaked_key" not in structlog.contextvars.get_contextvars()


def test_celery_trace_and_correlation_propagation() -> None:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(correlation_id="corr-e2-123")
    headers: dict[str, str] = {}
    inject_task_trace_context(headers=headers)
    assert headers.get("correlation_id") == "corr-e2-123"

    mock_task = MagicMock()
    mock_task.name = "test.sample_task"
    mock_task.request = MagicMock(headers=headers)

    with patch("backend.database.rls.set_rls_context"), patch("backend.database.rls.clear_rls_context"):
        extract_task_trace_context(task_id="task-abc", task=mock_task, kwargs={"tenant_id": "t-1"})
        ctx_vars = structlog.contextvars.get_contextvars()
        assert ctx_vars.get("correlation_id") == "corr-e2-123"
        assert ctx_vars.get("celery_task_id") == "task-abc"
        cleanup_task_trace_context(task_id="task-abc", task=mock_task, state="SUCCESS")
    assert structlog.contextvars.get_contextvars() == {}
