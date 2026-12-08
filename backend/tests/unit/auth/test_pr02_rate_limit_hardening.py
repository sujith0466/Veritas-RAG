"""PR-02 rate-limit hardening tests: fail-closed auth actions, alias sharing, atomic concurrency, and normalization."""

import asyncio
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

from backend.api.v1.routes import auth as auth_routes
from backend.core.dependencies.rate_limit import AUTH_ACTIONS, RateLimit
from backend.services.auth.password_reset_service import PasswordResetService


class _AtomicLuaRedisEmulator:
    """Thread/async-safe in-memory emulator of _LUA_COOLDOWN_VELOCITY."""

    def __init__(self) -> None:
        self.store: dict[str, int | str] = {}
        self._lock = asyncio.Lock()

    async def eval(self, script, numkeys, cooldown_key, velocity_key, cooldown_ttl, max_requests, window_ttl):
        async with self._lock:
            # Yield once to prove concurrent callers serialize at the Lua boundary
            await asyncio.sleep(0)
            if cooldown_key in self.store:
                return [0, 1]
            req_count = int(self.store.get(velocity_key, 0))
            if req_count >= int(max_requests):
                return [0, 2]
            self.store[cooldown_key] = "1"
            new_count = req_count + 1
            self.store[velocity_key] = new_count
            return [1, new_count]


def _make_request_and_response(ip: str = "198.51.100.10"):
    req = SimpleNamespace(
        state=SimpleNamespace(client_ip=ip),
        client=SimpleNamespace(host=ip),
    )
    resp = SimpleNamespace(headers={})
    return req, resp


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action",
    [
        "forgot-password",
        "reset-password",
        "password-reset-request",
        "password-reset-verify",
        "password-reset-complete",
        "password-otp-reset",
        "change-password",
        "change-password-request-code",
        "change-password-verify-code",
        "change-password-complete",
    ],
)
async def test_all_password_recovery_actions_fail_closed_on_redis_outage(action: str):
    assert action in AUTH_ACTIONS
    dep = RateLimit(action, 5, 300)
    req, resp = _make_request_and_response()

    mock_redis = MagicMock()
    mock_redis.eval = AsyncMock(side_effect=RedisError("redis down"))

    with patch("backend.cache.rate_limit.get_redis_client", return_value=mock_redis):
        with pytest.raises(HTTPException) as exc:
            await dep(req, resp)
    assert exc.value.status_code == 429


def test_legacy_alias_routes_share_canonical_rate_limit_keys():
    route_deps: dict[str, list] = {}
    for route in auth_routes.router.routes:
        if hasattr(route, "path") and hasattr(route, "dependencies"):
            route_deps[route.path] = route.dependencies

    def _extract_action(suffix: str) -> str:
        matching = [deps for p, deps in route_deps.items() if p.endswith(suffix)]
        assert matching, f"Route ending with {suffix} not found"
        dep_call = matching[0][0].dependency
        idx = dep_call.__code__.co_freevars.index("action")
        return dep_call.__closure__[idx].cell_contents

    assert _extract_action("/password/otp/request") == _extract_action("/password-reset/request")
    assert _extract_action("/password/otp/verify") == _extract_action("/password-reset/verify")


@pytest.mark.asyncio
async def test_concurrent_forgot_password_requests_cannot_bypass_atomic_cooldown():
    emulator = _AtomicLuaRedisEmulator()
    session = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()

    with patch("backend.services.auth.password_reset_service.get_redis_client", return_value=emulator):
        service = PasswordResetService(session)
    service.user_repo = MagicMock()
    service.user_repo.get_by_email = AsyncMock(return_value=None)

    async def _call(email_variant: str):
        with patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock):
            await service.generate_and_send_reset_token(email_variant)

    variants = ["  User@Example.COM ", "user@example.com", "USER@example.com  "] * 3 + ["user@example.com"]
    results = await asyncio.gather(*(_call(v) for v in variants), return_exceptions=True)

    successes = [r for r in results if r is None]
    rate_limited = [r for r in results if isinstance(r, HTTPException) and r.status_code == 429]
    assert len(successes) == 1
    assert len(rate_limited) == 9


@pytest.mark.asyncio
async def test_cooldown_expiry_and_velocity_limit_3_per_900s():
    emulator = _AtomicLuaRedisEmulator()
    session = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()

    with patch("backend.services.auth.password_reset_service.get_redis_client", return_value=emulator):
        service = PasswordResetService(session)
    service.user_repo = MagicMock()
    service.user_repo.get_by_email = AsyncMock(return_value=None)

    with patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock):
        for i in range(3):
            await service.generate_and_send_reset_token("target@example.com")
            # Simulate cooldown TTL expiry between legitimate spaced requests
            cooldown_keys = [k for k in emulator.store if ":cooldown:" in k]
            for k in cooldown_keys:
                del emulator.store[k]

        # 4th request within 900s velocity window must be rejected even after cooldown expires
        with pytest.raises(HTTPException) as exc:
            await service.generate_and_send_reset_token("target@example.com")
        assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_email_rate_limit_redis_error_returns_503_without_enumeration():
    mock_redis = MagicMock()
    mock_redis.eval = AsyncMock(side_effect=RedisError("connection refused"))
    session = MagicMock()

    with patch("backend.services.auth.password_reset_service.get_redis_client", return_value=mock_redis):
        service = PasswordResetService(session)

    with patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock):
        with pytest.raises(HTTPException) as exc:
            await service.generate_and_send_reset_token("anyone@example.com")
    assert exc.value.status_code == 503
    assert "anyone@example.com" not in exc.value.detail
