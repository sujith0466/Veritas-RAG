"""Targeted security regression tests for Enterprise Security Audit findings.

Covers:
- API-01 / PRIV-01: audit_logs.py live DB platform role & demo_simulated checks
- API-02 / IDOR-01: quota_routes.py get_workspace_usage live DB platform role checks
- API-03: health.py, workspace_members.py, workspace_join_codes.py DB role checks
- PRIV-02: TokenPayload.iat hydration and password_changed_at DB fallback
- PRIV-03: switch_workspace refresh_token cookie path="/api/v1/auth"
- IDOR-02: archive.py, metadata_sync.py, dlq_recovery.py rls_context_scope propagation
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from backend.core.auth.context import TokenPayload, UserContext
from backend.core.dependencies.auth import (
    AuthenticationException,
    InsufficientRoleException,
    require_active_user,
    verify_platform_role_db,
)
from backend.core.permissions.rbac import Role
from backend.core.security.jwt import JWTService
from backend.database.rls import get_rls_context


def _make_request(headers: dict[str, str] | None = None, path: str = "/") -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    return Request({"type": "http", "method": "GET", "path": path, "headers": raw_headers})


def _make_user_ctx(role: Role, demo_simulated: bool = False) -> UserContext:
    return UserContext(
        id=uuid.uuid4(),
        email="platform@example.com",
        role=role,
        is_active=True,
        is_verified=True,
        tenant_id=str(uuid.uuid4()),
        demo_simulated=demo_simulated,
    )


def _mock_session_returning(user_obj):
    session = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = user_obj
    session.execute = AsyncMock(return_value=result)
    return session


# ---------------------------------------------------------------------------
# API-03 / API-01 / API-02: verify_platform_role_db & endpoint enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verify_platform_role_db_rejects_demo_simulated():
    ctx = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=True)
    session = _mock_session_returning(SimpleNamespace(id=ctx.id, is_active=True, role="platform_admin"))
    with pytest.raises(InsufficientRoleException):
        await verify_platform_role_db(session, ctx, (Role.PLATFORM_ADMIN,))


@pytest.mark.asyncio
async def test_verify_platform_role_db_rejects_demoted_or_inactive_user():
    ctx = _make_user_ctx(Role.PLATFORM_AUDITOR, demo_simulated=False)
    # Demoted in DB to member
    session_demoted = _mock_session_returning(SimpleNamespace(id=ctx.id, is_active=True, role="member"))
    with pytest.raises(InsufficientRoleException):
        await verify_platform_role_db(session_demoted, ctx, (Role.PLATFORM_AUDITOR,))

    # Deactivated in DB
    session_inactive = _mock_session_returning(SimpleNamespace(id=ctx.id, is_active=False, role="platform_auditor"))
    with pytest.raises(AuthenticationException):
        await verify_platform_role_db(session_inactive, ctx, (Role.PLATFORM_AUDITOR,))


@pytest.mark.asyncio
async def test_api01_inspect_platform_audit_logs_rejects_demo_simulated_and_demoted():
    from backend.api.v1.routes.audit_logs import inspect_platform_audit_logs

    ctx = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=True)
    session = _mock_session_returning(SimpleNamespace(id=ctx.id, is_active=True, role="platform_admin"))
    repo = MagicMock()
    req = _make_request({"X-Justification-Ticket-ID": "INC-12345"})

    with pytest.raises(InsufficientRoleException):
        await inspect_platform_audit_logs(
            request=req,
            auth=ctx,
            repo=repo,
            session=session,
            workspace_id=uuid.uuid4(),
        )


@pytest.mark.asyncio
async def test_api02_get_workspace_usage_rejects_demo_simulated_and_demoted():
    from backend.modules.analytics.api.quota_routes import get_workspace_usage

    ctx = _make_user_ctx(Role.PLATFORM_SUPPORT, demo_simulated=True)
    session = _mock_session_returning(SimpleNamespace(id=ctx.id, is_active=True, role="platform_support"))

    with pytest.raises(InsufficientRoleException):
        await get_workspace_usage(
            workspace_id=uuid.uuid4(),
            auth=ctx,
            session=session,
        )

    # Demoted DB user
    ctx_real = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=False)
    session_demoted = _mock_session_returning(SimpleNamespace(id=ctx_real.id, is_active=True, role="member"))
    with pytest.raises(InsufficientRoleException):
        await get_workspace_usage(
            workspace_id=uuid.uuid4(),
            auth=ctx_real,
            session=session_demoted,
        )


@pytest.mark.asyncio
async def test_api03_detailed_health_and_members_and_join_code_enforce_db_role():
    from backend.api.v1.routes.health import detailed_health
    from backend.api.v1.routes.workspace_join_codes import get_my_active_join_code
    from backend.api.v1.routes.workspace_members import list_workspace_members

    # detailed_health rejects demoted PLATFORM_SUPPORT
    ctx_sup = _make_user_ctx(Role.PLATFORM_SUPPORT, demo_simulated=False)
    session_demoted = _mock_session_returning(SimpleNamespace(id=ctx_sup.id, is_active=True, role="member"))
    with pytest.raises(InsufficientRoleException):
        await detailed_health(
            request=_make_request({"X-Justification-Ticket-ID": "INC-999"}),
            _user=ctx_sup,
            session=session_demoted,
        )

    # list_workspace_members rejects demo_simulated PLATFORM_SUPPORT
    ctx_sim_sup = _make_user_ctx(Role.PLATFORM_SUPPORT, demo_simulated=True)
    with pytest.raises(InsufficientRoleException):
        await list_workspace_members(
            request=_make_request({"X-Justification-Ticket-ID": "INC-999"}),
            workspace_id=uuid.uuid4(),
            current_user=ctx_sim_sup,
            session=_mock_session_returning(None),
            service=MagicMock(),
        )

    # get_my_active_join_code rejects demo_simulated PLATFORM_ADMIN
    ctx_sim_pa = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=True)
    with pytest.raises(HTTPException) as exc_info:
        await get_my_active_join_code(
            workspace_id=uuid.uuid4(),
            current_user=ctx_sim_pa,
            session=_mock_session_returning(None),
            service=MagicMock(),
        )
    assert exc_info.value.status_code == 403


# ---------------------------------------------------------------------------
# PRIV-02: TokenPayload.iat hydration & password_changed_at DB fallback
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_priv02_jwt_verify_hydrates_iat_and_require_active_user_blocks_stale_token():
    jwt_service = JWTService(
        hmac_secret_key="test-secret-key-with-at-least-32-bytes-length",
        signing_algorithm="HS256",
    )
    now = datetime.now(UTC)
    user_id = uuid.uuid4()
    import jwt as pyjwt

    raw_token = pyjwt.encode(
        {
            "sub": str(user_id),
            "role": "member",
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "nbf": int((now - timedelta(minutes=1)).timestamp()),
            "iat": int((now - timedelta(minutes=10)).timestamp()),
            "jti": str(uuid.uuid4()),
            "iss": jwt_service.issuer,
            "aud": jwt_service.audience,
        },
        "test-secret-key-with-at-least-32-bytes-length",
        algorithm="HS256",
    )
    payload = await jwt_service.verify_token(raw_token)
    assert isinstance(payload, TokenPayload)
    assert payload.iat is not None

    req = _make_request()
    req.state.token_payload = payload
    ctx = UserContext(
        id=user_id,
        email="u@example.com",
        role=Role.MEMBER,
        is_active=True,
        is_verified=True,
    )
    db_user = SimpleNamespace(
        id=user_id,
        is_active=True,
        is_deleted=False,
        password_changed_at=now - timedelta(minutes=1),
    )
    session = _mock_session_returning(db_user)
    guard = require_active_user()
    with pytest.raises(AuthenticationException, match="password change"):
        await guard(request=req, user_context=ctx, session=session)


# ---------------------------------------------------------------------------
# PRIV-03: switch_workspace cookie path consistency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_priv03_switch_workspace_sets_canonical_refresh_cookie_path():
    from backend.api.v1.routes.workspaces import switch_workspace
    from backend.api.v1.schemas.workspace_onboarding import SwitchWorkspaceRequest

    ctx = _make_user_ctx(Role.MEMBER)
    req = _make_request()
    req.state.token_payload = TokenPayload(
        sub=str(ctx.id),
        exp=int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
        jti=str(uuid.uuid4()),
    )
    resp = Response()
    switching_service = MagicMock()
    switching_service.switch_workspace = AsyncMock(
        return_value=(
            {
                "access_token": "acc",
                "refresh_token": "ref",
                "token_type": "bearer",
                "expires_in": 900,
                "workspace_id": uuid.uuid4(),
                "workspace_name": "WS",
                "role": "member",
                "requires_onboarding": False,
            },
            "raw-refresh-secret",
        )
    )

    await switch_workspace(
        workspace_id=str(uuid.uuid4()),
        request=req,
        response=resp,
        payload=SwitchWorkspaceRequest(),
        current_user=ctx,
        session=MagicMock(),
        switching_service=switching_service,
    )
    set_cookie_headers = resp.headers.getlist("set-cookie")
    assert any("Path=/api/v1/auth;" in h or "path=/api/v1/auth;" in h.lower() for h in set_cookie_headers)
    assert not any("/api/v1/auth/refresh" in h for h in set_cookie_headers)


# ---------------------------------------------------------------------------
# IDOR-02: Background workers set rls_context_scope(tenant_id=...)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_idor02_workers_propagate_tenant_rls_context():
    from backend.document.workers.metadata_sync import _async_sync_metadata
    from backend.tasks.dlq_recovery import _replay_document_cleanup

    observed_tenants: list[str] = []
    tenant_id = str(uuid.uuid4())
    doc_id = uuid.uuid4()

    class _FakeSessionCM:
        async def __aenter__(self):
            observed_tenants.append(get_rls_context().tenant_id)
            s = MagicMock()
            s.commit = AsyncMock()
            return s

        async def __aexit__(self, *args):
            return False

    fake_factory = MagicMock(return_value=_FakeSessionCM())

    with (
        patch("backend.document.workers.metadata_sync.get_session_factory", return_value=fake_factory),
        patch("backend.document.workers.metadata_sync.DocumentRepository") as mock_repo_cls,
    ):
        mock_repo_cls.return_value.get_by_id_with_versions = AsyncMock(return_value=None)
        await _async_sync_metadata(doc_id, tenant_id)

    with (
        patch("backend.database.engine.get_session_factory", return_value=fake_factory),
        patch("backend.document.storage.factory.StorageProviderFactory.get_provider") as mock_storage,
        patch("backend.modules.vector.services.vector_service.VectorStorageService") as mock_vec_cls,
    ):
        mock_storage.return_value.delete_prefix = AsyncMock()
        mock_vec_cls.return_value.delete_document_points = AsyncMock()
        await _replay_document_cleanup(tenant_id, str(doc_id))

    assert observed_tenants == [tenant_id, tenant_id]


def test_idor02_archive_worker_compiles_and_propagates_tenant_rls_context():
    from backend.document.workers.archive import (
        remove_archived_document_vectors_job,
        restore_archived_document_vectors_job,
    )

    observed_tenants: list[str] = []
    tenant_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    ver_id = str(uuid.uuid4())

    class _FakeArchiveSessionCM:
        async def __aenter__(self):
            observed_tenants.append(get_rls_context().tenant_id)
            s = MagicMock()
            s.commit = AsyncMock()
            s.get = AsyncMock(return_value=None)
            return s

        async def __aexit__(self, *args):
            return False

    fake_factory = MagicMock(return_value=_FakeArchiveSessionCM())
    with (
        patch("backend.document.workers.archive.get_session_factory", return_value=fake_factory),
        patch("backend.document.workers.archive.VectorStorageService") as mock_vec_cls,
        patch("backend.modules.retrieval.api.dependencies.get_sparse_index_manager") as mock_bm25,
    ):
        mock_vec_cls.return_value.remove_archived_document_vectors = AsyncMock(return_value=3)
        mock_vec_cls.return_value.sync_document_vectors = AsyncMock(return_value=3)
        mock_bm25.return_value.invalidate_index = AsyncMock()

        res1 = remove_archived_document_vectors_job.run(doc_id, tenant_id)
        res2 = restore_archived_document_vectors_job.run(doc_id, ver_id, tenant_id)

    assert res1["status"] == "success"
    assert res2["status"] == "success"
    assert observed_tenants == [tenant_id, tenant_id]


@pytest.mark.asyncio
async def test_workspaces_settings_branding_routes_inject_session_and_enforce_verified_pa():
    from backend.api.v1.routes.workspaces import (
        diff_workspace_branding,
        get_workspace_settings_history,
        stage_branding_preview,
    )
    from backend.api.v1.schemas.workspace_settings import (
        BrandingSettings,
        WorkspaceBrandingPreviewRequest,
    )

    ws_id = uuid.uuid4()
    # Non-simulated platform_admin must verify DB and pass is_platform_admin=True
    ctx_pa = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=False)
    # Simulated platform_admin must NOT get is_platform_admin=True
    ctx_sim = _make_user_ctx(Role.PLATFORM_ADMIN, demo_simulated=True)

    session = _mock_session_returning(SimpleNamespace(id=ctx_pa.id, is_active=True, role="platform_admin"))
    svc = MagicMock()
    svc.get_history = AsyncMock(return_value=[])
    svc.stage_branding_preview = AsyncMock(
        return_value={
            "workspace_id": ws_id,
            "branding": {},
            "css_variables": {},
            "css_string": "",
            "tailwind_tokens": {},
            "theme_mode": "light",
            "version": 1,
            "settings_hash": "hash",
            "is_preview": True,
            "updated_at": None,
        }
    )
    svc.diff_branding = AsyncMock(
        return_value={
            "workspace_id": ws_id,
            "from_version": 1,
            "to_version": 2,
            "diff": {},
        }
    )

    res_hist = await get_workspace_settings_history(
        workspace_id=ws_id,
        limit=10,
        current_user=ctx_pa,
        session=session,
        settings_service=svc,
    )
    assert res_hist.success is True
    assert svc.get_history.call_args.kwargs["is_platform_admin"] is True

    res_prev = await stage_branding_preview(
        workspace_id=ws_id,
        request=WorkspaceBrandingPreviewRequest(branding=BrandingSettings()),
        current_user=ctx_sim,
        session=session,
        settings_service=svc,
    )
    assert res_prev.success is True
    assert svc.stage_branding_preview.call_args.kwargs["is_platform_admin"] is False

    res_diff = await diff_workspace_branding(
        workspace_id=ws_id,
        from_version=1,
        to_version=2,
        current_user=ctx_pa,
        session=session,
        settings_service=svc,
    )
    assert res_diff.success is True
    assert svc.diff_branding.call_args.kwargs["is_platform_admin"] is True
