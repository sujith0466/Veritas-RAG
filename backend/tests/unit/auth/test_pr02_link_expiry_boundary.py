"""Deterministic frozen-clock boundary tests for PR-02 10-minute password reset links."""

import datetime
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import backend.services.auth.password_reset_service as prs_module
from backend.core.exceptions import AuthenticationException
from backend.services.auth.password_reset_service import (
    TOKEN_PURPOSE_RESET_LINK,
    PasswordResetService,
    _hash_purpose_token,
)
from backend.services.email.provider import SMTPEmailProvider


class _FrozenDateTime(datetime.datetime):
    _frozen_now: datetime.datetime = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.UTC)

    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return cls._frozen_now.replace(tzinfo=None)
        return cls._frozen_now.astimezone(tz)


def _make_mock_service(mock_user):
    session = MagicMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    exec_result = MagicMock()
    exec_result.scalar_one_or_none.return_value = mock_user
    session.execute = AsyncMock(return_value=exec_result)
    session.flush = AsyncMock()

    with patch("backend.services.auth.password_reset_service.get_redis_client", return_value=None):
        service = PasswordResetService(session)

    service.user_repo = MagicMock()
    service.user_repo.get_by_email = AsyncMock(return_value=mock_user)
    service.user_repo.get_by_reset_token_hash = AsyncMock(return_value=mock_user)
    return service, session


def _make_user(email: str = "user@example.com"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        email=email,
        is_active=True,
        is_deleted=False,
        password_reset_token_hash=None,
        password_reset_token_expires_at=None,
        hashed_password="old-hash",
        password_changed_at=None,
    )


@pytest.mark.asyncio
async def test_generate_reset_token_sets_exact_10_minute_lifetime():
    created_at = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.UTC)
    _FrozenDateTime._frozen_now = created_at
    user = _make_user()
    service, session = _make_mock_service(user)

    with (
        patch.object(prs_module.datetime, "datetime", _FrozenDateTime),
        patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock),
        patch("backend.tasks.emails.send_email_task") as mock_task,
    ):
        mock_task.delay = MagicMock()
        await service.generate_and_send_reset_token(user.email)

    assert user.password_reset_token_hash is not None
    assert user.password_reset_token_expires_at == created_at + datetime.timedelta(minutes=10)
    session.commit.assert_awaited_once()
    mock_task.delay.assert_called_once()


@pytest.mark.asyncio
async def test_reset_link_accepted_1_second_before_expiry():
    created_at = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.UTC)
    expires_at = created_at + datetime.timedelta(minutes=10)
    raw_token = "valid-reset-token-123"

    user = _make_user()
    user.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_RESET_LINK, raw_token)
    user.password_reset_token_expires_at = expires_at

    service, _ = _make_mock_service(user)
    _FrozenDateTime._frozen_now = expires_at - datetime.timedelta(seconds=1)

    with (
        patch.object(prs_module.datetime, "datetime", _FrozenDateTime),
        patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock),
        patch.object(service, "_execute_password_reset", new_callable=AsyncMock) as mock_exec,
    ):
        await service.reset_password(raw_token, "StrongPass123!")

    mock_exec.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("delta_seconds", [0, 1])
async def test_reset_link_rejected_at_and_after_expiry_with_cleanup_and_audit(delta_seconds: int):
    created_at = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.UTC)
    expires_at = created_at + datetime.timedelta(minutes=10)
    raw_token = "expired-reset-token-456"

    user = _make_user()
    user.password_reset_token_hash = _hash_purpose_token(TOKEN_PURPOSE_RESET_LINK, raw_token)
    user.password_reset_token_expires_at = expires_at

    service, session = _make_mock_service(user)
    _FrozenDateTime._frozen_now = expires_at + datetime.timedelta(seconds=delta_seconds)

    with (
        patch.object(prs_module.datetime, "datetime", _FrozenDateTime),
        patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock),
        patch.object(service, "_execute_password_reset", new_callable=AsyncMock) as mock_exec,
    ):
        with pytest.raises(AuthenticationException, match="Invalid or expired reset token"):
            await service.reset_password(raw_token, "StrongPass123!")

    mock_exec.assert_not_awaited()
    assert user.password_reset_token_hash is None
    assert user.password_reset_token_expires_at is None
    session.commit.assert_awaited_once()

    audit_entries = [
        call.args[0]
        for call in session.add.call_args_list
        if isinstance(call.args[0], prs_module.AuditLog)
    ]
    assert len(audit_entries) == 1
    assert audit_entries[0].action == "password_reset.verification_failed"
    assert audit_entries[0].details == {"reason": "token_expired", "channel": "EMAIL_LINK"}
    assert audit_entries[0].status == "failure"


@pytest.mark.asyncio
async def test_reused_or_invalidated_reset_link_is_rejected():
    raw_token = "already-consumed-token"
    service, _ = _make_mock_service(None)

    with patch("backend.database.rls.apply_rls_context", new_callable=AsyncMock):
        with pytest.raises(AuthenticationException, match="Invalid or expired reset token"):
            await service.reset_password(raw_token, "StrongPass123!")


@pytest.mark.asyncio
async def test_reset_email_body_states_10_minutes_and_not_1_hour():
    provider = SMTPEmailProvider()
    provider.settings = MagicMock(is_configured=True)

    with (
        patch("backend.services.email.provider.get_settings") as mock_get_settings,
        patch.object(provider, "_send_email", new_callable=AsyncMock, return_value=True) as mock_send,
    ):
        mock_get_settings.return_value = MagicMock(frontend_url="https://app.veritas.local")
        await provider.send_password_reset_email("user@example.com", "tok-abc")

    _, _, text_body = mock_send.call_args.args
    html_body = mock_send.call_args.kwargs["html_body"]
    assert "10 minutes" in text_body
    assert "10 minutes" in html_body
    assert "1 hour" not in text_body
    assert "1 hour" not in html_body
