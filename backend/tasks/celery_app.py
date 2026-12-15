"""Celery application factory for Veritas RAG.

Configures the Celery app with Redis as broker and result backend.
No tasks are registered in Milestone 1 — this is broker configuration only.

Task queues (reserved for future milestones):
- default         : General-purpose tasks
- ingestion       : Document ingestion and embedding pipeline
- evaluation      : Golden-set evaluation runs
- health          : Knowledge health scheduled scans
- ai              : LLM calls that benefit from dedicated worker pools
"""

import os
import ssl

from celery import Celery

from backend.core.config import get_settings


def create_celery_app() -> Celery:
    """Create and configure the Celery application instance."""
    settings = get_settings()

    app = Celery(
        "raguard",
        broker=settings.redis.celery_broker_url,
        backend=settings.redis.celery_result_backend,
        include=[
            "backend.document.workers.ingestion",
            "backend.document.workers.processing_job_worker",
            "backend.document.workers.metadata_sync",
            "backend.modules.chunking.workers.tasks",
            "backend.modules.embedding.workers.tasks",
            "backend.modules.vector.workers.tasks",
            "backend.modules.retrieval.workers.tasks",
            "backend.modules.knowledge_health.workers.tasks",
            "backend.modules.reliability.workers.tasks",
            "backend.tasks.folders",
            "backend.tasks.emails",
            "backend.tasks.webhooks",
            "backend.tasks.quota",
            "backend.modules.analytics.workers.quota_alerts",
            "backend.tasks.retention",
            "backend.document.workers.archive",
            "backend.document.workers.watchdog_worker",
            "backend.tasks.join_code_notifications",
            "backend.tasks.ownership_transfers",
            "backend.tasks.dns_verification",
            "backend.tasks.idp_health",
            "backend.tasks.evaluation",
            "backend.tasks.dlq_recovery",
        ],
    )

    ssl_options: dict[str, object] = {}
    if settings.redis.celery_broker_url.startswith("rediss://"):
        ssl_options["broker_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    if settings.redis.celery_result_backend.startswith("rediss://"):
        ssl_options["redis_backend_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}

    app.conf.update(
        **ssl_options,
        # Serialisation
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        # Timezone
        timezone="UTC",
        enable_utc=True,
        # Task behaviour
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"visibility_timeout": 7800},
        # Result expiry: 24 hours
        result_expires=86_400,
        # Rate limiting (unset globally to avoid throttling internal pipeline stages)
        task_default_rate_limit=None,
        task_default_queue="default",
        # Worker performance and limits (PERF-003 / SCALE-006)
        worker_prefetch_multiplier=1,
        worker_max_tasks_per_child=int(os.getenv("CELERY_MAX_TASKS_PER_CHILD", "100")),
        task_soft_time_limit=300,
        task_time_limit=360,
        task_routes={
            "folders.cascade_soft_delete_subtree": {"queue": "high"},
            "folders.cascade_restore_subtree": {"queue": "medium"},
            "folders.cascade_move_subtree": {"queue": "folders.critical"},
            "folders.hard_delete_folder_subtree": {"queue": "folders.purge"},
            "jobs.process_high": {"queue": "jobs.high"},
            "jobs.process_default": {"queue": "jobs.default"},
            "document.sync_document_metadata_to_vectors_job": {"queue": "indexing"},
            "backend.tasks.retention.*": {"queue": "retention"},
            "backend.tasks.evaluation.*": {"queue": "evaluation"},
        },
        task_queues={
            "high": {"exchange": "high", "routing_key": "high"},
            "medium": {"exchange": "medium", "routing_key": "medium"},
            "folders.critical": {"exchange": "folders.critical", "routing_key": "folders.critical"},
            "folders.purge": {"exchange": "folders.purge", "routing_key": "folders.purge"},
            "default": {"exchange": "default", "routing_key": "default"},
            "ingestion": {"exchange": "ingestion", "routing_key": "ingestion"},
            "indexing": {"exchange": "indexing", "routing_key": "indexing"},
            "embeddings": {"exchange": "embeddings", "routing_key": "embeddings"},
            "retrieval": {"exchange": "retrieval", "routing_key": "retrieval"},
            "evaluation": {"exchange": "evaluation", "routing_key": "evaluation"},
            "health": {"exchange": "health", "routing_key": "health"},
            "ai": {"exchange": "ai", "routing_key": "ai"},
            "jobs.high": {"exchange": "jobs.high", "routing_key": "jobs.high"},
            "jobs.default": {"exchange": "jobs.default", "routing_key": "jobs.default"},
            "jobs.dlq": {"exchange": "jobs.dlq", "routing_key": "jobs.dlq"},
            "webhooks": {"exchange": "webhooks", "routing_key": "webhooks"},
            "retention": {"exchange": "retention", "routing_key": "retention"},
        },
        # Beat schedule (Celery periodic tasks — Phase 3+)
        beat_schedule={
            "folder-retention-purge": {
                "task": "folders.run_retention_cron",
                "schedule": 21600.0, # Every 6 hours
            },
            "job-stale-monitor": {
                "task": "jobs.requeue_stale_jobs",
                "schedule": 300.0, # Every 5 minutes
            },
            "document-pipeline-watchdog": {
                "task": "documents.sweep_stale_pipeline_documents",
                "schedule": 300.0, # Every 5 minutes
                "options": {"queue": "default"},
            },
            "workspace-staleness-evaluator": {
                "task": "backend.modules.knowledge_health.workers.tasks.evaluate_all_workspaces_staleness",
                "schedule": 86400.0, # Every 24 hours
            },
            "workspace-quota-evaluator": {
                "task": "backend.modules.analytics.workers.quota_alerts.check_quota_threshold_alerts_task",
                "schedule": 43200.0, # Every 12 hours
            },
            "doc-retention-sweep": {
                "task": "backend.tasks.retention.run_document_retention_sweep_task",
                "schedule": 86400.0, # Every 24 hours
                "options": {"queue": "retention"},
            },
            "chat-retention-sweep": {
                "task": "backend.tasks.retention.run_chat_retention_sweep_task",
                "schedule": 86400.0, # Every 24 hours
                "options": {"queue": "retention"},
            },
            "reconcile-superseded-vectors": {
                "task": "backend.modules.vector.workers.tasks.reconcile_superseded_vectors_task",
                "schedule": 3600.0, # Every 1 hour
                "options": {"queue": "indexing"},
            },
            "join-code-expiration-evaluator": {
                "task": "join_codes.evaluate_expirations",
                "schedule": 900.0, # Every 15 minutes
                "options": {"queue": "default"},
            },
            "notification-outbox-dispatcher": {
                "task": "join_codes.dispatch_outbox",
                "schedule": 60.0, # Every 1 minute
                "options": {"queue": "default"},
            },
            "sweep-expired-ownership-transfers": {
                "task": "backend.tasks.ownership_transfers.sweep_expired_ownership_transfers",
                "schedule": 900.0, # Every 15 minutes
                "options": {"queue": "default"},
            },
            "sweep-unresponsive-former-owners": {
                "task": "backend.tasks.ownership_transfers.sweep_unresponsive_former_owners",
                "schedule": 900.0, # Every 15 minutes
                "options": {"queue": "default"},
            },
            "sweep-automatic-role-fallbacks": {
                "task": "backend.tasks.ownership_transfers.sweep_automatic_role_fallbacks",
                "schedule": 900.0, # Every 15 minutes
                "options": {"queue": "default"},
            },
            "sweep-role-decision-reminders": {
                "task": "backend.tasks.ownership_transfers.sweep_role_decision_reminders",
                "schedule": 3600.0, # Every 1 hour
                "options": {"queue": "default"},
            },
            "redis-dlq-recovery": {
                "task": "backend.tasks.dlq_recovery.recover_redis_dlqs_task",
                "schedule": 900.0, # Every 15 minutes
                "options": {"queue": "default"},
            },
            "abandoned-pending-uploads-sweep": {
                "task": "documents.sweep_abandoned_pending_uploads",
                "schedule": 1800.0, # Every 30 minutes
                "options": {"queue": "default"},
            },
        },
    )

    return app


from celery.signals import before_task_publish, task_postrun, task_prerun, worker_process_init
import structlog

logger = structlog.get_logger(__name__)


_task_start_times: dict[str, float] = {}
_task_otel_tokens: dict[str, object] = {}


@worker_process_init.connect
def init_worker(**kwargs):
    from backend.core.config import get_settings
    from backend.core.logging.config import configure_logging
    from backend.modules.retrieval.events.handlers import register_retrieval_event_handlers
    from backend.observability.tracing.tracer import auto_instrument_clients, init_tracer
    from backend.tasks.listeners import register_pipeline_listeners

    settings = get_settings()
    configure_logging(
        log_level=settings.logging.level,
        log_format=settings.logging.format,
    )
    if settings.observability.tracing_enabled:
        try:
            init_tracer(
                service_name=f"{settings.observability.service_name}-worker",
                otlp_endpoint=settings.observability.otlp_endpoint,
                sample_rate=settings.observability.sample_rate,
            )
            auto_instrument_clients()
        except Exception as trace_exc:
            logger.warning("Worker tracer initialization failed; continuing listener registration", error=str(trace_exc))

    register_pipeline_listeners()
    register_retrieval_event_handlers()


@before_task_publish.connect
def inject_task_trace_context(headers=None, body=None, **kwargs):
    """Inject active W3C trace context and correlation_id into Celery task headers."""
    if headers is not None:
        try:
            ctx_vars = structlog.contextvars.get_contextvars()
            if "correlation_id" in ctx_vars and "correlation_id" not in headers:
                headers["correlation_id"] = str(ctx_vars["correlation_id"])
        except Exception:
            pass
        try:
            from backend.observability.tracing.propagation import inject_trace_context

            inject_trace_context(headers)
        except Exception:
            pass


@task_prerun.connect
def extract_task_trace_context(task_id=None, task=None, *args, **kwargs):
    """Extract W3C trace context, attach OTel span context, bind metadata, and set RLS."""
    import time

    from backend.database.rls import set_rls_context

    if task_id:
        _task_start_times[str(task_id)] = time.perf_counter()

    # Always reset first so retries/worker reuse never inherit stale context
    task_kwargs = kwargs.get("kwargs") or {}
    tenant_val = (
        task_kwargs.get("tenant_id")
        or task_kwargs.get("tenant_id_str")
        or task_kwargs.get("workspace_id")
    )
    set_rls_context(tenant_id=str(tenant_val) if tenant_val else "")

    if task and hasattr(task, "request") and task.request:
        headers = getattr(task.request, "headers", None) or {}
        try:
            from opentelemetry import context as otel_context

            from backend.observability.tracing.propagation import extract_trace_context

            ctx = extract_trace_context(headers)
            if ctx is not None and task_id:
                _task_otel_tokens[str(task_id)] = otel_context.attach(ctx)
        except Exception:
            pass
        correlation_id = headers.get("correlation_id") or task_id or "unknown"
        structlog.contextvars.bind_contextvars(
            celery_task_id=str(task_id),
            correlation_id=str(correlation_id),
        )


@task_postrun.connect
def cleanup_task_trace_context(task_id=None, task=None, state=None, **kwargs):
    """Record Celery task metrics, detach OTel context, and clear structlog/RLS contextvars."""
    import time

    from backend.database.rls import clear_rls_context

    tid = str(task_id) if task_id else None
    if tid:
        start_ts = _task_start_times.pop(tid, None)
        if start_ts is not None:
            try:
                from backend.observability.metrics.prometheus import record_celery_task

                task_name = getattr(task, "name", None) or "unknown"
                status = (str(state).lower() if state else "success")
                record_celery_task(task_name, status, max(0.0, time.perf_counter() - start_ts))
            except Exception:
                pass

        token = _task_otel_tokens.pop(tid, None)
        if token is not None:
            try:
                from opentelemetry import context as otel_context

                otel_context.detach(token)
            except Exception:
                pass

    clear_rls_context()
    structlog.contextvars.clear_contextvars()


# Application-level singleton
celery_app: Celery = create_celery_app()
