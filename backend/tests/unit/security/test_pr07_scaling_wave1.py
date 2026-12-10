"""Wave 1 targeted tests for PR07-001, PR07-002, PR07-009, and SCALE-003."""

from __future__ import annotations

from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.dependencies.workspace import get_workspace_member_or_raise
from backend.core.permissions.rbac import Role
from backend.models.entities.workspace_member import MemberStatus
from backend.modules.knowledge_base.services.knowledge_base_service import KnowledgeBaseService


@pytest.mark.asyncio
async def test_pr07_001_workspace_authz_skips_selectinload_relations():
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    user_ctx = SimpleNamespace(id=user_id, role=Role.MEMBER.value, email="m@example.com")
    fake_member = SimpleNamespace(status=MemberStatus.ACTIVE.value, role="MEMBER")

    with patch("backend.core.dependencies.workspace.WorkspaceMemberRepository") as repo_cls:
        repo_inst = MagicMock()
        repo_inst.get_membership = AsyncMock(return_value=fake_member)
        repo_cls.return_value = repo_inst

        res = await get_workspace_member_or_raise(ws_id, user_ctx, AsyncMock())
        assert res is fake_member
        repo_inst.get_membership.assert_awaited_once_with(
            workspace_id=ws_id,
            user_id=user_id,
            include_suspended=False,
            include_relations=False,
        )


@pytest.mark.asyncio
async def test_pr07_002_knowledge_base_batches_chunk_counts():
    ws_id = uuid.uuid4()
    d1, v1 = uuid.uuid4(), uuid.uuid4()
    d2, v2 = uuid.uuid4(), uuid.uuid4()
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    doc1 = SimpleNamespace(id=d1, name="a.pdf", status="READY", user_metadata={})
    ver1 = SimpleNamespace(id=v1, created_at=now)
    doc2 = SimpleNamespace(id=d2, name="b.pdf", status="READY", user_metadata={"is_stale": True, "freshness_score": 80.0})
    ver2 = SimpleNamespace(id=v2, created_at=now)

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            MagicMock(scalar=MagicMock(return_value=2)),  # total_count
            MagicMock(all=MagicMock(return_value=[(doc1, ver1), (doc2, ver2)])),  # docs_stmt
            MagicMock(all=MagicMock(return_value=[(v1, 12), (v2, 7)])),  # single batched GROUP BY
        ]
    )

    svc = KnowledgeBaseService(session=session)
    dtos, total = await svc.get_documents_status(ws_id, limit=50, offset=0)

    assert total == 2
    assert len(dtos) == 2
    assert dtos[0].chunk_count == 12
    assert dtos[1].chunk_count == 7
    # Exactly 3 queries (count, list, batched chunk count), NOT 2 + N
    assert session.execute.await_count == 3


@pytest.mark.asyncio
async def test_scale_003_jwt_uses_single_mget_and_event_dispatcher_reuses_pool():
    from backend.core.events.dispatcher import EventDispatcher
    from backend.core.security.jwt import InvalidTokenException, JWTService

    mock_redis = MagicMock()
    mock_redis.mget = AsyncMock(return_value=[None, None, None])
    mock_redis.get = AsyncMock()

    jwt_svc = JWTService()
    jwt_svc.redis = mock_redis
    uid = str(uuid.uuid4())
    tid = str(uuid.uuid4())
    user_obj = SimpleNamespace(id=uid, email="u@example.com", role="MEMBER", tenant_id=tid)
    token, _, _ = await jwt_svc.issue_tokens(user=user_obj, workspace_id=tid, role="MEMBER")

    payload = await jwt_svc.verify_token(token)
    assert payload.sub == uid
    assert mock_redis.mget.await_count == 1
    assert mock_redis.get.await_count == 0

    # Revoked token detected via mget
    mock_redis.mget = AsyncMock(return_value=[b"1", None, None])
    with pytest.raises(InvalidTokenException):
        await jwt_svc.verify_token(token)

    # EventDispatcher reuses shared Redis client
    shared_redis = MagicMock()
    shared_redis.publish = AsyncMock(return_value=1)
    shared_redis.aclose = AsyncMock()
    dispatcher = EventDispatcher()
    scheduled_coros = []

    def _capture_task(coro):
        scheduled_coros.append(coro)
        return MagicMock()

    try:
        with (
            patch("backend.cache.client.get_redis_client", return_value=shared_redis),
            patch("asyncio.create_task", side_effect=_capture_task),
        ):
            await dispatcher.publish(
                SimpleNamespace(
                    event_id=str(uuid.uuid4()),
                    event_type="document.indexed",
                    tenant_id=tid,
                    user_id=uid,
                    occurred_at="2026-01-01T00:00:00Z",
                    model_dump=lambda mode=None: {"tenant_id": tid, "user_id": uid},
                )
            )
            assert len(scheduled_coros) >= 1
            await scheduled_coros[0]
    finally:
        for c in scheduled_coros:
            c.close()

    shared_redis.publish.assert_awaited_once()
    shared_redis.aclose.assert_not_awaited()
