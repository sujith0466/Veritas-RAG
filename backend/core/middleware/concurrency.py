"""SSE Concurrency Limiter Middleware.

Protects the API container from exhaustion and OOMKill by bounding
concurrent active Server-Sent Event (SSE) streaming connections globally
and per tenant using distributed Redis leases (with local fallback).
"""

import asyncio
import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from backend.cache.client import get_redis_client
from backend.core.config import get_settings

logger = structlog.get_logger(__name__)

_LUA_SSE_ACQUIRE = """
local global_key = KEYS[1]
local tenant_key = KEYS[2]
local now = tonumber(ARGV[1])
local exp = tonumber(ARGV[2])
local global_limit = tonumber(ARGV[3])
local tenant_limit = tonumber(ARGV[4])
local lease_id = ARGV[5]
local ttl = tonumber(ARGV[6])

redis.call('ZREMRANGEBYSCORE', global_key, '-inf', now)
if redis.call('ZCARD', global_key) >= global_limit then
    return {0, 1}
end

if tenant_key ~= '' then
    redis.call('ZREMRANGEBYSCORE', tenant_key, '-inf', now)
    if redis.call('ZCARD', tenant_key) >= tenant_limit then
        return {0, 2}
    end
    redis.call('ZADD', tenant_key, exp, lease_id)
    redis.call('EXPIRE', tenant_key, ttl)
end

redis.call('ZADD', global_key, exp, lease_id)
redis.call('EXPIRE', global_key, ttl)
return {1, 0}
"""


class SSEConcurrencyLimiterMiddleware(BaseHTTPMiddleware):
    """Enforces distributed global and per-tenant concurrency limits on SSE streams."""

    def __init__(
        self,
        app: ASGIApp,
        max_concurrent_streams: int | None = None,
        max_tenant_streams: int | None = None,
    ) -> None:
        super().__init__(app)
        self._explicit_max = max_concurrent_streams
        self._explicit_tenant_max = max_tenant_streams
        self._active_streams = 0
        self._lock = asyncio.Lock()

    def _get_max_concurrent(self) -> int:
        if self._explicit_max is not None:
            return self._explicit_max
        return get_settings().security.max_concurrent_sse_streams

    def _get_max_tenant_concurrent(self, global_limit: int) -> int:
        if self._explicit_tenant_max is not None:
            return self._explicit_tenant_max
        if global_limit <= 0:
            return 0
        return min(global_limit, max(5, global_limit // 2))

    def _is_sse_request(self, request: Request) -> bool:
        path = request.url.path
        return request.method == "POST" and (
            (path.startswith("/api/v1/chat/sessions/") and path.endswith("/stream"))
            or path == "/api/v1/ai/stream"
            or path == "/api/v1/generation/generate/stream"
        )

    @property
    def active_streams(self) -> int:
        return self._active_streams

    def _reject_503(self, request: Request) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "RATE_002",
                    "message": "Too many concurrent streaming connections. Please retry shortly.",
                    "detail": {},
                    "request_id": correlation_id,
                },
            },
            headers={"Retry-After": "5", "X-Correlation-ID": correlation_id},
        )

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if not self._is_sse_request(request):
            return await call_next(request)

        max_limit = self._get_max_concurrent()
        tenant_limit = self._get_max_tenant_concurrent(max_limit)

        user_ctx = getattr(request.state, "user_context", None) or getattr(request.state, "user", None)
        tenant_id = getattr(user_ctx, "tenant_id", None) if user_ctx else None
        tenant_key = f"rg:v2:{tenant_id}:sse:streams" if tenant_id else ""
        global_key = "rg:v2:global:sse:streams"
        lease_id = str(uuid.uuid4())

        redis_client = get_redis_client()
        used_redis = False

        if redis_client is not None and max_limit > 0:
            try:
                now = time.time()
                res = await redis_client.eval(
                    _LUA_SSE_ACQUIRE,
                    2,
                    global_key,
                    tenant_key,
                    str(now),
                    str(now + 300),
                    str(max_limit),
                    str(tenant_limit),
                    lease_id,
                    "310",
                )
                used_redis = True
                if not bool(res[0]):
                    logger.warning(
                        "Distributed SSE concurrency limit reached",
                        reason_code=int(res[1]),
                        tenant_id=str(tenant_id) if tenant_id else None,
                        path=request.url.path,
                    )
                    return self._reject_503(request)
            except Exception as exc:
                logger.warning("Redis unavailable for SSE concurrency; falling back to local lock", error=type(exc).__name__)
                used_redis = False

        if not used_redis:
            async with self._lock:
                if self._active_streams >= max_limit:
                    logger.warning(
                        "SSE concurrency limit reached; rejecting new stream",
                        active_streams=self._active_streams,
                        max_limit=max_limit,
                        path=request.url.path,
                    )
                    return self._reject_503(request)
                self._active_streams += 1

        released = False

        async def _release() -> None:
            nonlocal released
            if not released:
                released = True
                if used_redis and redis_client is not None:
                    try:
                        await redis_client.zrem(global_key, lease_id)
                        if tenant_key:
                            await redis_client.zrem(tenant_key, lease_id)
                    except Exception:
                        pass
                else:
                    async with self._lock:
                        self._active_streams = max(0, self._active_streams - 1)

        try:
            response = await call_next(request)
            if hasattr(response, "body_iterator") and response.body_iterator is not None:
                orig_iterator = response.body_iterator

                async def _wrapped_iterator():
                    try:
                        async for chunk in orig_iterator:
                            yield chunk
                    finally:
                        await _release()

                response.body_iterator = _wrapped_iterator()
                return response
            else:
                await _release()
                return response
        except BaseException:
            await _release()
            raise
