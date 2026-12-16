"""Redis configuration settings."""

from pydantic import Field
from pydantic_settings import BaseSettings


class RedisSettings(BaseSettings):
    """Redis client and Celery broker configuration."""

    host: str = Field(default="localhost", alias="REDIS_HOST")
    port: int = Field(default=6379, alias="REDIS_PORT")
    password: str = Field(default="", alias="REDIS_PASSWORD")
    db: int = Field(default=0, alias="REDIS_DB")
    max_connections: int = Field(default=100, alias="REDIS_MAX_CONNECTIONS")
    socket_timeout: int = Field(default=5, alias="REDIS_SOCKET_TIMEOUT")
    retry_attempts: int = Field(default=3, alias="REDIS_RETRY_ATTEMPTS")
    retry_backoff_max: int = Field(default=10, alias="REDIS_RETRY_BACKOFF_MAX")

    url_override: str | None = Field(default=None, alias="REDIS_URL")

    # Celery-specific
    celery_broker_url: str = Field(
        default="redis://localhost:6379/1", alias="CELERY_BROKER_URL"
    )
    celery_result_backend: str = Field(
        default="redis://localhost:6379/2", alias="CELERY_RESULT_BACKEND"
    )

    # Test Redis
    test_db: int = Field(default=15, alias="TEST_REDIS_DB")

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }

    @property
    def url(self) -> str:
        """Build Redis URL from components or use override."""
        if self.url_override:
            return self.url_override
        auth = f":{self.password}@" if self.password else ""
        return f"redis://{auth}{self.host}:{self.port}/{self.db}"

    @property
    def redis_url(self) -> str:
        """Backward-compatible alias for url property."""
        return self.url

    @property
    def test_url(self) -> str:
        if self.url_override:
            return self.url_override
        auth = f":{self.password}@" if self.password else ""
        return f"redis://{auth}{self.host}:{self.port}/{self.test_db}"
