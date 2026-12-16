"""Targeted verification tests for Password Security & Authentication Audit remediations (PWD-01..PWD-19)."""

import datetime
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import warnings

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.api.v1.routes.auth import _get_client_ip
from backend.api.v1.schemas.auth import ForgotPasswordRequest, ResetPasswordOTPRequest, VerifyOTPRequest
from backend.core.dependencies.auth import require_active_user
from backend.core.exceptions.auth import AuthenticationException
from backend.core.security.password import get_password_hash, verify_password
from backend.services.auth.auth_service import AuthService, _DUMMY_BCRYPT_HASH
from backend.services.auth.password_reset_service import PasswordResetService


def test_pwd09_13_14_password_hashing_safety_and_dummy_hash():
    # Malformed DB hash returns False instead of raising UnknownHashError (PWD-09)
    assert verify_password("ValidPass123!", "not-a-valid-bcrypt-hash") is False
    assert verify_password("ValidPass123!", "") is False

    # 72-byte UTF-8 ceiling enforced without global monkey-patch (PWD-13)
    with pytest.raises(ValueError, match="72 bytes"):
        get_password_hash("a" * 73)
    assert verify_password("a" * 73, _DUMMY_BCRYPT_HASH) is False

    # Valid cost-12 hash round-trip & warning-free dummy hash verification (PWD-14)
    hashed = get_password_hash("StrongPass!2026")
    assert hashed.startswith("$2b$12$")
    assert verify_password("StrongPass!2026", hashed) is True
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert verify_password("Test1234!", _DUMMY_BCRYPT_HASH) is False
    assert len(caught) == 0


@pytest.mark.asyncio
async def test_pwd01_composite_lockout_key_atomic_lua_and_fail_closed():
    db = AsyncMock()
    svc = AuthService(db)
    svc.user_repo = AsyncMock()
    svc.user_repo.get_by_email.return_value = None

    class _FakeLuaRedis:
        def __init__(self):
            self.eval_calls = []

        async def get(self, key):
            return None

        async def eval(self, script, numkeys, key, ttl):
            self.eval_calls.append((key, ttl))
            return 1

    fake_redis = _FakeLuaRedis()
    with patch("backend.services.auth.auth_service.get_redis_client", return_value=fake_redis), \
         patch("backend.services.auth.auth_service.verify_password", return_value=False):
        with pytest.raises(AuthenticationException, match="Invalid email or password"):
            await svc.login("Victim@Example.com", "WrongPass!", ip_address="203.0.113.5")

    assert fake_redis.eval_calls == [("auth:login_fail:victim@example.com:203.0.113.5", 900)]

    # Fail-closed (503) in non-testing mode when Redis is unavailable
    fake_settings = SimpleNamespace(app=SimpleNamespace(is_testing=False))
    with patch("backend.core.config.get_settings", return_value=fake_settings), \
         patch("backend.services.auth.auth_service.get_redis_client", side_effect=RuntimeError("redis down")):
        with pytest.raises(HTTPException) as exc_info:
            await svc.login("victim@example.com", "WrongPass!", ip_address="203.0.113.5")
        assert exc_info.value.status_code == 503


@pytest.mark.asyncio
async def test_pwd04_otp_email_failure_suppressed_without_500_oracle():
    db = AsyncMock()
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    svc = PasswordResetService(db)
    svc.user_repo = AsyncMock()
    svc.user_repo.get_by_email.return_value = SimpleNamespace(
        id=uuid.uuid4(),
        email="user@example.com",
        is_active=True,
        is_deleted=False,
        tenant_id=None,
    )
    svc._enforce_redis_cooldown_and_velocity = AsyncMock()

    mock_provider = AsyncMock()
    mock_provider.send_otp_email = AsyncMock(side_effect=RuntimeError("SMTP unreachable"))
    mock_provider.send_security_code_email = AsyncMock(side_effect=RuntimeError("SMTP unreachable"))

    with patch("backend.services.auth.password_reset_service.get_email_provider", return_value=mock_provider):
        await svc.request_recovery_code("user@example.com")
        svc.user_repo.get_by_id.return_value = svc.user_repo.get_by_email.return_value
        await svc.request_security_code(svc.user_repo.get_by_email.return_value.id)


@pytest.mark.asyncio
async def test_pwd05_06_path_a_for_update_and_workspace_preservation():
    db = AsyncMock()
    svc = PasswordResetService(db)
    ws_id = str(uuid.uuid4())
    user_id = uuid.uuid4()
    hashed = get_password_hash("OldPass!2026")
    user_obj = SimpleNamespace(
        id=user_id,
        email="multi@example.com",
        hashed_password=hashed,
        is_active=True,
        is_deleted=False,
        tenant_id=uuid.uuid4(),
        password_changed_at=None,
        password_reset_token_hash=None,
        password_reset_token_expires_at=None,
    )
    svc.user_repo = AsyncMock()
    svc.user_repo.get_by_id.return_value = user_obj

    with patch.object(svc, "_execute_password_reset", new=AsyncMock(return_value=("acc", "ref"))) as mock_exec:
        await svc.change_password(
            user_id=user_id,
            current_password="OldPass!2026",
            new_password="NewPass!2026",
            caller_family_id="fam-1",
            caller_context={"workspace_id": ws_id},
        )
        svc.user_repo.get_by_id.assert_awaited_once_with(user_id, for_update=True)
        assert mock_exec.call_args.kwargs["caller_context"]["workspace_id"] == ws_id


@pytest.mark.asyncio
async def test_pwd07_require_active_user_checks_password_changed_at_db_fallback():
    user_id = uuid.uuid4()
    changed_at = datetime.datetime(2026, 12, 16, 12, 0, 10, tzinfo=datetime.UTC)
    db_user = SimpleNamespace(id=user_id, is_active=True, is_deleted=False, password_changed_at=changed_at)

    res = MagicMock()
    res.scalar_one_or_none.return_value = db_user
    session = AsyncMock()
    session.execute.return_value = res

    stale_request = SimpleNamespace(
        state=SimpleNamespace(token_payload=SimpleNamespace(iat=int(changed_at.timestamp()) - 5))
    )
    guard = require_active_user()
    with pytest.raises(AuthenticationException, match="password change"):
        await guard(request=stale_request, user_context=SimpleNamespace(id=user_id), session=session)

    fresh_request = SimpleNamespace(
        state=SimpleNamespace(token_payload=SimpleNamespace(iat=int(changed_at.timestamp())))
    )
    returned = await guard(request=fresh_request, user_context=SimpleNamespace(id=user_id), session=session)
    assert returned is db_user


def test_pwd08_client_ip_prefers_trusted_proxy_state():
    req = SimpleNamespace(
        state=SimpleNamespace(client_ip="198.51.100.42"),
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert _get_client_ip(req) == "198.51.100.42"


@pytest.mark.asyncio
async def test_pwd12_active_otp_query_enforces_email_channel():
    db = AsyncMock()
    res = MagicMock()
    res.scalars.return_value.first.return_value = None
    db.execute.return_value = res

    svc = PasswordResetService(db)
    await svc._get_active_otp(uuid.uuid4())
    compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
    assert "password_recovery_otps.channel = 'EMAIL'" in compiled


def test_pwd16_recovery_schema_constraints():
    with pytest.raises(ValidationError):
        VerifyOTPRequest(email="user@example.com", otp="abcdef")
    with pytest.raises(ValidationError):
        ResetPasswordOTPRequest(email="user@example.com", otp="12345a", new_password="ValidPass!2026")
    with pytest.raises(ValidationError):
        ForgotPasswordRequest(email="a" * 321)
