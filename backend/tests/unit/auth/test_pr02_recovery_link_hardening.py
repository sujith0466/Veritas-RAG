"""Regression & integration tests for PR-02: recovery links, purpose separation, anti-enumeration, and lifecycle."""

import asyncio
import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from backend.cache.client import get_redis_client
from backend.core.exceptions.auth import AuthenticationException
from backend.core.security.password import verify_password
from backend.database.rls import apply_rls_context
from backend.database.session import get_session_factory
from backend.models.entities.audit_log import AuditLog
from backend.models.entities.user import User
from backend.models.entities.user_session import UserSession
from backend.services.auth.password_reset_service import (
    PasswordResetService,
    TOKEN_PURPOSE_AUTH_CHANGE,
    TOKEN_PURPOSE_OTP_RESET,
    TOKEN_PURPOSE_RESET_LINK,
    _hash_purpose_token,
)
from backend.services.email.provider import (
    ConsoleEmailProvider,
    EmailConfigurationError,
    MockEmailProvider,
    SMTPEmailProvider,
    get_email_provider,
)
from backend.tests.unit.auth.test_password_reset_service import (
    cleanup_test_user,
    create_test_user_fixture,
)


@pytest.mark.asyncio
async def test_smtp_provider_builds_validated_recovery_link_and_fails_closed():
    provider = SMTPEmailProvider()
    provider.settings = MagicMock(is_configured=True)

    with patch("backend.services.email.provider.get_settings") as mock_get_settings:
        mock_get_settings.return_value = MagicMock(frontend_url="https://app.veritas.local/")
        with patch.object(provider, "_send_email", new_callable=AsyncMock, return_value=True) as mock_send:
            await provider.send_password_reset_email("user@example.com", "raw-tok+123")
            _, subject, text_body = mock_send.call_args.args
            html_body = mock_send.call_args.kwargs["html_body"]
            assert "Reset" in subject
            assert "https://app.veritas.local/auth/reset-password?token=raw-tok%2B123" in text_body
            assert "10 minutes" in text_body
            assert "https://app.veritas.local/auth/reset-password?token=raw-tok%2B123" in html_body
            assert "10 minutes" in html_body

        mock_get_settings.return_value = MagicMock(frontend_url="ftp://invalid.local")
        with pytest.raises(EmailConfigurationError):
            await provider.send_password_reset_email("user@example.com", "raw-tok")


def test_get_email_provider_restricts_mock_provider_to_testing():
    with patch("backend.services.email.provider.get_settings") as mock_get_settings:
        mock_get_settings.return_value = MagicMock(
            app=MagicMock(environment="development", is_testing=False),
            smtp=MagicMock(is_configured=False),
        )
        assert isinstance(get_email_provider(), ConsoleEmailProvider)

        mock_get_settings.return_value = MagicMock(
            app=MagicMock(environment="testing", is_testing=True),
            smtp=MagicMock(is_configured=False),
        )
        assert isinstance(get_email_provider(), MockEmailProvider)


@pytest.mark.asyncio
async def test_link_recovery_e2e_lifecycle_and_single_use_and_jwt_revocation():
    user = await create_test_user_fixture()
    session_factory = get_session_factory()
    redis = await get_redis_client()
    captured_token = None

    try:
        async with session_factory() as session:
            await apply_rls_context(session, bypass=True)
            # Add active UserSession to verify revocation on reset
            active_sess = UserSession(
                user_id=user["id"],
                family_id=str(uuid.uuid4()),
                refresh_token_hash="hash-" + uuid.uuid4().hex,
                expires_at=datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=7),
                is_revoked=False,
            )
            session.add(active_sess)
            await session.commit()
            active_sess_id = active_sess.id

            service = PasswordResetService(session)
            mock_provider = AsyncMock()

            async def _capture_email(to_email: str, raw_token: str) -> bool:
                nonlocal captured_token
                captured_token = raw_token
                return True

            mock_provider.send_password_reset_email.side_effect = _capture_email

            with patch("backend.services.auth.password_reset_service.get_email_provider", return_value=mock_provider):
                await service.generate_and_send_reset_token(user["email"])

            assert captured_token is not None

            # Cross-flow negative check: link token must NOT work on OTP or auth-change endpoints
            with pytest.raises(AuthenticationException):
                await service.complete_password_reset(user["email"], captured_token, "CrossFlowFail123!")
            with pytest.raises(AuthenticationException):
                await service.complete_password_change(user["id"], captured_token, "CrossFlowFail123!")

            # Complete link reset
            new_pw = "RecoveredLinkPass123!"
            await service.reset_password(captured_token, new_pw, caller_context={"ip_address": "127.0.0.1"})

            # Single-use reuse must fail
            with pytest.raises(AuthenticationException):
                await service.reset_password(captured_token, "AnotherPass123!")

            # Verify password updated, token cleared, session revoked, AuditLogs recorded, Redis invalid_before set
            await apply_rls_context(session, bypass=True)
            u = (await session.execute(select(User).where(User.id == user["id"]))).scalar_one()
            assert verify_password(new_pw, u.hashed_password)
            assert u.password_reset_token_hash is None
            assert u.password_reset_token_expires_at is None

            sess = (await session.execute(select(UserSession).where(UserSession.id == active_sess_id))).scalar_one()
            assert sess.is_revoked is True

            audits = (
                await session.execute(select(AuditLog).where(AuditLog.user_id == user["id"]))
            ).scalars().all()
            actions = {a.action for a in audits}
            assert "password_reset.requested" in actions
            assert "password_reset.completed" in actions

            if redis:
                assert await redis.get(f"auth:user:{user['id']}:invalid_before") is not None
    finally:
        await cleanup_test_user(user["id"], user["workspace_id"])


@pytest.mark.asyncio
async def test_forgot_password_suppresses_email_error_and_enforces_per_email_cooldown():
    user = await create_test_user_fixture()
    session_factory = get_session_factory()
    try:
        async with session_factory() as session:
            service = PasswordResetService(session)
            failing_provider = AsyncMock()
            failing_provider.send_password_reset_email.side_effect = EmailConfigurationError("SMTP missing")

            with patch("backend.services.auth.password_reset_service.get_email_provider", return_value=failing_provider):
                # Must NOT raise EmailConfigurationError (prevents HTTP 500 enumeration oracle)
                await service.generate_and_send_reset_token(user["email"])

                # Second immediate call hits per-email cooldown (429)
                with pytest.raises(HTTPException) as exc_429:
                    await service.generate_and_send_reset_token(user["email"])
                assert exc_429.value.status_code == 429

            # Unknown email also gets generic success then 429 cooldown
            unknown_email = f"unknown_{uuid.uuid4().hex[:8]}@example.com"
            await service.generate_and_send_reset_token(unknown_email)
            with pytest.raises(HTTPException) as exc_unknown_429:
                await service.generate_and_send_reset_token(unknown_email)
            assert exc_unknown_429.value.status_code == 429
    finally:
        await cleanup_test_user(user["id"], user["workspace_id"])


@pytest.mark.asyncio
async def test_expired_link_token_rejected_cleared_and_audited():
    user = await create_test_user_fixture()
    session_factory = get_session_factory()
    try:
        async with session_factory() as session:
            await apply_rls_context(session, bypass=True)
            raw_token = "expired-link-token-" + uuid.uuid4().hex
            u = (await session.execute(select(User).where(User.id == user["id"]))).scalar_one()
            u.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_RESET_LINK, raw_token)
            u.password_reset_token_expires_at = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=5)
            await session.commit()

            service = PasswordResetService(session)
            with pytest.raises(AuthenticationException):
                await service.reset_password(raw_token, "ValidPassword123!")

            await apply_rls_context(session, bypass=True)
            u_after = (await session.execute(select(User).where(User.id == user["id"]))).scalar_one()
            assert u_after.password_reset_token_hash is None
            assert u_after.password_reset_token_expires_at is None

            audit = (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.user_id == user["id"],
                        AuditLog.action == "password_reset.verification_failed",
                    )
                )
            ).scalars().first()
            assert audit is not None
    finally:
        await cleanup_test_user(user["id"], user["workspace_id"])


@pytest.mark.asyncio
async def test_concurrent_reset_password_single_use_race():
    user = await create_test_user_fixture()
    session_factory = get_session_factory()
    raw_token = "concurrent-link-token-" + uuid.uuid4().hex
    try:
        async with session_factory() as setup_sess:
            await apply_rls_context(setup_sess, bypass=True)
            u = (await setup_sess.execute(select(User).where(User.id == user["id"]))).scalar_one()
            u.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_RESET_LINK, raw_token)
            u.password_reset_token_expires_at = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=30)
            await setup_sess.commit()

        async def _attempt(pw: str):
            async with session_factory() as s:
                svc = PasswordResetService(s)
                await svc.reset_password(raw_token, pw)

        results = await asyncio.gather(
            _attempt("ConcurrentPass1!"),
            _attempt("ConcurrentPass2!"),
            return_exceptions=True,
        )
        successes = [r for r in results if r is None]
        failures = [r for r in results if isinstance(r, AuthenticationException)]
        assert len(successes) == 1
        assert len(failures) == 1
    finally:
        await cleanup_test_user(user["id"], user["workspace_id"])


@pytest.mark.asyncio
async def test_cross_flow_token_isolation_all_combinations():
    user = await create_test_user_fixture()
    session_factory = get_session_factory()
    try:
        async with session_factory() as session:
            await apply_rls_context(session, bypass=True)
            raw = "shared-secret-token-" + uuid.uuid4().hex
            u = (await session.execute(select(User).where(User.id == user["id"]))).scalar_one()
            u.password_reset_token_expires_at = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=15)
            service = PasswordResetService(session)

            # OTP token rejected by link & auth-change
            u.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_OTP_RESET, raw)
            await session.commit()
            with pytest.raises(AuthenticationException):
                await service.reset_password(raw, "TestPass123!")
            with pytest.raises(AuthenticationException):
                await service.complete_password_change(user["id"], raw, "TestPass123!")

            # Auth-change token rejected by link & OTP
            await apply_rls_context(session, bypass=True)
            u.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_AUTH_CHANGE, raw)
            await session.commit()
            with pytest.raises(AuthenticationException):
                await service.reset_password(raw, "TestPass123!")
            with pytest.raises(AuthenticationException):
                await service.complete_password_reset(user["email"], raw, "TestPass123!")
    finally:
        await cleanup_test_user(user["id"], user["workspace_id"])
