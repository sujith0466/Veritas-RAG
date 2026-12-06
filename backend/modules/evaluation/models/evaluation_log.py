from datetime import UTC, datetime
import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Integer, String
from sqlalchemy.dialects.postgresql import UUID

from backend.database.base import Base


class GoldenDatasetORM(Base):
    __tablename__ = "golden_datasets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(64), nullable=False, index=True)
    workspace_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    name = Column(String(128), nullable=False)
    version = Column(String(64), nullable=False, default="1.0.0")
    description = Column(String(512), nullable=True)
    examples = Column(JSON, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class EvaluationRunORM(Base):
    __tablename__ = "evaluation_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(64), nullable=False, index=True)
    workspace_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    dataset_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="completed")
    is_baseline = Column(Boolean, nullable=False, default=False)
    dataset_version = Column(String(64), nullable=True)
    prompt_version = Column(String(64), nullable=True)
    precision = Column(Float, nullable=False)
    recall = Column(Float, nullable=False)
    f1_score = Column(Float, nullable=False)
    average_reliability_score = Column(Float, nullable=False)
    total_examples = Column(Integer, nullable=False)
    metrics_json = Column(JSON, nullable=True)
    config_snapshot_json = Column(JSON, nullable=True)
    error_message = Column(String(1024), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)
