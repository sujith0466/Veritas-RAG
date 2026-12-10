"""Repository for in-app notifications."""

from datetime import UTC, datetime
from typing import Sequence
import uuid

from sqlalchemy import and_, func, or_, select, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.entities.notification import Notification
from backend.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    """Async repository for querying and mutating in-app notifications."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Notification)

    @staticmethod
    def _build_isolation_branches(tenant_id: uuid.UUID | None, user_id: uuid.UUID) -> list:
        """Build mutually exclusive tenant/user predicates so UNION ALL can use index scans."""
        nil_uuid = uuid.UUID("00000000-0000-0000-0000-000000000000")
        if not tenant_id or tenant_id == nil_uuid:
            return [
                and_(
                    Notification.user_id == user_id,
                    Notification.tenant_id.is_(None),
                )
            ]
        return [
            and_(Notification.tenant_id == tenant_id, Notification.user_id == user_id),
            and_(Notification.tenant_id == tenant_id, Notification.user_id.is_(None)),
            and_(Notification.tenant_id.is_(None), Notification.user_id == user_id),
        ]

    @staticmethod
    def _build_isolation_filter(tenant_id: uuid.UUID | None, user_id: uuid.UUID):
        """Construct tenant and user isolation predicate supporting user-scoped notifications."""
        nil_uuid = uuid.UUID("00000000-0000-0000-0000-000000000000")
        if not tenant_id or tenant_id == nil_uuid:
            return and_(
                Notification.user_id == user_id,
                Notification.tenant_id.is_(None),
            )
        return or_(
            and_(
                Notification.tenant_id == tenant_id,
                or_(Notification.user_id == user_id, Notification.user_id.is_(None)),
            ),
            and_(
                Notification.tenant_id.is_(None),
                Notification.user_id == user_id,
            ),
        )

    async def create_notification(
        self,
        tenant_id: uuid.UUID | None,
        title: str,
        message: str,
        user_id: uuid.UUID | None = None,
        category: str = "SYSTEM",
        severity: str = "INFO",
        action_url: str | None = None,
        payload_json: dict | None = None,
    ) -> Notification:
        """Create and persist a new in-app notification."""
        notification = Notification(
            tenant_id=tenant_id,
            user_id=user_id,
            category=category,
            severity=severity,
            title=title,
            message=message,
            action_url=action_url,
            payload_json=payload_json,
            is_read=False,
            read_at=None,
        )
        self.session.add(notification)
        await self.session.flush()
        await self.session.refresh(notification)
        return notification

    async def list_notifications(
        self,
        tenant_id: uuid.UUID | None,
        user_id: uuid.UUID,
        category: str | None = None,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[Sequence[Notification], int]:
        """Fetch paginated notifications with tenant and user isolation."""
        common_filters = [Notification.is_deleted.is_(False)]
        if category:
            common_filters.append(Notification.category == category.upper())
        if unread_only:
            common_filters.append(Notification.is_read.is_(False))

        branches = self._build_isolation_branches(tenant_id, user_id)
        offset = max(0, (page - 1) * page_size)

        if len(branches) == 1:
            base_filters = [*common_filters, branches[0]]
            count_stmt = select(func.count(Notification.id)).where(*base_filters)
            total_count = (await self.session.execute(count_stmt)).scalar() or 0
            items_stmt = (
                select(Notification)
                .where(*base_filters)
                .order_by(Notification.created_at.desc())
                .offset(offset)
                .limit(page_size)
            )
            result = await self.session.execute(items_stmt)
            return result.scalars().all(), total_count

        # PR07-005: UNION ALL of mutually exclusive branches avoids Seq Scan OR filters
        union_q = union_all(
            *[
                select(Notification.id.label("id"), Notification.created_at.label("created_at")).where(
                    *common_filters, branch
                )
                for branch in branches
            ]
        ).subquery()

        count_stmt = select(func.count()).select_from(union_q)
        total_count = (await self.session.execute(count_stmt)).scalar() or 0
        if total_count == 0:
            return [], 0

        paged_ids_subq = (
            select(union_q.c.id)
            .order_by(union_q.c.created_at.desc())
            .offset(offset)
            .limit(page_size)
            .subquery()
        )
        items_stmt = (
            select(Notification)
            .where(Notification.id.in_(select(paged_ids_subq.c.id)))
            .order_by(Notification.created_at.desc())
        )
        result = await self.session.execute(items_stmt)
        items = result.scalars().all()

        return items, total_count

    async def get_unread_count(
        self,
        tenant_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> int:
        """Return the total count of unread active notifications."""
        branches = self._build_isolation_branches(tenant_id, user_id)
        common_filters = [
            Notification.is_deleted.is_(False),
            Notification.is_read.is_(False),
        ]
        if len(branches) == 1:
            stmt = select(func.count(Notification.id)).where(*common_filters, branches[0])
            count = (await self.session.execute(stmt)).scalar()
            return count or 0

        union_q = union_all(
            *[select(Notification.id).where(*common_filters, branch) for branch in branches]
        ).subquery()
        stmt = select(func.count()).select_from(union_q)
        count = (await self.session.execute(stmt)).scalar()
        return count or 0

    async def mark_as_read(
        self,
        notification_id: uuid.UUID,
        tenant_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> Notification | None:
        """Mark a single authorized notification as read."""
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.is_deleted.is_(False),
            self._build_isolation_filter(tenant_id, user_id),
        )
        result = await self.session.execute(stmt)
        notification = result.scalar_one_or_none()

        if notification and not notification.is_read:
            notification.is_read = True
            notification.read_at = datetime.now(UTC)
            await self.session.flush()

        return notification

    async def mark_all_as_read(
        self,
        tenant_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> int:
        """Mark all unread active notifications for this user as read."""
        stmt = (
            update(Notification)
            .where(
                Notification.is_deleted.is_(False),
                Notification.is_read.is_(False),
                self._build_isolation_filter(tenant_id, user_id),
            )
            .values(
                is_read=True,
                read_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return result.rowcount

    async def dismiss_notification(
        self,
        notification_id: uuid.UUID,
        tenant_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> bool:
        """Soft-delete an authorized notification."""
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.is_deleted.is_(False),
            self._build_isolation_filter(tenant_id, user_id),
        )
        result = await self.session.execute(stmt)
        notification = result.scalar_one_or_none()

        if notification:
            notification.is_deleted = True
            notification.updated_at = datetime.now(UTC)
            await self.session.flush()
            return True
        return False
