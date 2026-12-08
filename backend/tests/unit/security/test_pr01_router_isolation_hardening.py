"""Regression tests for PR-01 router authorization and storage diagnostic-role hardening."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from fastapi import HTTPException

from backend.api.v1.routes.storage import get_file as storage_get_file
from backend.core.auth.context import UserContext
from backend.core.permissions.rbac import Role
from backend.modules.chat.api.export_routes import _verify_workspace_access as verify_export_access
from backend.modules.chunking.api.routes import _verify_workspace_access as verify_chunking_access
from backend.modules.embedding.api.routes import _verify_emb_workspace as verify_embedding_access
from backend.modules.evaluation.api.routes import _authorize_evaluation_access
from backend.modules.reliability.api.routes import (
    _authorize_circuit_breaker_access,
    _authorize_reliability_access,
)
from backend.modules.retrieval.api.routes import _authorize_retrieval_access
from backend.modules.vector.api.routes import _authorize_vector_access


def _make_admin_user(*, demo_simulated: bool = False) -> UserContext:
    return UserContext(
        id=uuid.uuid4(),
        email="admin@example.com",
        role=Role.PLATFORM_ADMIN.value,
        tenant_id=str(uuid.uuid4()),
        demo_simulated=demo_simulated,
    )


def _mock_db_session(db_role: str | None = None) -> AsyncMock:
    session = AsyncMock()
    scalar_result = MagicMock()
    scalar_result.scalar_one_or_none.return_value = (
        SimpleNamespace(role=db_role, is_active=True, is_deleted=False)
        if db_role is not None
        else None
    )
    session.execute.return_value = scalar_result
    return session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "auth_fn",
    [
        verify_chunking_access,
        verify_embedding_access,
        _authorize_evaluation_access,
        _authorize_reliability_access,
        _authorize_retrieval_access,
        _authorize_vector_access,
    ],
)
async def test_module_routers_reject_demo_simulated_platform_admin(auth_fn):
    user = _make_admin_user(demo_simulated=True)
    session = _mock_db_session(db_role="platform_admin")

    with pytest.raises(HTTPException) as exc_info:
        await auth_fn(str(uuid.uuid4()), user, session)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "auth_fn",
    [
        verify_chunking_access,
        verify_embedding_access,
        _authorize_evaluation_access,
        _authorize_reliability_access,
        _authorize_retrieval_access,
        _authorize_vector_access,
    ],
)
async def test_module_routers_reject_demoted_platform_admin(auth_fn):
    user = _make_admin_user(demo_simulated=False)
    session = _mock_db_session(db_role="member")

    with pytest.raises(HTTPException) as exc_info:
        await auth_fn(str(uuid.uuid4()), user, session)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "auth_fn",
    [
        verify_chunking_access,
        verify_embedding_access,
        _authorize_evaluation_access,
        _authorize_reliability_access,
        _authorize_retrieval_access,
        _authorize_vector_access,
    ],
)
async def test_module_routers_allow_verified_db_platform_admin(auth_fn):
    user = _make_admin_user(demo_simulated=False)
    session = _mock_db_session(db_role="platform_admin")

    await auth_fn(str(uuid.uuid4()), user, session)


@pytest.mark.asyncio
async def test_export_routes_rejects_demo_simulated_and_demoted_platform_admin():
    ws_id = uuid.uuid4()
    member_repo = AsyncMock()

    sim_admin = _make_admin_user(demo_simulated=True)
    with pytest.raises(HTTPException) as exc_sim:
        await verify_export_access(ws_id, sim_admin, member_repo, session=_mock_db_session("platform_admin"))
    assert exc_sim.value.status_code == 403

    demoted_admin = _make_admin_user(demo_simulated=False)
    with pytest.raises(HTTPException) as exc_demoted:
        await verify_export_access(ws_id, demoted_admin, member_repo, session=_mock_db_session("member"))
    assert exc_demoted.value.status_code == 403

    verified_admin = _make_admin_user(demo_simulated=False)
    await verify_export_access(ws_id, verified_admin, member_repo, session=_mock_db_session("platform_admin"))


@pytest.mark.asyncio
async def test_reliability_system_circuit_breaker_rejects_unverified_platform_admin():
    gateway = SimpleNamespace(
        circuit_breaker=SimpleNamespace(is_system_target=lambda tenant_id, target: True)
    )
    sim_admin = _make_admin_user(demo_simulated=True)

    with pytest.raises(HTTPException) as exc_info:
        await _authorize_circuit_breaker_access(
            "global_llm", "system", sim_admin, gateway, _mock_db_session("platform_admin")
        )
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("diag_role", [Role.PLATFORM_SUPPORT.value, Role.PLATFORM_AUDITOR.value])
async def test_storage_route_excludes_diagnostic_roles_even_with_matching_tenant(diag_role: str):
    tenant_id = str(uuid.uuid4())
    user = UserContext(
        id=uuid.uuid4(),
        email="diag@example.com",
        role=diag_role,
        tenant_id=tenant_id,
    )
    session = _mock_db_session()

    with pytest.raises(HTTPException) as exc_info:
        await storage_get_file("documents", f"{tenant_id}/secret.pdf", user=user, session=session)

    assert exc_info.value.status_code == 403
    assert "diagnostic roles" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_storage_route_rejects_demo_simulated_platform_admin():
    tenant_id = str(uuid.uuid4())
    sim_admin = UserContext(
        id=uuid.uuid4(),
        email="admin@example.com",
        role=Role.PLATFORM_ADMIN.value,
        tenant_id=tenant_id,
        demo_simulated=True,
    )
    session = _mock_db_session(db_role="platform_admin")

    with pytest.raises(HTTPException) as exc_info:
        await storage_get_file("documents", f"{tenant_id}/secret.pdf", user=sim_admin, session=session)

    assert exc_info.value.status_code == 403


def test_unmounted_stub_routers_are_not_exposed_in_app_routes():
    from backend.main import create_app

    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/ws/{tenant_id}" not in paths
    assert not any("bulk_uploads" in p for p in paths)
