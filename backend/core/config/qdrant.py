"""Qdrant vector database configuration settings."""

from pydantic import Field
from pydantic_settings import BaseSettings


class QdrantSettings(BaseSettings):
    """Qdrant client configuration."""

    host: str = Field(default="127.0.0.1", alias="QDRANT_HOST")
    port: int = Field(default=6333, alias="QDRANT_PORT")
    grpc_port: int = Field(default=6334, alias="QDRANT_GRPC_PORT")
    url_override: str | None = Field(default=None, alias="QDRANT_URL")
    api_key: str = Field(default="", alias="QDRANT_API_KEY")
    prefer_grpc: bool = Field(default=False, alias="QDRANT_PREFER_GRPC")
    collection_prefix: str = Field(default="raguard", alias="QDRANT_COLLECTION_PREFIX")

    # Telemetry and Resilience
    retry_attempts: int = Field(default=3, alias="QDRANT_RETRY_ATTEMPTS")
    retry_backoff_max: float = Field(default=10.0, alias="QDRANT_RETRY_BACKOFF_MAX")
    timeout: float = Field(default=10.0, alias="QDRANT_TIMEOUT")
    batch_size_limit: int = Field(default=100, alias="QDRANT_BATCH_SIZE_LIMIT")
    use_shared_collection: bool = Field(default=False, alias="USE_SHARED_VECTOR_COLLECTION")
    shared_collection_version: str = Field(default="v1", alias="SHARED_VECTOR_COLLECTION_VERSION")

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }

    def collection_name(
        self,
        tenant_id: str | int,
        *,
        model_name: str | None = None,
        dimension: int | None = None,
    ) -> str:
        """Return tenant-scoped or feature-flagged model-versioned shared Qdrant collection name."""
        if not self.use_shared_collection:
            return f"{self.collection_prefix}_knowledge_{tenant_id}"
        if not model_name or not str(model_name).strip():
            raise ValueError(
                "Shared Qdrant collection naming requires an explicit non-empty model_name."
            )
        if dimension is None or int(dimension) <= 0:
            raise ValueError(
                "Shared Qdrant collection naming requires a positive integer dimension."
            )
        import re

        safe_model = re.sub(r"[^a-z0-9]+", "_", str(model_name).lower()).strip("_")
        if not safe_model:
            raise ValueError(
                f"Invalid embedding model_name for shared collection: {model_name!r}"
            )
        return (
            f"{self.collection_prefix}_shared_{safe_model}_{int(dimension)}"
            f"_{self.shared_collection_version}"
        )
