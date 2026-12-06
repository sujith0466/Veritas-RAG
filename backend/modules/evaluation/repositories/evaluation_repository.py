from datetime import UTC, datetime
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.modules.evaluation.models.evaluation_log import EvaluationRunORM, GoldenDatasetORM
from backend.modules.evaluation.schemas.evaluation_dto import DatasetCreateDTO, EvaluationResultDTO


class EvaluationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_dataset(self, dto: DatasetCreateDTO) -> GoldenDatasetORM:
        ws_uuid = uuid.UUID(dto.workspace_id) if dto.workspace_id else None
        dataset = GoldenDatasetORM(
            tenant_id=dto.tenant_id,
            workspace_id=ws_uuid,
            name=dto.name,
            version=dto.version,
            description=dto.description,
            examples=[e.model_dump(mode="json") for e in dto.examples],
        )
        self.session.add(dataset)
        await self.session.commit()
        await self.session.refresh(dataset)
        return dataset

    async def get_dataset(self, dataset_id: str) -> GoldenDatasetORM | None:
        stmt = select(GoldenDatasetORM).where(
            GoldenDatasetORM.id == uuid.UUID(dataset_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def save_evaluation_run(
        self, result: EvaluationResultDTO
    ) -> EvaluationRunORM:
        ws_uuid = uuid.UUID(result.workspace_id) if result.workspace_id else None
        run = EvaluationRunORM(
            tenant_id=result.tenant_id,
            workspace_id=ws_uuid,
            dataset_id=uuid.UUID(result.dataset_id),
            status=result.status,
            is_baseline=result.is_baseline,
            dataset_version=result.dataset_version,
            prompt_version=result.prompt_version,
            precision=result.precision,
            recall=result.recall,
            f1_score=result.f1_score,
            average_reliability_score=result.average_reliability_score,
            total_examples=result.total_examples,
            metrics_json=result.metrics or None,
            config_snapshot_json=result.config_snapshot or None,
            error_message=result.error_message,
            completed_at=datetime.now(UTC) if result.status in {"completed", "failed"} else None,
        )
        self.session.add(run)
        await self.session.commit()
        await self.session.refresh(run)
        return run

    async def get_baseline_run(
        self, dataset_id: str, tenant_id: str
    ) -> EvaluationRunORM | None:
        stmt = (
            select(EvaluationRunORM)
            .where(
                EvaluationRunORM.dataset_id == uuid.UUID(dataset_id),
                EvaluationRunORM.tenant_id == tenant_id,
                EvaluationRunORM.is_baseline.is_(True),
            )
            .order_by(desc(EvaluationRunORM.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_runs(
        self, tenant_id: str, dataset_id: str | None = None, limit: int = 50
    ) -> list[EvaluationRunORM]:
        stmt = select(EvaluationRunORM).where(EvaluationRunORM.tenant_id == tenant_id)
        if dataset_id:
            stmt = stmt.where(EvaluationRunORM.dataset_id == uuid.UUID(dataset_id))
        stmt = stmt.order_by(desc(EvaluationRunORM.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
