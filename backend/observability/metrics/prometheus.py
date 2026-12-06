"""Prometheus metrics registry and production instrumentation definitions.

Exposes exact counters, histograms, and gauges for HTTP requests, AI pipeline
stages, self-correction interventions, confidence scores, and reliability distributions.
"""

from typing import Any

import structlog

try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        REGISTRY,
        Counter,
        Gauge,
        Histogram,
        generate_latest,
    )

    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"
    REGISTRY = None

    class _MockMetric:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def labels(self, *args: Any, **kwargs: Any) -> "_MockMetric":  # noqa: ARG002
            return self

        def inc(self, amount: float = 1.0) -> None:
            pass

        def dec(self, amount: float = 1.0) -> None:
            pass

        def set(self, value: float) -> None:
            pass

        def observe(self, amount: float) -> None:
            pass

    Counter = _MockMetric  # type: ignore
    Gauge = _MockMetric  # type: ignore
    Histogram = _MockMetric  # type: ignore

    def generate_latest(registry: Any = None) -> bytes:
        return b"# Prometheus metrics disabled (prometheus_client not installed)\n"


logger = structlog.get_logger(__name__)

# ── 1. HTTP Request Metrics ───────────────────────────────────────────────────

HTTP_REQUESTS_TOTAL = Counter(
    "raguard_http_requests_total",
    "Total HTTP requests handled across all API endpoints.",
    ["method", "endpoint", "status_code"],
)

HTTP_REQUESTS_ACTIVE = Gauge(
    "raguard_http_requests_active",
    "Currently active HTTP requests being processed.",
    ["method", "endpoint"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "raguard_http_request_duration_seconds",
    "HTTP request latency distribution in seconds.",
    ["method", "endpoint"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

# ── 2. Query & Pipeline Metrics ───────────────────────────────────────────────

QUERIES_PROCESSED_TOTAL = Counter(
    "raguard_queries_processed_total",
    "Total AI queries executed through the pipeline.",
    ["outcome"],
)

PIPELINE_STAGE_DURATION_SECONDS = Histogram(
    "raguard_pipeline_stage_duration_seconds",
    "Duration of individual pipeline stages in seconds.",
    ["stage"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 3.0],
)

ERRORS_TOTAL = Counter(
    "raguard_errors_total",
    "Total domain and system errors triggered across all modules.",
    ["error_code", "stage"],
)

RETRIEVAL_VALIDATION_ERRORS_TOTAL = Counter(
    "raguard_retrieval_validation_errors_total",
    "Total failures encountered during authoritative candidate validation against database state.",
    ["stage"],
)

RATE_LIMIT_REDIS_FAILURES_TOTAL = Counter(
    "rate_limit_redis_failures_total",
    "Total Redis failures encountered by rate limiters.",
    ["action", "domain", "policy"],
)

# ── 3. AI Reliability, Self-Correction & Reflection Metrics ───────────────────

SELF_CORRECTION_RETRIES_TOTAL = Counter(
    "raguard_self_correction_retries_total",
    "Total self-correction interventions and query rewrite loops triggered.",
    ["strategy", "trigger_reason"],
)

PRE_GEN_CONFIDENCE_SCORE = Histogram(
    "raguard_pre_gen_confidence_score",
    "Distribution of pre-generation grounding confidence scores (0.0 - 1.0).",
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0],
)

POST_GEN_RELIABILITY_SCORE = Histogram(
    "raguard_post_gen_reliability_score",
    "Distribution of final explainable reliability scores (0.0 - 1.0).",
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0],
)

REFLECTION_FAILURES_TOTAL = Counter(
    "raguard_reflection_failures_total",
    "Total post-generation claim entailment failures detected.",
    ["reason"],
)

HALLUCINATION_DETECTIONS_TOTAL = Counter(
    "raguard_hallucination_detections_total",
    "Total ungrounded or conflicting hallucination instances intercepted.",
    ["severity"],
)


# ── 4. SSE Streaming Resilience Metrics (Epic 8) ──────────────────────────────

SSE_ACTIVE_STREAMS = Gauge(
    "raguard_sse_active_streams",
    "Currently active SSE streams.",
)

SSE_REPLAYED_CHUNKS_TOTAL = Counter(
    "raguard_sse_replayed_chunks_total",
    "Total number of SSE chunks replayed from Redis buffer.",
)

SSE_REDIS_BUFFER_HITS_TOTAL = Counter(
    "raguard_sse_redis_buffer_hits_total",
    "Total successful stream resumptions via Redis buffer.",
)

SSE_REDIS_BUFFER_MISSES_TOTAL = Counter(
    "raguard_sse_redis_buffer_misses_total",
    "Total stream resumptions failed due to expired/missing Redis buffer.",
)

SSE_STREAM_DURATION_SECONDS = Histogram(
    "raguard_sse_stream_duration_seconds",
    "Total duration of an SSE stream in seconds.",
    buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0],
)

SSE_CHUNKS_PER_STREAM = Histogram(
    "raguard_sse_chunks_per_stream",
    "Number of chunks yielded per SSE stream.",
    buckets=[10, 50, 100, 250, 500, 1000],
)

SSE_TTFT_SECONDS = Histogram(
    "raguard_sse_ttft_seconds",
    "Time to first token (TTFT) in seconds.",
    buckets=[0.5, 1.0, 2.5, 5.0, 10.0, 15.0],
)

SSE_CANCELLATIONS_TOTAL = Counter(
    "raguard_sse_cancellations_total",
    "Total number of client-initiated stream cancellations.",
)

SSE_RECONNECTS_TOTAL = Counter(
    "raguard_sse_reconnects_total",
    "Total number of stream reconnect attempts (Last-Event-ID provided).",
)

SSE_TIMEOUTS_TOTAL = Counter(
    "raguard_sse_timeouts_total",
    "Total number of timeout events during streaming.",
    ["timeout_type"],
)


# ── 5. AI Policy & Streaming Extraction Metrics (Epic 8 Batch 3) ────────────────

SSE_RELIABILITY_UPDATES_TOTAL = Counter(
    "raguard_sse_reliability_updates_total",
    "Total number of incremental reliability score updates emitted via SSE.",
)

SSE_CITATIONS_EMITTED_TOTAL = Counter(
    "raguard_sse_citations_emitted_total",
    "Total number of citation events streamed progressively via SSE.",
)

POLICY_VIOLATIONS_TOTAL = Counter(
    "raguard_policy_violations_total",
    "Total number of AI policy violations intercepted.",
    ["violation_type"],
)

PII_REDACTIONS_TOTAL = Counter(
    "raguard_pii_redactions_total",
    "Total number of PII instances redacted from prompts before LLM ingress.",
)

BLOCKED_PROMPT_TOTAL = Counter(
    "raguard_blocked_prompt_total",
    "Total number of prompts blocked due to restricted topics.",
    ["topic"],
)

PROMPT_INJECTION_DETECTED_TOTAL = Counter(
    "raguard_prompt_injection_detected_total",
    "Total number of prompt injection or jailbreak attempts detected.",
)

RAG_PROMPT_INJECTIONS_DETECTED_TOTAL = Counter(
    "rag_prompt_injections_detected_total",
    "Total number of prompt injection or jailbreak attempts detected in RAG pipelines.",
)


# ── Helper Recording Functions ────────────────────────────────────────────────


def record_http_request(
    method: str, endpoint: str, status_code: int, duration_seconds: float
) -> None:
    """Record a completed HTTP request metrics."""
    status_str = str(status_code)
    HTTP_REQUESTS_TOTAL.labels(
        method=method, endpoint=endpoint, status_code=status_str
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(method=method, endpoint=endpoint).observe(
        duration_seconds
    )


def record_query_metric(tenant_id: str, outcome: str, duration_seconds: float) -> None:
    """Record an AI query execution metric and total pipeline duration."""
    QUERIES_PROCESSED_TOTAL.labels(outcome=outcome).inc()
    PIPELINE_STAGE_DURATION_SECONDS.labels(stage="total_pipeline").observe(
        duration_seconds
    )


def record_stage_duration(stage: str, duration_seconds: float) -> None:
    """Record latency observation for a specific pipeline stage."""
    PIPELINE_STAGE_DURATION_SECONDS.labels(stage=stage).observe(duration_seconds)


def record_error_metric(error_code: str, stage: str) -> None:
    """Increment the error counter for a given taxonomy code and stage."""
    ERRORS_TOTAL.labels(error_code=error_code, stage=stage).inc()


def record_retry_metric(strategy: str, trigger_reason: str) -> None:
    """Record a self-correction retry trigger."""
    SELF_CORRECTION_RETRIES_TOTAL.labels(
        strategy=strategy, trigger_reason=trigger_reason
    ).inc()


def record_confidence_metric(score: float) -> None:
    """Observe a pre-generation confidence score."""
    PRE_GEN_CONFIDENCE_SCORE.observe(max(0.0, min(1.0, score)))


def record_reliability_metric(score: float) -> None:
    """Observe a post-generation reliability score."""
    POST_GEN_RELIABILITY_SCORE.observe(max(0.0, min(1.0, score)))


def record_reflection_metric(
    failed: bool, hallucination_detected: bool, reason: str = "unsupported_claim"
) -> None:
    """Record reflection entailment outcomes and hallucination detections."""
    if failed:
        REFLECTION_FAILURES_TOTAL.labels(reason=reason).inc()
    if hallucination_detected:
        HALLUCINATION_DETECTIONS_TOTAL.labels(severity="high").inc()


def record_sse_reliability_update() -> None:
    SSE_RELIABILITY_UPDATES_TOTAL.inc()


def record_sse_citation_emitted() -> None:
    SSE_CITATIONS_EMITTED_TOTAL.inc()


def record_policy_violation(violation_type: str) -> None:
    POLICY_VIOLATIONS_TOTAL.labels(violation_type=violation_type).inc()


def record_pii_redaction() -> None:
    PII_REDACTIONS_TOTAL.inc()


def record_blocked_prompt(topic: str) -> None:
    BLOCKED_PROMPT_TOTAL.labels(topic=topic).inc()


def record_prompt_injection() -> None:
    PROMPT_INJECTION_DETECTED_TOTAL.inc()
    RAG_PROMPT_INJECTIONS_DETECTED_TOTAL.inc()


# ── 8. Workspace Lifecycle & Retention Metrics ───────────────────────────────

WORKSPACES_SOFT_DELETED_TOTAL = Counter(
    "raguard_workspaces_soft_deleted_total",
    "Total workspaces soft deleted.",
)

WORKSPACES_RESTORED_TOTAL = Counter(
    "raguard_workspaces_restored_total",
    "Total workspaces restored from soft deletion.",
)

WORKSPACES_HARD_DELETED_TOTAL = Counter(
    "raguard_workspaces_hard_deleted_total",
    "Total workspaces permanently hard deleted.",
)

WORKSPACE_CLEANUP_FAILURES_TOTAL = Counter(
    "raguard_workspace_cleanup_failures_total",
    "Total cleanup failure incidents encountered during workspace purge.",
    ["stage"],
)

WORKSPACE_RETENTION_WORKER_DURATION_SECONDS = Histogram(
    "raguard_workspace_retention_worker_duration_seconds",
    "Time taken in seconds to run workspace retention cleanup batch.",
)


def record_workspace_soft_deleted() -> None:
    WORKSPACES_SOFT_DELETED_TOTAL.inc()


def record_workspace_restored() -> None:
    WORKSPACES_RESTORED_TOTAL.inc()


def record_workspace_hard_deleted() -> None:
    WORKSPACES_HARD_DELETED_TOTAL.inc()


def record_workspace_cleanup_failure(stage: str) -> None:
    WORKSPACE_CLEANUP_FAILURES_TOTAL.labels(stage=stage).inc()


def record_retention_worker_duration(duration_seconds: float) -> None:
    WORKSPACE_RETENTION_WORKER_DURATION_SECONDS.observe(duration_seconds)


# ── 9. Feature Flag Metrics ──────────────────────────────────────────────────

FEATURE_FLAG_EVALUATIONS_TOTAL = Counter(
    "raguard_feature_flag_evaluations_total",
    "Total feature flag evaluations executed.",
    ["flag_key", "result", "reason"],
)

FEATURE_FLAG_CACHE_HITS_TOTAL = Counter(
    "raguard_feature_flag_cache_hits_total",
    "Total feature flag cache hits by tier.",
    ["tier"],
)

FEATURE_FLAG_CACHE_MISSES_TOTAL = Counter(
    "raguard_feature_flag_cache_misses_total",
    "Total feature flag cache misses by tier.",
    ["tier"],
)

FEATURE_FLAG_EVALUATION_DURATION_SECONDS = Histogram(
    "raguard_feature_flag_evaluation_duration_seconds",
    "Time taken to evaluate a feature flag in seconds.",
    ["tier"],
)

FEATURE_FLAG_KILLSWITCHES_ACTIVE = Gauge(
    "raguard_feature_flag_killswitches_active",
    "Current count of active emergency killswitches.",
)


def record_feature_flag_evaluation(flag_key: str, result: str, reason: str) -> None:
    FEATURE_FLAG_EVALUATIONS_TOTAL.labels(
        flag_key=flag_key, result=result, reason=reason
    ).inc()


def record_feature_flag_cache_hit(tier: str) -> None:
    FEATURE_FLAG_CACHE_HITS_TOTAL.labels(tier=tier).inc()


def record_feature_flag_cache_miss(tier: str) -> None:
    FEATURE_FLAG_CACHE_MISSES_TOTAL.labels(tier=tier).inc()


def record_feature_flag_duration(tier: str, duration_seconds: float) -> None:
    FEATURE_FLAG_EVALUATION_DURATION_SECONDS.labels(tier=tier).observe(duration_seconds)


def set_active_killswitches_count(count: int) -> None:
    FEATURE_FLAG_KILLSWITCHES_ACTIVE.set(count)


# ── 10. Redis Cache Metrics (Reconciliation) ──────────────────────────────────

REDIS_HITS_TOTAL = Counter(
    "raguard_redis_hits_total",
    "Total Redis cache hits.",
)

REDIS_MISSES_TOTAL = Counter(
    "raguard_redis_misses_total",
    "Total Redis cache misses.",
)

REDIS_RETRIES_TOTAL = Counter(
    "raguard_redis_retries_total",
    "Total Redis command or connection retry attempts.",
)

REDIS_RECONNECTS_TOTAL = Counter(
    "raguard_redis_reconnects_total",
    "Total Redis connection pool reconnect events.",
)


def record_redis_hit() -> None:
    REDIS_HITS_TOTAL.inc()


def record_redis_miss() -> None:
    REDIS_MISSES_TOTAL.inc()


def record_redis_retry() -> None:
    REDIS_RETRIES_TOTAL.inc()


def record_redis_reconnect() -> None:
    REDIS_RECONNECTS_TOTAL.inc()


# ── 11. Qdrant Vector DB Metrics (Reconciliation) ─────────────────────────────

QDRANT_SEARCHES_TOTAL = Counter(
    "raguard_qdrant_searches_total",
    "Total Qdrant vector search operations executed.",
)

QDRANT_SEARCH_DURATION_SECONDS = Histogram(
    "raguard_qdrant_search_duration_seconds",
    "Qdrant vector search latency in seconds.",
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5],
)

QDRANT_UPSERTS_TOTAL = Counter(
    "raguard_qdrant_upserts_total",
    "Total Qdrant batch upsert operations executed.",
)

QDRANT_UPSERT_DURATION_SECONDS = Histogram(
    "raguard_qdrant_upsert_duration_seconds",
    "Qdrant batch upsert latency in seconds.",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)

QDRANT_ERRORS_TOTAL = Counter(
    "raguard_qdrant_errors_total",
    "Total Qdrant errors encountered.",
    ["operation"],
)


def record_qdrant_search(duration_seconds: float) -> None:
    QDRANT_SEARCHES_TOTAL.inc()
    QDRANT_SEARCH_DURATION_SECONDS.observe(duration_seconds)


def record_qdrant_upsert(duration_seconds: float) -> None:
    QDRANT_UPSERTS_TOTAL.inc()
    QDRANT_UPSERT_DURATION_SECONDS.observe(duration_seconds)


def record_qdrant_error(operation: str = "general") -> None:
    QDRANT_ERRORS_TOTAL.labels(operation=operation).inc()


# ── 12. Object Storage (MinIO) Metrics (Reconciliation) ───────────────────────

STORAGE_UPLOADS_TOTAL = Counter(
    "raguard_storage_uploads_total",
    "Total storage upload operations.",
)

STORAGE_DOWNLOADS_TOTAL = Counter(
    "raguard_storage_downloads_total",
    "Total storage download operations.",
)

STORAGE_DELETES_TOTAL = Counter(
    "raguard_storage_deletes_total",
    "Total storage delete operations.",
)

STORAGE_BYTES_UPLOADED_TOTAL = Counter(
    "raguard_storage_bytes_uploaded_total",
    "Total bytes uploaded to object storage.",
)

STORAGE_BYTES_DOWNLOADED_TOTAL = Counter(
    "raguard_storage_bytes_downloaded_total",
    "Total bytes downloaded from object storage.",
)

STORAGE_UPLOAD_DURATION_SECONDS = Histogram(
    "raguard_storage_upload_duration_seconds",
    "Storage upload duration in seconds.",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

STORAGE_DOWNLOAD_DURATION_SECONDS = Histogram(
    "raguard_storage_download_duration_seconds",
    "Storage download duration in seconds.",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

STORAGE_FAILURES_TOTAL = Counter(
    "raguard_storage_failures_total",
    "Total storage operation failures.",
    ["operation"],
)


def record_storage_upload(bytes_count: int, duration_seconds: float) -> None:
    STORAGE_UPLOADS_TOTAL.inc()
    STORAGE_BYTES_UPLOADED_TOTAL.inc(bytes_count)
    STORAGE_UPLOAD_DURATION_SECONDS.observe(duration_seconds)


def record_storage_download(bytes_count: int, duration_seconds: float) -> None:
    STORAGE_DOWNLOADS_TOTAL.inc()
    STORAGE_BYTES_DOWNLOADED_TOTAL.inc(bytes_count)
    STORAGE_DOWNLOAD_DURATION_SECONDS.observe(duration_seconds)


def record_storage_delete() -> None:
    STORAGE_DELETES_TOTAL.inc()


def record_storage_failure(operation: str = "general") -> None:
    STORAGE_FAILURES_TOTAL.labels(operation=operation).inc()


# ── 13. Token Accounting Metrics ──────────────────────────────────────────────

TOKENS_CONSUMED_TOTAL = Counter(
    "raguard_tokens_consumed_total",
    "Total LLM tokens consumed across models.",
    ["model", "type"],
)


def record_tokens_consumed(model: str, token_type: str, count: int) -> None:
    TOKENS_CONSUMED_TOTAL.labels(model=model, type=token_type).inc(count)


# ── 14. Celery Worker Metrics ─────────────────────────────────────────────────

CELERY_TASKS_TOTAL = Counter(
    "raguard_celery_tasks_total",
    "Total Celery background tasks processed.",
    ["task_name", "status"],
)

CELERY_TASK_DURATION_SECONDS = Histogram(
    "raguard_celery_task_duration_seconds",
    "Celery background task duration in seconds.",
    ["task_name"],
    buckets=[0.1, 0.5, 1.0, 5.0, 15.0, 30.0, 60.0, 120.0, 300.0],
)


def record_celery_task(task_name: str, status: str, duration_seconds: float | None = None) -> None:
    CELERY_TASKS_TOTAL.labels(task_name=task_name, status=status).inc()
    if duration_seconds is not None:
        CELERY_TASK_DURATION_SECONDS.labels(task_name=task_name).observe(duration_seconds)


# ── 15. Database & Redis Latency Metrics ──────────────────────────────────────

DB_QUERY_DURATION_SECONDS = Histogram(
    "raguard_db_query_duration_seconds",
    "PostgreSQL query execution duration in seconds.",
    ["operation"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)

REDIS_COMMAND_DURATION_SECONDS = Histogram(
    "raguard_redis_command_duration_seconds",
    "Redis command execution duration in seconds.",
    ["command"],
    buckets=[0.0005, 0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.5],
)


def record_db_query_duration(operation: str, duration_seconds: float) -> None:
    DB_QUERY_DURATION_SECONDS.labels(operation=operation).observe(duration_seconds)


def record_redis_command_duration(command: str, duration_seconds: float) -> None:
    REDIS_COMMAND_DURATION_SECONDS.labels(command=command).observe(duration_seconds)


# ── 16. Enterprise-4 RAG Evaluation & Regression Metrics ──────────────────────

EVAL_RUNS_TOTAL = Counter(
    "raguard_eval_runs_total",
    "Total RAG evaluation runs executed.",
    ["status", "suite"],
)

EVAL_METRIC_SCORE = Gauge(
    "raguard_eval_metric_score",
    "Latest RAG evaluation metric score by metric name and suite.",
    ["metric", "suite"],
)

EVAL_REGRESSION_FAILURES_TOTAL = Counter(
    "raguard_eval_regression_failures_total",
    "Total RAG evaluation regression gate failures.",
    ["suite", "metric"],
)


def record_eval_run(suite: str, status: str, metrics: dict[str, float] | None = None) -> None:
    """Record evaluation run outcome and bounded metric gauges."""
    EVAL_RUNS_TOTAL.labels(status=status, suite=suite).inc()
    if metrics:
        for metric_name, val in metrics.items():
            if isinstance(val, (int, float)):
                EVAL_METRIC_SCORE.labels(metric=metric_name, suite=suite).set(float(val))


def get_metrics_output() -> bytes:
    """Return the raw Prometheus text-format metrics buffer."""
    return generate_latest(REGISTRY)


def get_metrics_content_type() -> str:
    """Return the standard Prometheus MIME content type."""
    return str(CONTENT_TYPE_LATEST)

