"""Celery background tasks for Enterprise-4 RAG Evaluation."""

import asyncio
from typing import Any

from sqlalchemy import text
import structlog

from backend.database.engine import get_session_factory
from backend.database.rls import rls_context_scope
from backend.modules.evaluation.repositories.evaluation_repository import EvaluationRepository
from backend.modules.evaluation.services.evaluation_runner import EvaluationRunner
from backend.observability.logging.pii_masker import mask_pii
from backend.observability.metrics.prometheus import record_eval_run
from backend.tasks.celery_app import celery_app

logger = structlog.get_logger(__name__)


async def _run_evaluation_job_async(
    dataset_id: str,
    tenant_id: str,
    *,
    prompt_version: str = "v1",
    is_baseline: bool = False,
    max_examples: int = 100,
) -> dict[str, Any]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tid, true)"),
            {"tid": tenant_id},
        )
        repo = EvaluationRepository(session)
        runner = EvaluationRunner(repo)
        result_dto, comparison = await runner.run_dataset(
            dataset_id,
            tenant_id=tenant_id,
            prompt_version=prompt_version,
            is_baseline=is_baseline,
            max_examples=max_examples,
        )
        return {
            "status": result_dto.status,
            "dataset_id": dataset_id,
            "total_examples": result_dto.total_examples,
            "metrics": result_dto.metrics,
            "regression_passed": comparison.passed if comparison is not None else True,
        }


@celery_app.task(
    name="backend.tasks.evaluation.run_evaluation_job",
    queue="evaluation",
    max_retries=2,
    soft_time_limit=600,
    time_limit=660,
)
def run_evaluation_job(
    dataset_id: str,
    tenant_id: str,
    prompt_version: str = "v1",
    is_baseline: bool = False,
    max_examples: int = 100,
) -> dict[str, Any]:
    """Execute a sequential RAG evaluation job on the dedicated evaluation queue."""
    try:
        return asyncio.run(
            _run_evaluation_job_async(
                dataset_id,
                tenant_id,
                prompt_version=prompt_version,
                is_baseline=is_baseline,
                max_examples=max_examples,
            )
        )
    except Exception as exc:
        record_eval_run(suite="tier2_eval", status="failed")
        logger.error(
            "e4_evaluation_job_failed",
            dataset_id=dataset_id,
            error=mask_pii(str(exc)),
        )
        raise
