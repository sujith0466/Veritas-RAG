from collections.abc import Awaitable, Callable
from typing import Any

import structlog

from backend.modules.evaluation.repositories.evaluation_repository import EvaluationRepository
from backend.modules.evaluation.schemas.errors import EvaluationDomainException, EvaluationErrorCode
from backend.modules.evaluation.schemas.evaluation_dto import EvaluationResultDTO
from backend.modules.evaluation.services.batch_evaluator import BatchEvaluator
from backend.modules.evaluation.services.metric_calculator import MetricCalculator
from backend.modules.evaluation.services.regression_comparator import (
    RegressionComparator,
    RegressionComparisonResult,
)
from backend.observability.metrics.prometheus import (
    EVAL_REGRESSION_FAILURES_TOTAL,
    record_eval_run,
)

logger = structlog.get_logger(__name__)

RetrieverFn = Callable[[str, str], Awaitable[list[dict[str, Any]]]]
GeneratorFn = Callable[[str, list[dict[str, Any]]], Awaitable[dict[str, Any]]]
NLIValidatorFn = Callable[[str, list[dict[str, Any]]], Awaitable[dict[str, float]]]


class EvaluationRunner:
    """Executes end-to-end RAG evaluation sequentially with bounded memory usage."""

    def __init__(
        self,
        repository: EvaluationRepository,
        *,
        batch_evaluator: BatchEvaluator | None = None,
        comparator: RegressionComparator | None = None,
        retriever: RetrieverFn | None = None,
        generator: GeneratorFn | None = None,
        nli_validator: NLIValidatorFn | None = None,
    ):
        self.repository = repository
        self.batch_evaluator = batch_evaluator or BatchEvaluator(MetricCalculator())
        self.comparator = comparator or RegressionComparator()
        self.retriever = retriever
        self.generator = generator
        self.nli_validator = nli_validator

    async def run_dataset(
        self,
        dataset_id: str,
        *,
        tenant_id: str,
        suite: str = "tier2_eval",
        prompt_version: str = "v1",
        is_baseline: bool = False,
        max_examples: int = 100,
        config_snapshot: dict[str, Any] | None = None,
    ) -> tuple[EvaluationResultDTO, RegressionComparisonResult | None]:
        """Run evaluation sequentially over dataset examples and persist provenance."""
        dataset = await self.repository.get_dataset(dataset_id)
        if not dataset or dataset.tenant_id != tenant_id:
            raise EvaluationDomainException(
                f"Dataset {dataset_id} not found",
                EvaluationErrorCode.DATASET_NOT_FOUND,
            )

        examples = list(dataset.examples or [])[:max_examples]
        system_outputs: list[dict[str, Any]] = []
        nli_scores: list[float] = []
        nli_contradictions = 0

        for example in examples:
            query = str(example.get("query", ""))
            retrieved_chunks: list[dict[str, Any]] = []
            if self.retriever is not None:
                retrieved_chunks = await self.retriever(query, tenant_id)

            retrieved_doc_ids = [
                str(c.get("document_id", ""))
                for c in retrieved_chunks
                if c.get("document_id") is not None
            ]

            gen_out: dict[str, Any] = {
                "answer": "",
                "reliability_score": 0.0,
                "abstained": len(retrieved_chunks) == 0,
            }
            if self.generator is not None:
                gen_out = await self.generator(query, retrieved_chunks)

            if self.nli_validator is not None and gen_out.get("answer") and retrieved_chunks:
                nli_res = await self.nli_validator(str(gen_out["answer"]), retrieved_chunks)
                nli_scores.append(float(nli_res.get("entailment_ratio", 0.0)))
                if nli_res.get("contradicted", 0.0) > 0:
                    nli_contradictions += 1

            system_outputs.append(
                {
                    "retrieved_document_ids": retrieved_doc_ids,
                    "answer": gen_out.get("answer", ""),
                    "reliability_score": float(gen_out.get("reliability_score", 0.0) or 0.0),
                    "num_chunks": len(retrieved_chunks),
                    "abstained": gen_out.get("abstained"),
                }
            )

        metrics = await self.batch_evaluator.evaluate_batch(examples, system_outputs)
        if nli_scores:
            metrics["nli_entailment_ratio"] = sum(nli_scores) / len(nli_scores)
            metrics["nli_contradiction_rate"] = nli_contradictions / max(1, len(examples))

        float_metrics = {
            k: float(v) for k, v in metrics.items() if isinstance(v, (int, float))
        }
        snapshot = dict(config_snapshot or {})
        snapshot.setdefault("prompt_version", prompt_version)
        snapshot.setdefault("dataset_version", getattr(dataset, "version", "1.0.0"))
        snapshot.setdefault("nli_enabled", self.nli_validator is not None)

        result_dto = EvaluationResultDTO(
            dataset_id=dataset_id,
            tenant_id=tenant_id,
            workspace_id=str(dataset.workspace_id) if dataset.workspace_id else None,
            status="completed",
            is_baseline=is_baseline,
            dataset_version=getattr(dataset, "version", None),
            prompt_version=prompt_version,
            precision=float(metrics["precision"]),
            recall=float(metrics["recall"]),
            f1_score=float(metrics["f1_score"]),
            average_reliability_score=float(metrics["average_reliability_score"]),
            total_examples=int(metrics["total"]),
            metrics=float_metrics,
            config_snapshot=snapshot,
        )
        await self.repository.save_evaluation_run(result_dto)
        record_eval_run(suite=suite, status="completed", metrics=float_metrics)

        comparison: RegressionComparisonResult | None = None
        if not is_baseline:
            baseline = await self.repository.get_baseline_run(dataset_id, tenant_id)
            if baseline and baseline.metrics_json:
                comparison = self.comparator.compare(baseline.metrics_json, float_metrics)
                if not comparison.passed:
                    for fail in comparison.failures:
                        EVAL_REGRESSION_FAILURES_TOTAL.labels(
                            suite=suite, metric=fail.metric
                        ).inc()
                    logger.warning(
                        "e4_regression_detected",
                        dataset_id=dataset_id,
                        failures=[f.metric for f in comparison.failures],
                    )

        return result_dto, comparison
