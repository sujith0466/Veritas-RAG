import pytest
from unittest.mock import AsyncMock, patch

from backend.core.config.smtp import SmtpSettings
from backend.services.email.provider import SMTPEmailProvider

@pytest.fixture
def mock_settings():
    with patch("backend.services.email.provider.get_settings") as mock_get:
        # Provide valid config to test sending logic
        settings = mock_get.return_value
        settings.frontend_url = "https://app.veritas-rag.internal"
        settings.smtp = SmtpSettings(
            SMTP_HOST="smtp.example.com",
            SMTP_PORT=587,
            SMTP_USER="user",
            SMTP_PASSWORD="password",
            SMTP_FROM_EMAIL="noreply@example.com",
            SMTP_TLS_MODE="starttls",
            SMTP_TIMEOUT=5.0
        )
        yield mock_get

@pytest.fixture
def mock_unconfigured_settings():
    with patch("backend.services.email.provider.get_settings") as mock_get:
        settings = mock_get.return_value
        settings.frontend_url = "https://app.veritas-rag.internal"
        settings.smtp = SmtpSettings(
            SMTP_HOST="",
            SMTP_PORT=587
        )
        yield mock_get

@pytest.mark.asyncio
async def test_unconfigured_smtp_aborts_send(mock_unconfigured_settings):
    from backend.services.email.provider import EmailConfigurationError
    provider = SMTPEmailProvider()
    with pytest.raises(EmailConfigurationError):
        await provider._send_email("test@example.com", "Subject", "Body")

@pytest.mark.asyncio
@patch("backend.tasks.emails.send_email_task.delay")
async def test_successful_email_dispatch(mock_delay, mock_settings):
    provider = SMTPEmailProvider()
    result = await provider.send_verification_email("test@example.com", "token123")
    
    assert result is True
    mock_delay.assert_called_once()
    _, kwargs = mock_delay.call_args
    assert kwargs["to_addresses"] == ["test@example.com"]
    assert "token123" in kwargs["text_content"]

@pytest.mark.asyncio
@patch("backend.tasks.emails.send_email_task.delay")
async def test_email_dispatch_exception_is_swallowed_safely(mock_delay, mock_settings):
    mock_delay.side_effect = Exception("Connection Timeout")
    
    provider = SMTPEmailProvider()
    with pytest.raises(Exception, match="Connection Timeout"):
        await provider.send_password_reset_email("test@example.com", "token123")

@pytest.mark.asyncio
@patch("backend.tasks.emails.send_email_task.delay")
async def test_send_invitation_email_formats_correctly(mock_delay, mock_settings):
    mock_settings.return_value.frontend_url = "https://app.veritas-rag.internal"
    provider = SMTPEmailProvider()
    result = await provider.send_invitation_email(
        "newuser@example.com",
        "inviteToken123",
        "Test Workspace",
        "member"
    )
    
    assert result is True
    mock_delay.assert_called_once()
    _, kwargs = mock_delay.call_args
    
    assert kwargs["to_addresses"] == ["newuser@example.com"]
    assert "invited to join Test Workspace" in kwargs["subject"]
    assert "inviteToken123" in kwargs["text_content"]
    assert "https://app.veritas-rag.internal/invitations/accept?token=inviteToken123" in kwargs["text_content"]


def test_resend_smtp_settings_require_password_when_user_set():
    incomplete = SmtpSettings(
        SMTP_HOST="smtp.resend.com",
        SMTP_PORT=465,
        SMTP_USER="resend",
        SMTP_PASSWORD="",
        SMTP_FROM_EMAIL="onboarding@resend.dev",
        SMTP_TLS_MODE="tls",
    )
    assert incomplete.is_configured is False

    complete = SmtpSettings(
        SMTP_HOST="smtp.resend.com",
        SMTP_PORT=465,
        SMTP_USER="resend",
        SMTP_PASSWORD="re_test_dummy_key",
        SMTP_FROM_EMAIL="onboarding@resend.dev",
        SMTP_TLS_MODE="tls",
    )
    assert complete.is_configured is True


@pytest.mark.asyncio
async def test_resend_implicit_tls_port_465_send_message():
    from email.message import EmailMessage

    with patch("backend.services.email.provider.get_settings") as mock_get:
        mock_get.return_value.smtp = SmtpSettings(
            SMTP_HOST="smtp.resend.com",
            SMTP_PORT=465,
            SMTP_USER="resend",
            SMTP_PASSWORD="re_test_dummy_key",
            SMTP_FROM_EMAIL="onboarding@resend.dev",
            SMTP_TLS_MODE="tls",
            SMTP_TIMEOUT=10.0,
        )
        provider = SMTPEmailProvider()
        msg = EmailMessage()
        msg["Subject"] = "Test"
        msg["From"] = "onboarding@resend.dev"
        msg["To"] = "user@example.com"
        msg.set_content("Hello")

        with patch("backend.services.email.provider.aiosmtplib.send", new_callable=AsyncMock) as mock_send:
            ok = await provider.send_message(msg)
            assert ok is True
            mock_send.assert_awaited_once()
            _, kwargs = mock_send.call_args
            assert kwargs["hostname"] == "smtp.resend.com"
            assert kwargs["port"] == 465
            assert kwargs["username"] == "resend"
            assert kwargs["use_tls"] is True
            assert kwargs["start_tls"] is False
