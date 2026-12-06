from backend.modules.evaluation.repositories.evaluation_repository import EvaluationRepository
from backend.modules.evaluation.schemas.errors import EvaluationDomainException, EvaluationErrorCode
from backend.modules.evaluation.schemas.evaluation_dto import EvaluationResultDTO
from backend.modules.evaluation.services.batch_evaluator import BatchEvaluator
from backend.modules.evaluation.services.dataset_manager import GoldenDatasetManager


class ContinuousLearningEngine:
    def __init__(
        self,
        repository: EvaluationRepository,
        dataset_manager: GoldenDatasetManager,
        batch_evaluator: BatchEvaluator,
    ):
        self.repository = repository
        self.dataset_manager = dataset_manager
        self.batch_evaluator = batch_evaluator

    async def run_evaluation(
        self,
        dataset_id: str,
        system_outputs: list[dict],
        *,
        tenant_id: str | None = None,
        prompt_version: str | None = None,
        is_baseline: bool = False,
        config_snapshot: dict | None = None,
    ) -> EvaluationResultDTO:
        """
        Orchestrates an evaluation run on a dataset using pre-computed system outputs.
        """
        dataset = await self.repository.get_dataset(dataset_id)
        if not dataset:
            raise EvaluationDomainException(
                f"Dataset {dataset_id} not found", EvaluationErrorCode.DATASET_NOT_FOUND
            )
        if tenant_id and dataset.tenant_id != tenant_id:
            raise EvaluationDomainException(
                f"Dataset {dataset_id} not found", EvaluationErrorCode.DATASET_NOT_FOUND
            )

        examples = dataset.examples
        metrics = await self.batch_evaluator.evaluate_batch(examples, system_outputs)

        result = EvaluationResultDTO(
            dataset_id=dataset_id,
            tenant_id=dataset.tenant_id,
            workspace_id=str(dataset.workspace_id) if dataset.workspace_id else None,
            status="completed",
            is_baseline=is_baseline,
            dataset_version=getattr(dataset, "version", None),
            prompt_version=prompt_version,
            precision=metrics["precision"],
            recall=metrics["recall"],
            f1_score=metrics["f1_score"],
            average_reliability_score=metrics["average_reliability_score"],
            total_examples=metrics["total"],
            metrics={
                k: float(v)
                for k, v in metrics.items()
                if isinstance(v, (int, float))
            },
            config_snapshot=config_snapshot or {},
        )

        await self.repository.save_evaluation_run(result)

        return result
