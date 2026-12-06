from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.dependencies.auth import UserContext, require_role
from backend.core.dependencies.database import get_db
from backend.core.dependencies.workspace import (
    get_workspace_member_or_raise,
    require_workspace_admin_or_owner,
)
from backend.core.permissions.rbac import Role
from backend.modules.evaluation.repositories.evaluation_repository import EvaluationRepository
from backend.modules.evaluation.schemas.errors import EvaluationDomainException
from backend.modules.evaluation.schemas.evaluation_dto import DatasetCreateDTO, EvaluationResultDTO
from backend.modules.evaluation.services.batch_evaluator import BatchEvaluator
from backend.modules.evaluation.services.continuous_learning import ContinuousLearningEngine
from backend.modules.evaluation.services.dataset_manager import GoldenDatasetManager
from backend.modules.evaluation.services.metric_calculator import MetricCalculator
from backend.modules.retrieval.api.dependencies import resolve_tenant

router = APIRouter(prefix="/evaluation/v1", tags=["Evaluation"])


class EvaluationRequestDTO(BaseModel):
    dataset_id: str
    system_outputs: list[dict]
    prompt_version: str | None = Field(default=None)
    is_baseline: bool = Field(default=False)


async def _authorize_evaluation_access(
    tenant_id: str,
    current_user: UserContext,
    db: AsyncSession,
    *,
    admin_only: bool = False,
) -> None:
    """Enforce Enterprise-1 workspace membership and canonical RBAC (OWNER/ADMIN/MEMBER)."""
    user_role = (
        Role.from_str(current_user.role)
        if isinstance(current_user.role, str)
        else current_user.role
    )
    if user_role != Role.PLATFORM_ADMIN:
        try:
            ws_uuid = UUID(str(tenant_id))
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Invalid workspace context.",
            )
        if admin_only:
            await require_workspace_admin_or_owner(ws_uuid, current_user, db)
        else:
            await get_workspace_member_or_raise(ws_uuid, current_user, db)


def get_learning_engine(
    session: AsyncSession = Depends(get_db),
) -> ContinuousLearningEngine:
    repo = EvaluationRepository(session)
    dataset_manager = GoldenDatasetManager(repo)
    metric_calc = MetricCalculator()
    batch_evaluator = BatchEvaluator(metric_calc)
    return ContinuousLearningEngine(repo, dataset_manager, batch_evaluator)


def get_dataset_manager(
    session: AsyncSession = Depends(get_db),
) -> GoldenDatasetManager:
    repo = EvaluationRepository(session)
    return GoldenDatasetManager(repo)


@router.post("/datasets", response_model=str)
async def create_dataset(
    request: DatasetCreateDTO,
    tenant_id: str = Depends(resolve_tenant),
    current_user: UserContext = Depends(require_role(Role.MEMBER)),
    db: AsyncSession = Depends(get_db),
    manager: GoldenDatasetManager = Depends(get_dataset_manager),
):
    await _authorize_evaluation_access(tenant_id, current_user, db, admin_only=True)
    if request.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Cross-tenant dataset creation is prohibited.",
        )
    try:
        return await manager.create_dataset(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/run", response_model=EvaluationResultDTO)
async def run_evaluation(
    request: EvaluationRequestDTO,
    tenant_id: str = Depends(resolve_tenant),
    current_user: UserContext = Depends(require_role(Role.MEMBER)),
    db: AsyncSession = Depends(get_db),
    engine: ContinuousLearningEngine = Depends(get_learning_engine),
):
    await _authorize_evaluation_access(tenant_id, current_user, db, admin_only=True)
    try:
        return await engine.run_evaluation(
            request.dataset_id,
            request.system_outputs,
            tenant_id=tenant_id,
            prompt_version=request.prompt_version,
            is_baseline=request.is_baseline,
        )
    except EvaluationDomainException as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/runs", response_model=list[EvaluationResultDTO])
async def list_evaluation_runs(
    dataset_id: str | None = None,
    limit: int = 50,
    tenant_id: str = Depends(resolve_tenant),
    current_user: UserContext = Depends(require_role(Role.MEMBER)),
    db: AsyncSession = Depends(get_db),
):
    await _authorize_evaluation_access(tenant_id, current_user, db, admin_only=False)
    repo = EvaluationRepository(db)
    runs = await repo.list_runs(tenant_id=tenant_id, dataset_id=dataset_id, limit=min(limit, 100))
    return [
        EvaluationResultDTO(
            dataset_id=str(r.dataset_id),
            tenant_id=r.tenant_id,
            workspace_id=str(r.workspace_id) if r.workspace_id else None,
            status=r.status,
            is_baseline=r.is_baseline,
            dataset_version=r.dataset_version,
            prompt_version=r.prompt_version,
            precision=r.precision,
            recall=r.recall,
            f1_score=r.f1_score,
            average_reliability_score=r.average_reliability_score,
            total_examples=r.total_examples,
            metrics=r.metrics_json or {},
            config_snapshot=r.config_snapshot_json or {},
            error_message=r.error_message,
        )
        for r in runs
    ]
