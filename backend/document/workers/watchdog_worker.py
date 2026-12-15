"""Document Pipeline Watchdog Worker.

Celery Beat watchdog task sweeping documents stuck in CHUNKING, EMBEDDING, or VECTOR_SYNC (ARCH-005).
"""

from datetime import UTC, datetime, timedelta
import uuid

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from backend.cache.client import get_redis_client
from backend.database.engine import get_session_factory
from backend.document.models.document import Document, DocumentStatus
from backend.document.models.job import ProcessingJob
from backend.document.services.failure_service import PipelineFailureSynchronizer
from backend.modules.embedding.models.embedding_job import EmbeddingJob

logger = structlog.get_logger(__name__)


async def sweep_stale_pipeline_documents(
    stale_threshold_minutes: int = 15,
    max_age_hours: int = 24,
    session: AsyncSession | None = None,
    redis_client = None,
) -> int:
    """Identify documents stuck in non-terminal processing states and apply safe recovery (ARCH-005).

    Handles documents stuck in CHUNKING, EMBEDDING, or VECTOR_SYNC states:
    - Verifies active distributed task locks (vector sync, embedding job, chunking) to prevent race conditions.
    - If retries remain on the active processing job: re-dispatches the stuck stage with correct queues and contracts.
    - If retries are exhausted (or no job found): transitions to terminal FAILED via PipelineFailureSynchronizer
      with error_code='STUCK_PIPELINE_TIMEOUT', enabling the user to retry the document.
    """
    if session is None:
        return 0

    redis = redis_client if redis_client is not None else get_redis_client()

    # 1. Acquire distributed lock to prevent concurrent watchdog execution
    lock_key = "cron_lock:sweep_stale_pipeline_documents"
    lock_acquired = False
    if redis is not None:
        try:
            lock_res = await redis.set(lock_key, "locked", ex=120, nx=True)
            if not lock_res:
                logger.info("Concurrent pipeline watchdog execution skipped due to active lock")
                return 0
            lock_acquired = True
        except Exception as lock_err:
            logger.warning("Redis lock acquisition failed for watchdog, safely aborting sweep", error=str(lock_err))
            return 0

    handled_count = 0
    now = datetime.now(UTC)
    threshold_dt = now - timedelta(minutes=stale_threshold_minutes)
    oldest_dt = now - timedelta(hours=max_age_hours) if max_age_hours else None

    try:
        # 2. Query for documents stuck in intermediate pipeline states
        stuck_statuses = [
            DocumentStatus.PROCESSED,
            DocumentStatus.CHUNKING,
            DocumentStatus.CHUNKED,
            DocumentStatus.EMBEDDING,
            DocumentStatus.EMBEDDED,
            DocumentStatus.VECTOR_SYNC,
        ]

        stmt = (
            select(Document)
            .where(
                Document.status.in_(stuck_statuses),
                Document.is_deleted.is_(False),
                Document.updated_at <= threshold_dt,
            )
        )
        if oldest_dt:
            stmt = stmt.where(Document.updated_at >= oldest_dt)

        result = await session.execute(stmt)
        stuck_docs = list(result.scalars().all())

        emb_jobs_by_key: dict[tuple[Any, Any], EmbeddingJob] = {}
        proc_jobs_by_doc: dict[Any, ProcessingJob] = {}
        if stuck_docs:
            emb_doc_ids = [
                d.id
                for d in stuck_docs
                if (d.status.value if hasattr(d.status, "value") else str(d.status))
                == DocumentStatus.EMBEDDING.value
            ]
            if emb_doc_ids:
                emb_batch_stmt = (
                    select(EmbeddingJob)
                    .where(
                        EmbeddingJob.document_id.in_(emb_doc_ids),
                        EmbeddingJob.is_deleted.is_(False),
                    )
                    .order_by(EmbeddingJob.created_at.desc())
                )
                for ej in (await session.execute(emb_batch_stmt)).scalars().all():
                    key = (ej.document_id, ej.tenant_id)
                    if key not in emb_jobs_by_key:
                        emb_jobs_by_key[key] = ej

            all_doc_ids = [d.id for d in stuck_docs]
            proc_batch_stmt = (
                select(ProcessingJob)
                .where(
                    ProcessingJob.document_id.in_(all_doc_ids),
                    ProcessingJob.is_deleted.is_(False),
                )
                .order_by(ProcessingJob.created_at.desc())
            )
            for pj in (await session.execute(proc_batch_stmt)).scalars().all():
                if pj.document_id not in proc_jobs_by_doc:
                    proc_jobs_by_doc[pj.document_id] = pj

        for doc in stuck_docs:
            doc_id_str = str(doc.id)
            doc_status_val = doc.status.value if hasattr(doc.status, "value") else str(doc.status)
            version_id_str = str(doc.latest_version_id) if doc.latest_version_id else ""

            # Fetch active EmbeddingJob if in EMBEDDING stage
            emb_job = (
                emb_jobs_by_key.get((doc.id, doc.tenant_id))
                if doc_status_val == DocumentStatus.EMBEDDING.value
                else None
            )

            # Check if active task lock exists in Redis
            if redis is not None:
                try:
                    # Stage-specific worker lock detection:
                    if doc_status_val == DocumentStatus.VECTOR_SYNC.value and version_id_str:
                        if await redis.exists(f"lock:vector:sync:{version_id_str}"):
                            logger.info("Vector sync worker lock is active; skipping watchdog sweep", document_id=doc_id_str, version_id=version_id_str)
                            continue
                    elif doc_status_val == DocumentStatus.EMBEDDING.value and emb_job is not None:
                        if await redis.exists(f"lock:embedding:job:{emb_job.id}"):
                            logger.info("Embedding worker lock is active; skipping watchdog sweep", document_id=doc_id_str, job_id=str(emb_job.id))
                            continue
                    elif doc_status_val == DocumentStatus.CHUNKING.value and version_id_str:
                        if await redis.exists(f"lock:chunking:{version_id_str}"):
                            logger.info("Chunking worker lock is active; skipping watchdog sweep", document_id=doc_id_str, version_id=version_id_str)
                            continue

                    # Generic doc lock fallback
                    doc_lock = f"lock:doc_lock:{doc_id_str}"
                    if await redis.exists(doc_lock):
                        logger.info("Document worker lock is active; skipping watchdog sweep", document_id=doc_id_str)
                        continue
                except Exception as lock_check_err:
                    logger.warning("Error checking worker locks in Redis, proceeding with caution", document_id=doc_id_str, error=str(lock_check_err))

            # Lookup pre-fetched active ProcessingJob
            job = proc_jobs_by_doc.get(doc.id)

            can_retry = job is not None and (job.retry_count or 0) < (job.max_retries or 3)

            if can_retry:
                # Increment retry count; preserve COMPLETED on ingestion job if already past extraction
                previous_retry_count = job.retry_count or 0
                previous_status = job.status
                job.retry_count = previous_retry_count + 1
                if previous_status != "COMPLETED":
                    job.status = "QUEUED"
                doc.updated_at = now
                session.add(job)
                session.add(doc)

                # Re-dispatch based on current stuck stage
                try:
                    if doc_status_val in (DocumentStatus.VECTOR_SYNC.value, DocumentStatus.EMBEDDED.value):
                        from backend.modules.vector.workers.tasks import sync_vectors_to_qdrant_task
                        sync_vectors_to_qdrant_task.apply_async(
                            args=[doc_id_str, version_id_str, doc.tenant_id],
                            queue="indexing",
                        )
                    elif doc_status_val == DocumentStatus.EMBEDDING.value:
                        if emb_job is not None:
                            from backend.modules.embedding.workers.tasks import process_embedding_batch_task
                            process_embedding_batch_task.apply_async(
                                args=[str(emb_job.id), doc.tenant_id, 100, False],
                                queue="embeddings",
                            )
                        else:
                            from backend.modules.chunking.workers.tasks import process_document_chunking_task
                            process_document_chunking_task.apply_async(
                                args=[doc.tenant_id, doc_id_str, version_id_str],
                                queue="ingestion",
                            )
                    elif doc_status_val == DocumentStatus.CHUNKED.value:
                        from backend.core.config import get_settings
                        from backend.modules.embedding.repositories.embedding_repository import EmbeddingRepository
                        from backend.modules.embedding.services.embedding_service import EmbeddingService
                        from backend.modules.embedding.workers.tasks import process_embedding_batch_task

                        emb_settings = get_settings().embeddings
                        emb_svc = EmbeddingService(repository=EmbeddingRepository(session))
                        new_emb_job = await emb_svc.initiate_embedding_job(
                            tenant_id=doc.tenant_id,
                            document_id=doc.id,
                            document_version_id=uuid.UUID(version_id_str) if version_id_str else doc.latest_version_id,
                            provider=emb_settings.default_provider,
                            model_name=emb_settings.local_model if emb_settings.default_provider == "local" else emb_settings.openai_model,
                            batch_size=emb_settings.batch_size,
                        )
                        process_embedding_batch_task.apply_async(
                            args=[str(new_emb_job.id), doc.tenant_id, emb_settings.batch_size, False],
                            queue="embeddings",
                        )
                    else:
                        from backend.modules.chunking.workers.tasks import process_document_chunking_task
                        process_document_chunking_task.apply_async(
                            args=[doc.tenant_id, doc_id_str, version_id_str],
                            queue="ingestion",
                        )
                    handled_count += 1
                    logger.info("Watchdog requeued stuck pipeline document", document_id=doc_id_str, stage=doc_status_val, retry=job.retry_count)
                except Exception as dispatch_err:
                    job.retry_count = previous_retry_count
                    job.status = previous_status
                    session.add(job)
                    logger.error("Watchdog redispatch failed", document_id=doc_id_str, error=str(dispatch_err))
            else:
                # Mark as FAILED via PipelineFailureSynchronizer (safe terminal recovery)
                stage_name = doc_status_val.lower()
                await PipelineFailureSynchronizer.record_pipeline_failure(
                    session=session,
                    document_id=doc.id,
                    failing_stage=stage_name,
                    error_code="STUCK_PIPELINE_TIMEOUT",
                    error_message=f"Document stuck in {doc_status_val} exceeding {stale_threshold_minutes}m threshold",
                    tenant_id=doc.tenant_id,
                    version_id=doc.latest_version_id,
                    job_id=job.id if job else None,
                    embedding_job_id=emb_job.id if emb_job else None,
                )
                handled_count += 1
                logger.warning(
                    "Watchdog marked stuck document as FAILED after retries exhausted",
                    document_id=doc_id_str,
                    stage=doc_status_val,
                )

        await session.flush()
    finally:
        if lock_acquired and redis is not None:
            try:
                await redis.delete(lock_key)
            except Exception:
                pass

    return handled_count


@shared_task(
    name="documents.sweep_stale_pipeline_documents",
    bind=True,
    ignore_result=True,
)
def sweep_stale_pipeline_documents_task(self):
    """Celery periodic task executing pipeline watchdog sweep."""
    import asyncio

    async def _run():
        from backend.cache.client import disconnect_redis_pool
        try:
            session_factory = get_session_factory()
            async with session_factory() as session:
                count = await sweep_stale_pipeline_documents(stale_threshold_minutes=15, session=session)
                if count > 0:
                    await session.commit()
                    logger.info("Watchdog sweep recovered stuck pipeline documents", count=count)
        finally:
            await disconnect_redis_pool()

    return asyncio.run(_run())


async def sweep_abandoned_pending_uploads(
    pending_threshold_minutes: int = 120,
    batch_size: int = 50,
    session: AsyncSession | None = None,
    redis_client=None,
    storage_provider=None,
) -> int:
    """Safely expire abandoned presigned PENDING uploads in bounded batches.

    Only marks a PENDING document as FAILED (PRESIGNED_UPLOAD_EXPIRED) when:
    - It is older than `pending_threshold_minutes` (default 120m > 60m presigned URL TTL)
    - StorageProvider.object_exists() explicitly confirms the object was never uploaded
    Never deletes or expires records if object storage is unreachable.
    """
    if session is None:
        return 0

    redis = redis_client if redis_client is not None else get_redis_client()
    lock_key = "cron_lock:sweep_abandoned_pending_uploads"
    lock_acquired = False
    if redis is not None:
        try:
            lock_res = await redis.set(lock_key, "locked", ex=120, nx=True)
            if not lock_res:
                return 0
            lock_acquired = True
        except Exception as lock_err:
            logger.warning("Redis lock acquisition failed for pending upload sweep", error=str(lock_err))
            return 0

    handled_count = 0
    now = datetime.now(UTC)
    threshold_dt = now - timedelta(minutes=pending_threshold_minutes)

    try:
        from sqlalchemy.orm import selectinload
        from backend.document.models.document import DocumentVersion
        from backend.document.storage.factory import StorageProviderFactory

        storage = storage_provider if storage_provider is not None else StorageProviderFactory.get_provider()

        stmt = (
            select(Document)
            .where(
                Document.status == DocumentStatus.PENDING,
                Document.is_deleted.is_(False),
                Document.created_at <= threshold_dt,
            )
            .order_by(Document.created_at.asc())
            .limit(batch_size)
        )
        pending_docs = list((await session.execute(stmt)).scalars().all())
        if not pending_docs:
            return 0

        version_ids = [d.latest_version_id for d in pending_docs if d.latest_version_id is not None]
        versions_by_id: dict[uuid.UUID, DocumentVersion] = {}
        if version_ids:
            ver_stmt = (
                select(DocumentVersion)
                .options(selectinload(DocumentVersion.storage_object))
                .where(DocumentVersion.id.in_(version_ids))
            )
            for ver in (await session.execute(ver_stmt)).scalars().all():
                versions_by_id[ver.id] = ver

        for doc in pending_docs:
            ver = versions_by_id.get(doc.latest_version_id) if doc.latest_version_id else None
            storage_obj = getattr(ver, "storage_object", None) if ver else None
            if storage_obj is not None:
                try:
                    exists = await storage.object_exists(storage_obj.object_key)
                except Exception as storage_err:
                    logger.warning(
                        "Skipping pending upload reconciliation due to storage error",
                        document_id=str(doc.id),
                        error=str(storage_err),
                    )
                    continue
                if exists:
                    continue

            await PipelineFailureSynchronizer.record_pipeline_failure(
                session=session,
                document_id=doc.id,
                failing_stage="upload",
                error_code="PRESIGNED_UPLOAD_EXPIRED",
                error_message=f"Presigned upload remained PENDING past {pending_threshold_minutes}m threshold with no stored object",
                tenant_id=doc.tenant_id,
                version_id=doc.latest_version_id,
            )
            handled_count += 1
            logger.info("Expired abandoned PENDING upload", document_id=str(doc.id), tenant_id=doc.tenant_id)

        await session.flush()
    finally:
        if lock_acquired and redis is not None:
            try:
                await redis.delete(lock_key)
            except Exception:
                pass

    return handled_count


@shared_task(
    name="documents.sweep_abandoned_pending_uploads",
    bind=True,
    ignore_result=True,
)
def sweep_abandoned_pending_uploads_task(self):
    """Celery periodic task reconciling abandoned PENDING presigned uploads."""
    import asyncio

    async def _run():
        from backend.cache.client import disconnect_redis_pool
        try:
            session_factory = get_session_factory()
            async with session_factory() as session:
                count = await sweep_abandoned_pending_uploads(session=session)
                if count > 0:
                    await session.commit()
                    logger.info("Reconciled abandoned PENDING uploads", count=count)
        finally:
            await disconnect_redis_pool()

    return asyncio.run(_run())
