from typing import Any

from pydantic import BaseModel, Field


class GoldenExampleDTO(BaseModel):
    query: str = Field(...)
    expected_answer: str = Field(...)
    expected_document_ids: list[str] = Field(default_factory=list)
    expected_chunk_ids: list[str] = Field(default_factory=list)
    expected_keywords: list[str] = Field(default_factory=list)
    abstention_expected: bool = Field(default=False)
    category: str = Field(default="factual")


class DatasetCreateDTO(BaseModel):
    name: str = Field(...)
    tenant_id: str = Field(...)
    workspace_id: str | None = Field(default=None)
    version: str = Field(default="1.0.0")
    description: str | None = Field(default=None)
    examples: list[GoldenExampleDTO] = Field(...)


class EvaluationResultDTO(BaseModel):
    dataset_id: str = Field(...)
    tenant_id: str = Field(default="")
    workspace_id: str | None = Field(default=None)
    status: str = Field(default="completed")
    is_baseline: bool = Field(default=False)
    dataset_version: str | None = Field(default=None)
    prompt_version: str | None = Field(default=None)
    precision: float = Field(..., ge=0.0, le=1.0)
    recall: float = Field(..., ge=0.0, le=1.0)
    f1_score: float = Field(..., ge=0.0, le=1.0)
    average_reliability_score: float = Field(..., ge=0.0, le=100.0)
    total_examples: int = Field(...)
    metrics: dict[str, float] = Field(default_factory=dict)
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = Field(default=None)
