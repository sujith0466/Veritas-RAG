"""Observability middleware for HTTP request metrics and distributed tracing.

Implemented as a pure ASGI middleware so that:
1. Route templates are resolved cleanly without unbounded raw-path cardinality.
2. OpenTelemetry spans and HTTP duration histograms cover the full lifetime of
   streaming responses (e.g., SSE) rather than closing when headers are sent.
"""

from contextlib import nullcontext
import time
from typing import Any

from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send
import structlog

from backend.observability.metrics import (
    HTTP_REQUESTS_ACTIVE,
    record_error_metric,
    record_http_request,
)
from backend.observability.tracing import get_tracer
from backend.observability.tracing.propagation import extract_trace_context

logger = structlog.get_logger(__name__)

_SKIP_PATHS = frozenset(
    {
        "/metrics",
        "/api/v1/metrics",
        "/health",
        "/health/live",
        "/health/ready",
        "/health/startup",
        "/ready",
    }
)


def _resolve_route_template(scope: Scope) -> str:
    """Resolve the parameterized FastAPI/Starlette route path to bound metric cardinality."""
    route = scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)

    app = scope.get("app")
    router = getattr(app, "router", None) if app is not None else None
    routes = getattr(router, "routes", None) if router is not None else None
    if routes:
        for candidate in routes:
            try:
                match, _ = candidate.matches(scope)
                if match == Match.FULL and hasattr(candidate, "path"):
                    return str(candidate.path)
            except Exception:
                continue

    return "/__unmatched__"


def _extract_headers(scope: Scope) -> dict[str, str]:
    """Decode ASGI raw headers into a case-preserving dict for trace extraction."""
    headers: dict[str, str] = {}
    for raw_name, raw_value in scope.get("headers", ()):
        try:
            headers[raw_name.decode("latin-1")] = raw_value.decode("latin-1")
        except Exception:
            continue
    return headers


class ObservabilityMiddleware:
    """Pure ASGI middleware for Prometheus metrics and OpenTelemetry tracing."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_path = scope.get("path", "")
        if raw_path in _SKIP_PATHS:
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        endpoint = _resolve_route_template(scope)
        state = scope.get("state") or {}
        correlation_id = state.get("correlation_id", "unknown")

        tracer = get_tracer()
        parent_ctx = extract_trace_context(_extract_headers(scope))

        HTTP_REQUESTS_ACTIVE.labels(method=method, endpoint=endpoint).inc()
        start_time = time.perf_counter()
        status_code = 500
        span_cm: Any = (
            tracer.start_as_current_span(f"{method} {endpoint}", context=parent_ctx)
            if tracer is not None and hasattr(tracer, "start_as_current_span")
            else nullcontext(None)
        )

        try:
            with span_cm as span:
                trace_id_hex: str | None = None
                if span is not None:
                    span.set_attribute("http.method", method)
                    span.set_attribute("http.target", endpoint)
                    span.set_attribute("correlation_id", str(correlation_id))
                    ctx = span.get_span_context() if hasattr(span, "get_span_context") else None
                    if ctx and getattr(ctx, "trace_id", 0):
                        trace_id_hex = format(ctx.trace_id, "032x")

                async def send_wrapper(message: Message) -> None:
                    nonlocal status_code
                    if message["type"] == "http.response.start":
                        status_code = int(message.get("status", 500))
                        if span is not None:
                            span.set_attribute("http.status_code", status_code)
                        if trace_id_hex:
                            headers = list(message.get("headers", []))
                            headers.append((b"x-trace-id", trace_id_hex.encode("ascii")))
                            message = {**message, "headers": headers}
                    await send(message)

                try:
                    await self.app(scope, receive, send_wrapper)
                except Exception as exc:
                    status_code = 500
                    if span is not None and hasattr(span, "record_exception"):
                        span.record_exception(exc)
                    record_error_metric("SYS_500", "http_middleware")
                    raise
        finally:
            duration = time.perf_counter() - start_time
            HTTP_REQUESTS_ACTIVE.labels(method=method, endpoint=endpoint).dec()
            record_http_request(method, endpoint, status_code, duration)
            if status_code >= 500:
                record_error_metric(f"SYS_{status_code}", "http_request")
