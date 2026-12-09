"""Wave 2 targeted tests for PR04-002..007."""

import os
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
import pytest
from starlette.requests import Request
from starlette.responses import Response

from backend.api.v1.routes.health import detailed_health
from backend.api.v1.routes.storage import get_file
from backend.core.config.app import AppSettings
from backend.core.config.security import SecuritySettings, get_default_cors
from backend.core.middleware.security_headers import SecurityHeadersMiddleware
from backend.core.permissions.rbac import Role
from backend.core.startup_validator import StartupValidator


def test_pr04_002_app_settings_normalizes_case_and_staging():
    s_staging = AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT="staging")
    assert s_staging.is_staging is True
    assert s_staging.is_production is False
    assert s_staging.is_production_like is True

    s_prod_mixed = AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT=" Production ")
    assert s_prod_mixed.is_production is True
    assert s_prod_mixed.is_production_like is True


def test_pr04_003_and_005_cors_defaults_and_startup_validator_fail_closed():
    with patch.dict(
        os.environ,
        {"APP_ENVIRONMENT": "production", "ENVIRONMENT": "production", "FRONTEND_URL": ""},
        clear=False,
    ):
        assert get_default_cors() == ""
        sec = SecuritySettings(CORS_ORIGINS="https://app.example.com/")
        assert sec.cors_origins == ["https://app.example.com"]
        assert sec.cors_allow_methods == ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
        assert "*" not in sec.cors_allow_headers

        with pytest.raises(ValueError, match="null"):
            SecuritySettings(CORS_ORIGINS="null")

    validator = StartupValidator()
    validator.settings = SimpleNamespace(
        app=AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT="staging"),
        security=SecuritySettings(CORS_ORIGINS="https://staging.example.com", ALLOWED_HOSTS=""),
    )
    with pytest.raises(ValueError, match="ALLOWED_HOSTS"):
        validator._validate_host_and_cors()

    validator.settings = SimpleNamespace(
        app=AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT="production"),
        security=SecuritySettings(CORS_ORIGINS="http://localhost:5173", ALLOWED_HOSTS="api.example.com"),
    )
    with pytest.raises(ValueError, match="CORS origin"):
        validator._validate_host_and_cors()


@pytest.mark.asyncio
async def test_pr04_004_detailed_health_requires_db_verified_platform_admin():
    req = Request({"type": "http", "method": "GET", "path": "/api/v1/health/detailed", "headers": []})
    user = SimpleNamespace(
        id=uuid.uuid4(),
        role=Role.PLATFORM_ADMIN.value,
        demo_simulated=True,
    )
    session = AsyncMock()
    with patch(
        "backend.core.dependencies.auth.verify_platform_admin_db",
        new_callable=AsyncMock,
        side_effect=HTTPException(status_code=403, detail="Platform admin denied"),
    ) as mock_verify:
        with pytest.raises(HTTPException) as exc:
            await detailed_health(req, _user=user, session=session)
    assert exc.value.status_code == 403
    mock_verify.assert_awaited_once_with(session, user)


@pytest.mark.asyncio
async def test_pr04_006_security_headers_corp_avatars_and_metrics_cache_control():
    async def ok_app(request):
        return Response("ok")

    mw = SecurityHeadersMiddleware(app=MagicMock(), is_production=True)

    r_avatar = Request({"type": "http", "method": "GET", "path": "/api/v1/storage/avatars/u1.png", "headers": []})
    resp_avatar = await mw.dispatch(r_avatar, ok_app)
    assert resp_avatar.headers["Cross-Origin-Resource-Policy"] == "cross-origin"
    assert "max-age=31536000" in resp_avatar.headers["Strict-Transport-Security"]

    r_metrics = Request({"type": "http", "method": "GET", "path": "/metrics", "headers": []})
    resp_metrics = await mw.dispatch(r_metrics, ok_app)
    assert "no-store" in resp_metrics.headers["Cache-Control"]
    assert resp_metrics.headers["Cross-Origin-Resource-Policy"] == "same-origin"


@pytest.mark.asyncio
async def test_pr04_007_avatars_bucket_rejects_non_image_extensions(tmp_path):
    secret_txt = tmp_path / "avatars" / "leak.txt"
    secret_txt.parent.mkdir(parents=True)
    secret_txt.write_text("secret")

    with patch("backend.api.v1.routes.storage.STORAGE_DIR", tmp_path):
        with pytest.raises(HTTPException) as exc:
            await get_file("avatars", "leak.txt", user=None, session=AsyncMock())
    assert exc.value.status_code == 403


def test_pr04_003_trusted_host_middleware_rejects_spoofed_host():
    from fastapi import FastAPI
    from fastapi.middleware.trustedhost import TrustedHostMiddleware
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["api.example.com"])

    @app.get("/ping")
    def ping():
        return {"ok": True}

    with TestClient(app) as client:
        ok_resp = client.get("/ping", headers={"Host": "api.example.com"})
        assert ok_resp.status_code == 200
        bad_resp = client.get("/ping", headers={"Host": "evil.attacker.com"})
        assert bad_resp.status_code == 400


def test_pr04_005_cors_preflight_explicit_methods_headers_and_null_origin():
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.testclient import TestClient

    sec = SecuritySettings(CORS_ORIGINS="https://app.example.com/")
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sec.cors_origins,
        allow_credentials=sec.cors_allow_credentials,
        allow_methods=sec.cors_allow_methods,
        allow_headers=sec.cors_allow_headers,
    )

    @app.get("/items")
    def items():
        return {"ok": True}

    with TestClient(app) as client:
        good_pre = client.options(
            "/items",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )
        assert good_pre.status_code == 200
        assert good_pre.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert good_pre.headers.get("access-control-allow-credentials") == "true"

        null_pre = client.options(
            "/items",
            headers={
                "Origin": "null",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in null_pre.headers

        bad_header_pre = client.options(
            "/items",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-Disallowed-Custom-Header",
            },
        )
        assert bad_header_pre.status_code == 400


def test_pr05_008_dead_rate_limit_per_minute_removed():
    sec = SecuritySettings(CORS_ORIGINS="https://app.example.com")
    assert not hasattr(sec, "rate_limit_per_minute")


@pytest.mark.asyncio
async def test_pr04_007_signed_avatar_url_access_expiry_tampering_and_owner_auth(tmp_path):
    import time
    from urllib.parse import parse_qs, urlparse
    from backend.api.v1.schemas.user import UserProfileData
    from backend.api.v1.schemas.users import UserResponse
    from backend.core.auth.avatar_urls import sign_avatar_url

    u1_dir = tmp_path / "avatars" / "user-1"
    u2_dir = tmp_path / "avatars" / "user-2"
    u1_dir.mkdir(parents=True)
    u2_dir.mkdir(parents=True)
    img1 = u1_dir / "photo.png"
    img2 = u2_dir / "other.png"
    img1.write_bytes(b"\x89PNG\r\n\x1a\n")
    img2.write_bytes(b"\x89PNG\r\n\x1a\n")

    docs_dir = tmp_path / "documents"
    docs_dir.mkdir(parents=True)
    (docs_dir / "secret.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    signed = sign_avatar_url("/api/v1/storage/avatars/user-1/photo.png", ttl_seconds=60)
    assert signed is not None and "?exp=" in signed and "&sig=" in signed
    qs = parse_qs(urlparse(signed).query)
    exp = int(qs["exp"][0])
    sig = qs["sig"][0]

    with patch("backend.api.v1.routes.storage.STORAGE_DIR", tmp_path):
        # 1. Valid signed URL works without user session
        resp = await get_file("avatars", "user-1/photo.png", user=None, session=AsyncMock(), exp=exp, sig=sig)
        assert resp.path == img1.resolve()

        # 2. Unauthenticated without signature -> 401
        with pytest.raises(HTTPException) as exc_unauth:
            await get_file("avatars", "user-1/photo.png", user=None, session=AsyncMock())
        assert exc_unauth.value.status_code == 401

        # 3. Expired signature -> 403
        expired_url = sign_avatar_url("/api/v1/storage/avatars/user-1/photo.png", ttl_seconds=-10)
        eqs = parse_qs(urlparse(expired_url).query)
        with pytest.raises(HTTPException) as exc_exp:
            await get_file(
                "avatars",
                "user-1/photo.png",
                user=None,
                session=AsyncMock(),
                exp=int(eqs["exp"][0]),
                sig=eqs["sig"][0],
            )
        assert exc_exp.value.status_code == 403

        # 4. Tampered signature or cross-user replay -> 403
        with pytest.raises(HTTPException) as exc_replay:
            await get_file("avatars", "user-2/other.png", user=None, session=AsyncMock(), exp=exp, sig=sig)
        assert exc_replay.value.status_code == 403

        # 5. Path traversal -> 403
        with pytest.raises(HTTPException) as exc_trav:
            await get_file("avatars", "../documents/secret.png", user=None, session=AsyncMock(), exp=exp, sig=sig)
        assert exc_trav.value.status_code == 403

        # 6. Authenticated owner allowed, cross-user & .. traversal without sig rejected -> 403
        owner_resp = await get_file(
            "avatars",
            "user-1/photo.png",
            user=SimpleNamespace(id="user-1", role="MEMBER"),
            session=AsyncMock(),
        )
        assert owner_resp.path == img1.resolve()
        with pytest.raises(HTTPException) as exc_cross:
            await get_file(
                "avatars",
                "user-2/other.png",
                user=SimpleNamespace(id="user-1", role="MEMBER"),
                session=AsyncMock(),
            )
        assert exc_cross.value.status_code == 403
        with pytest.raises(HTTPException) as exc_bypass:
            await get_file(
                "avatars",
                "user-1/../user-2/other.png",
                user=SimpleNamespace(id="user-1", role="MEMBER"),
                session=AsyncMock(),
            )
        assert exc_bypass.value.status_code == 403

    # 7. Schemas automatically sign internal avatar_url and preserve external URLs
    ur = UserResponse(
        id=uuid.uuid4(),
        email="a@example.com",
        username="a",
        avatar_url="/api/v1/storage/avatars/user-1/photo.png",
        role="MEMBER",
        is_active=True,
        profile_data={},
        preferences={},
        workspace_settings={},
    )
    assert ur.avatar_url and "sig=" in ur.avatar_url and "exp=" in ur.avatar_url

    up = UserProfileData(
        id="u1",
        email="a@example.com",
        avatar_url="https://cdn.example.com/ext.png",
        timezone="UTC",
        language="en-US",
        theme_preference="system",
        version=1,
    )
    assert up.avatar_url == "https://cdn.example.com/ext.png"


def test_reviewer_startup_validator_jwt_security_normalizes_whitespace_and_case():
    for env_val in ("production", "prod", "staging", " Production ", " STAGING ", " Prod "):
        validator = StartupValidator()
        validator.settings = SimpleNamespace(
            app=AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT=env_val),
            security=SecuritySettings(
                CORS_ORIGINS="https://app.example.com",
                ALLOWED_HOSTS="api.example.com",
                JWT_SIGNING_ALGORITHM="HS256",
                JWT_SECRET_KEY="",
            ),
        )
        with patch.dict(os.environ, {"JWT_SECRET_KEY": "", "APP_SECRET_KEY": ""}, clear=False):
            with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
                validator._validate_jwt_security()

    # Development remains allowed without production JWT length enforcement
    dev_validator = StartupValidator()
    dev_validator.settings = SimpleNamespace(
        app=AppSettings(APP_SECRET_KEY="x" * 32, ENVIRONMENT=" development "),
        security=SecuritySettings(
            CORS_ORIGINS="http://localhost:5173",
            ALLOWED_HOSTS="",
            JWT_SIGNING_ALGORITHM="HS256",
            JWT_SECRET_KEY="short",
        ),
    )
    dev_validator._validate_jwt_security()
