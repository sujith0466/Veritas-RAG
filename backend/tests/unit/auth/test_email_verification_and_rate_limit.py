"""Deterministic mocked unit & route tests covering G12 (email verification) and G16 (rate limiting)."""

import datetime
import hashlib
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from backend.database.rls import apply_rls_context

from backend.core.exceptions.auth import AuthenticationException
from backend.database.engine import get_session_factory
from backend.main import create_app
from backend.models.entities.user import User
from backend.services.auth.email_verification_service import EmailVerificationService


def _make_unverified_user(email: str) -> User:
    return User(
        id=uuid.uuid4(),
        email=email,
        display_name="Verify Test",
        hashed_password="hash",
        is_active=True,
        is_verified=False,
        is_deleted=False,
        role="member",
        tenant_id=str(uuid.uuid4()),
    )


@pytest.mark.asyncio
async def test_email_verification_token_lifecycle_expiry_and_replay():
    """G12 unit coverage: hashed storage, expiry rejection, verification, and replay prevention."""
    email = f"g12_unit_{uuid.uuid4().hex[:8]}@example.com"
    user = _make_unverified_user(email)

    mock_session = AsyncMock()
    service = EmailVerificationService(mock_session)
    service.user_repo = MagicMock()
    service.user_repo.get_by_email = AsyncMock(return_value=user)

    with patch("backend.services.auth.email_verification_service.apply_rls_context", new_callable=AsyncMock):
        raw_token = await service.generate_and_store_token(email)
        assert raw_token
        expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert user.verification_token_hash == expected_hash
        assert user.verification_token_hash != raw_token
        assert user.verification_token_expires_at is not None

        # Wrong token fails closed
        with pytest.raises(AuthenticationException, match="Invalid verification token"):
            await service.verify_token(email, "wrong-token")

        # Expired token fails closed
        orig_exp = user.verification_token_expires_at
        user.verification_token_expires_at = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=1)
        with pytest.raises(AuthenticationException, match="expired"):
            await service.verify_token(email, raw_token)
        user.verification_token_expires_at = orig_exp

        # Valid token succeeds and clears stored hash
        assert await service.verify_token(email, raw_token) is True
        assert user.is_verified is True
        assert user.verification_token_hash is None
        assert user.verification_token_expires_at is None

        # Replay fails closed
        with pytest.raises(AuthenticationException, match="already verified"):
            await service.verify_token(email, raw_token)


@pytest.mark.asyncio
async def test_register_rate_limit_enforces_429_and_verify_endpoint_with_mocked_smtp():
    """G16 + G12 route coverage using isolated test DB and mocked email delivery."""
    app = create_app()
    mock_provider = AsyncMock()
    mock_provider.send_verification_email = AsyncMock(return_value=True)

    with patch("backend.services.auth.registration_service.get_email_provider", return_value=mock_provider):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first_email = f"g12_route_{uuid.uuid4().hex[:8]}@example.com"
            statuses = []
            for idx in range(12):
                email = first_email if idx == 0 else f"rl_{idx}_{uuid.uuid4().hex[:6]}@example.com"
                resp = await client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": email,
                        "password": "Password123!",
                        "full_name": "Rate Limit User",
                        "workspace_name": f"RL Org {idx}",
                    },
                )
                statuses.append(resp.status_code)

            assert statuses[:10] == [201] * 10
            assert 429 in statuses[10:], f"Expected HTTP 429 after 10 registrations, got {statuses}"

            # Also verify /api/v1/auth/verify lifecycle for first registered user
            session_factory = get_session_factory()
            async with session_factory() as session:
                await apply_rls_context(session, bypass=True)
                token = await EmailVerificationService(session).generate_and_store_token(first_email)
                assert token

            v_res = await client.get(f"/api/v1/auth/verify?email={first_email}&token={token}")
            assert v_res.status_code == 200

            async with session_factory() as session:
                await apply_rls_context(session, bypass=True)
                db_user = (await session.execute(select(User).where(User.email == first_email))).scalar_one()
                assert db_user.is_verified is True
