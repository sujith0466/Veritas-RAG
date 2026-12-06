"""Retrieval Pipeline provider configuration settings."""

from pydantic import Field
from pydantic_settings import BaseSettings


class RetrievalSettings(BaseSettings):
    """Configuration for retrieval providers and reranking models."""

    reranker_model: str = Field(
        default="BAAI/bge-reranker-large", alias="RERANKER_MODEL"
    )
    rerank_candidate_cap: int = Field(
        default=30, ge=1, le=100, alias="RERANK_CANDIDATE_CAP"
    )
    reranker_batch_size: int = Field(
        default=16, ge=1, le=64, alias="RERANKER_BATCH_SIZE"
    )
    reranker_max_length: int = Field(
        default=512, ge=128, le=1024, alias="RERANKER_MAX_LENGTH"
    )
    min_relevance_threshold: float = Field(
        default=0.0, ge=0.0, le=1.0, alias="MIN_RELEVANCE_THRESHOLD"
    )

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }
