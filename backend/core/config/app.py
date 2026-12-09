"""App-level configuration settings."""

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings


class AppSettings(BaseSettings):
    """Core application identity and runtime mode settings."""

    name: str = Field(default="Veritas RAG", alias="APP_NAME")
    version: str = Field(default="1.0.0", alias="APP_VERSION")
    environment: str = Field(
        default="development",
        validation_alias=AliasChoices("APP_ENVIRONMENT", "ENVIRONMENT"),
    )
    debug: bool = Field(default=False, alias="APP_DEBUG")
    secret_key: str = Field(alias="APP_SECRET_KEY")
    frontend_url: str | None = Field(default=None, alias="FRONTEND_URL")

    # QA / Onboarding Default Credentials
    qa_email: str = Field(default="qa@raguard.ai", alias="QA_EMAIL")
    qa_password: str = Field(default="RaguardQA2026!", alias="QA_PASSWORD")

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }

    @property
    def normalized_environment(self) -> str:
        return self.environment.strip().lower()

    @property
    def is_development(self) -> bool:
        return self.normalized_environment in ("development", "dev")

    @property
    def is_testing(self) -> bool:
        return self.normalized_environment in ("testing", "test")

    @property
    def is_staging(self) -> bool:
        return self.normalized_environment == "staging"

    @property
    def is_production(self) -> bool:
        return self.normalized_environment in ("production", "prod")

    @property
    def is_production_like(self) -> bool:
        return self.normalized_environment in ("production", "prod", "staging")


class ServerSettings(BaseSettings):
    """Uvicorn / server runtime configuration."""

    host: str = Field(default="0.0.0.0", alias="SERVER_HOST")
    port: int = Field(default=8000, alias="SERVER_PORT")
    workers: int = Field(default=1, alias="SERVER_WORKERS")
    reload: bool = Field(default=False, alias="SERVER_RELOAD")

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }
