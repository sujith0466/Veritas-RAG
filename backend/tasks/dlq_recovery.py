"""Redis Dead-Letter Queue (DLQ) recovery and quarantine worker.

Consumes failed cleanup items from the four Redis list DLQs:
1. document:cleanup:dlq
2. retention:dlq
3. folder:purge:dlq
4. workspace:cleanup:dlq

Replays idempotent document external-cleanup items (Qdrant + Object Storage)
up to MAX_REPLAY_ATTEMPTS, and quarantines unrecoverable items with structured
alerts so failed messages are preserved without infinite replay loops.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
import uuid

from celery import shared_task
import structlog

from backend.cache.client import get_redis_client

logger = structlog.get_logger(__name__)

REDIS_DLQ_KEYS = (
    "document:cleanup:dlq",
    "retention:dlq",
    "folder:purge:dlq",
    "workspace:cleanup:dlq",
)
MAX_REPLAY_ATTEMPTS = 3
DEFAULT_BATCH_SIZE = 25


async def _replay_document_cleanup(tenant_id: str, document_id: str) -> None:
    """Idempotently delete Qdrant vectors and object storage prefix for a document."""
    from backend.database.engine import get_session_factory
    from backend.database.rls import rls_context_scope
    from backend.document.storage.factory import StorageProviderFactory
    from backend.modules.vector.services.vector_service import VectorStorageService

    doc_uuid = uuid.UUID(str(document_id))
    storage = StorageProviderFactory.get_provider()
    await storage.delete_prefix(f"documents/{tenant_id}/{doc_uuid}")

    with rls_context_scope(tenant_id=str(tenant_id)):
        session_factory = get_session_factory()
        async with session_factory() as session:
            vector_service = VectorStorageService(session=session)
            await vector_service.delete_document_points(
                document_id=doc_uuid, tenant_id=str(tenant_id)
            )
            await session.commit()


def _parse_dlq_item(raw: str | bytes) -> dict:
    """Parse a Redis DLQ entry (JSON object or legacy colon-delimited string)."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, TypeError):
        pass
    return {"raw_payload": text}


async def process_redis_dlqs(
    redis_client=None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_replay_attempts: int = MAX_REPLAY_ATTEMPTS,
) -> dict[str, int]:
    """Consume bounded batches from all four Redis DLQs safely and idempotently."""
    redis = redis_client if redis_client is not None else get_redis_client()
    if redis is None:
        return {"replayed": 0, "requeued": 0, "quarantined": 0}

    lock_key = "cron_lock:recover_redis_dlqs"
    lock_acquired = False
    try:
        lock_res = await redis.set(lock_key, "locked", ex=300, nx=True)
        if not lock_res:
            return {"replayed": 0, "requeued": 0, "quarantined": 0}
        lock_acquired = True
    except Exception as exc:
        logger.warning("Failed to acquire DLQ recovery lock", error=str(exc))
        return {"replayed": 0, "requeued": 0, "quarantined": 0}

    stats = {"replayed": 0, "requeued": 0, "quarantined": 0}
    try:
        for dlq_key in REDIS_DLQ_KEYS:
            requeue_buffer: list[str] = []
            try:
                for _ in range(batch_size):
                    raw = await redis.lpop(dlq_key)
                    if raw is None:
                        break

                    item = _parse_dlq_item(raw)
                    attempts = int(item.get("_replay_attempts", 0))
                    tenant_id = item.get("tenant_id")
                    document_id = item.get("document_id")

                    # Document-level cleanups (document:cleanup:dlq & retention:dlq) are safe to replay idempotently
                    if dlq_key in ("document:cleanup:dlq", "retention:dlq") and tenant_id and document_id:
                        try:
                            await _replay_document_cleanup(str(tenant_id), str(document_id))
                            stats["replayed"] += 1
                            logger.info(
                                "Replayed Redis DLQ document cleanup",
                                dlq_key=dlq_key,
                                tenant_id=str(tenant_id),
                                document_id=str(document_id),
                            )
                            continue
                        except Exception as replay_err:
                            attempts += 1
                            item["_replay_attempts"] = attempts
                            item["_last_replay_error"] = str(replay_err)
                            item["_last_replay_at"] = datetime.now(UTC).isoformat()

                            if attempts < max_replay_attempts:
                                requeue_buffer.append(json.dumps(item))
                                stats["requeued"] += 1
                                logger.warning(
                                    "Redis DLQ replay failed; scheduled for next Beat cycle",
                                    dlq_key=dlq_key,
                                    attempts=attempts,
                                    error=str(replay_err),
                                )
                                continue

                    # Exhausted retries or non-auto-replayable item (folder:purge:dlq / workspace:cleanup:dlq) -> quarantine
                    item.setdefault("_quarantined_at", datetime.now(UTC).isoformat())
                    item.setdefault("_source_dlq", dlq_key)
                    await redis.rpush(f"{dlq_key}:quarantine", json.dumps(item))
                    stats["quarantined"] += 1
                    logger.error(
                        "Quarantined unrecoverable Redis DLQ item for operator review",
                        dlq_key=dlq_key,
                        attempts=attempts,
                    )
            finally:
                if requeue_buffer:
                    await redis.rpush(dlq_key, *requeue_buffer)
    finally:
        if lock_acquired:
            try:
                await redis.delete(lock_key)
            except Exception:
                pass

    return stats


@shared_task(
    name="backend.tasks.dlq_recovery.recover_redis_dlqs_task",
    bind=True,
    ignore_result=True,
)
def recover_redis_dlqs_task(self):
    """Periodic Celery task for bounded Redis DLQ recovery and quarantine."""
    async def _run():
        from backend.cache.client import disconnect_redis_pool
        try:
            return await process_redis_dlqs()
        finally:
            await disconnect_redis_pool()

    return asyncio.run(_run())
