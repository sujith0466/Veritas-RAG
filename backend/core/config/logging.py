"""Logging configuration settings."""

import os
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings


def _default_log_format() -> Literal["json", "console"]:
    env = (os.getenv("APP_ENVIRONMENT") or os.getenv("ENVIRONMENT") or "development").strip().lower()
    return "json" if env in ("production", "prod", "staging") else "console"


class LoggingSettings(BaseSettings):
    """Structured logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    # json: structured JSON output for production / log aggregators
    # console: human-readable colored output for development
    format: Literal["json", "console"] = Field(default_factory=_default_log_format, alias="LOG_FORMAT")
    log_requests: bool = Field(default=True, alias="LOG_REQUESTS")

    @model_validator(mode="after")
    def _enforce_prod_default(self) -> "LoggingSettings":
        return self

    model_config = {
        "populate_by_name": True,
        "env_file": (".env", ".env.local"),
        "extra": "ignore",
    }
