"""Database configuration settings."""

import os
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings


class DatabaseSettings(BaseSettings):
    """PostgreSQL / SQLAlchemy configuration."""

    url: str = Field(alias="DATABASE_URL")
    alembic_url: str = Field(alias="ALEMBIC_DATABASE_URL")
    use_pgbouncer: bool = Field(default=False, alias="USE_PGBOUNCER")
    pgbouncer_url: str | None = Field(default=None, alias="PGBOUNCER_URL")

    @model_validator(mode="after")
    def default_pgbouncer_in_production_like(self) -> "DatabaseSettings":
        env = (os.getenv("APP_ENVIRONMENT") or os.getenv("ENVIRONMENT") or "development").strip().lower()
        if (
            env in ("production", "prod", "staging")
            and "USE_PGBOUNCER" not in os.environ
            and self.pgbouncer_url
        ):
            self.use_pgbouncer = True
        return self
    pool_size: int = Field(default=5, alias="DATABASE_POOL_SIZE")
    max_overflow: int = Field(default=90, alias="DATABASE_MAX_OVERFLOW")
    pool_timeout: int = Field(default=30, alias="DATABASE_POOL_TIMEOUT")
    pool_recycle: int = Field(default=1800, alias="DATABASE_POOL_RECYCLE")
    connect_timeout: int = Field(default=10, alias="DATABASE_CONNECT_TIMEOUT")
    command_timeout: float = Field(default=30.0, alias="DATABASE_COMMAND_TIMEOUT")
    statement_timeout_ms: int = Field(default=30000, alias="DATABASE_STATEMENT_TIMEOUT_MS")
    lock_timeout_ms: int = Field(default=5000, alias="DATABASE_LOCK_TIMEOUT_MS")
    idle_in_transaction_timeout_ms: int = Field(
        default=60000, alias="DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS"
    )
    echo: bool = Field(default=False, alias="DATABASE_ECHO")

    # Test database URL (used when APP_ENVIRONMENT=testing)
    test_url: str = Field(
        default="postgresql+asyncpg://postgres:password@localhost:5432/raguard_test",
        alias="TEST_DATABASE_URL",
    )

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }

    @field_validator("url")
    @classmethod
    def validate_async_url(cls, v: str) -> str:
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "DATABASE_URL must use asyncpg driver: postgresql+asyncpg://..."
            )
        return v

    @field_validator("alembic_url")
    @classmethod
    def validate_alembic_url(cls, v: str) -> str:
        if not v or not (v.startswith("postgresql+asyncpg://") or v.startswith("postgresql://")):
            raise ValueError(
                "ALEMBIC_DATABASE_URL must use postgresql:// or postgresql+asyncpg://"
            )
        return v

    def validate_configuration(self, is_production_like: bool = False) -> list[str]:
        """Validate database configuration completeness without exposing secrets or credentials."""
        errors: list[str] = []
        if not self.url:
            errors.append("DATABASE_URL is missing")
        elif not self.url.startswith("postgresql+asyncpg://"):
            errors.append("DATABASE_URL must use postgresql+asyncpg://")

        if not self.alembic_url:
            errors.append("ALEMBIC_DATABASE_URL is missing")
        elif not (
            self.alembic_url.startswith("postgresql+asyncpg://")
            or self.alembic_url.startswith("postgresql://")
        ):
            errors.append("ALEMBIC_DATABASE_URL must use postgresql:// or postgresql+asyncpg://")

        if self.use_pgbouncer:
            if not self.pgbouncer_url:
                errors.append("PGBOUNCER_URL is required when USE_PGBOUNCER=true")
            elif not self.pgbouncer_url.startswith("postgresql+asyncpg://"):
                errors.append("PGBOUNCER_URL must use postgresql+asyncpg://")

        if is_production_like and self.pgbouncer_url and not self.use_pgbouncer:
            errors.append("USE_PGBOUNCER should be enabled when PGBOUNCER_URL is configured in production/staging")

        return errors

    def check_production_warnings(self, is_production_like: bool = False) -> list[str]:
        """Return non-secret security/operational warnings for database settings."""
        warnings: list[str] = []
        if not is_production_like:
            return warnings

        local_hosts = {"localhost", "127.0.0.1", "postgres", "pgbouncer", "db"}
        targets = [("DATABASE_URL", self.url)]
        if self.pgbouncer_url:
            targets.append(("PGBOUNCER_URL", self.pgbouncer_url))

        for label, raw_url in targets:
            if not raw_url:
                continue
            parsed = urlsplit(raw_url)
            username = (parsed.username or "").strip().lower()
            if username in ("raguard", "postgres"):
                warnings.append(
                    f"{label} uses privileged role '{username}' instead of non-superuser NOBYPASSRLS role 'raguard_app'"
                )
            host = (parsed.hostname or "").strip().lower()
            qs = parse_qs(parsed.query)
            ssl_val = (qs.get("ssl", [""])[0] or qs.get("sslmode", [""])[0]).strip().lower()
            if host and host not in local_hosts and ssl_val not in ("require", "verify-ca", "verify-full", "true"):
                warnings.append(
                    f"{label} targets non-local host without explicit TLS (add ?ssl=require or ?ssl=verify-full)"
                )
        return warnings
