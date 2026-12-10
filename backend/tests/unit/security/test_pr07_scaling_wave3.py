"""Wave 3 targeted tests for PR07-003, PR07-004, PR07-005, PR07-006, and PR07-008."""

from __future__ import annotations

import pathlib
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.repositories.notification_repository import NotificationRepository


MIGRATION_PATH = (
    pathlib.Path(__file__).resolve().parents[3]
    / "database"
    / "migrations"
    / "versions"
    / "20261210_pr07_indexes_and_rls_sargable.py"
)


def test_wave3_migration_contains_concurrent_indexes_sargable_rls_and_timeouts():
    src = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "autocommit_block()" in src
    for idx_name in (
        "ix_documents_tenant_created_active",
        "ix_audit_logs_tenant_created_desc",
        "ix_chat_sessions_tenant_user_updated_active",
        "ix_workspace_invitations_ws_created_active",
        "ix_processing_jobs_doc_created_active",
        "ix_processing_jobs_active_status_created",
        "ix_notifications_user_tenant_unread_created",
    ):
        assert f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {idx_name}" in src

    assert "CREATE OR REPLACE FUNCTION public.rls_uuid_setting" in src
    assert "lock_timeout = '5s'" in src
    assert "idle_in_transaction_session_timeout = '30s'" in src
    assert "tenant_id IS NULL AND user_id = public.rls_uuid_setting('app.current_user_id')" in src


@pytest.mark.asyncio
async def test_pr07_005_notification_repository_uses_union_all_for_tenant_reads():
    executed_sql: list[str] = []

    class FakeResult:
        def __init__(self, scalar_val=None, scalars_list=None):
            self._scalar = scalar_val
            self._scalars = scalars_list or []

        def scalar(self):
            return self._scalar

        def scalars(self):
            return SimpleNamespace(all=lambda: self._scalars)

    async def fake_execute(stmt):
        executed_sql.append(str(stmt))
        if len(executed_sql) == 1:
            return FakeResult(scalar_val=3)
        if len(executed_sql) == 2:
            return FakeResult(scalar_val=1)
        return FakeResult(scalars_list=[SimpleNamespace(id=uuid.uuid4())])

    session = MagicMock()
    session.execute = AsyncMock(side_effect=fake_execute)
    repo = NotificationRepository(session)

    t_id = uuid.uuid4()
    u_id = uuid.uuid4()

    unread = await repo.get_unread_count(tenant_id=t_id, user_id=u_id)
    assert unread == 3
    assert "UNION ALL" in executed_sql[0].upper()

    items, total = await repo.list_notifications(tenant_id=t_id, user_id=u_id, unread_only=True)
    assert total == 1
    assert len(items) == 1
    assert "UNION ALL" in executed_sql[1].upper()
