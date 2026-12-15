"""Storage Provider Factory.

Centralizes the initialization of the currently configured StorageProvider.
"""

import os

import structlog

from backend.core.config import get_settings
from backend.document.storage.base import StorageProvider
from backend.document.storage.local import LocalStorageProvider

logger = structlog.get_logger(__name__)


class StorageProviderFactory:
    """Factory for generating cached storage providers."""

    _instances: dict[tuple[str, str, str, str | None, str | None], StorageProvider] = {}

    @classmethod
    def get_provider(cls) -> StorageProvider:
        """Return the active storage provider based on configuration (cached singleton)."""
        settings = get_settings()
        provider_type = os.getenv("STORAGE_PROVIDER", "local").strip().lower()

        if provider_type in ("s3", "minio"):
            bucket = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET_NAME") or "raguard-docs"
            region = os.getenv("AWS_REGION", "us-east-1")
            endpoint_url = os.getenv("S3_ENDPOINT_URL") or os.getenv("MINIO_ENDPOINT_URL")
            addressing_style = os.getenv("S3_ADDRESSING_STYLE") or None
            cache_key = (provider_type, bucket, region, endpoint_url, addressing_style)
            if cache_key not in cls._instances:
                from backend.document.storage.cloud import S3StorageProvider

                cls._instances[cache_key] = S3StorageProvider(
                    bucket=bucket,
                    region=region,
                    endpoint_url=endpoint_url,
                    addressing_style=addressing_style,
                )
            return cls._instances[cache_key]

        if getattr(settings.app, "is_production_like", False):
            if os.getenv("REQUIRE_SHARED_STORAGE", "false").strip().lower() == "true":
                raise RuntimeError(
                    "SCALE-002: STORAGE_PROVIDER=local is forbidden when REQUIRE_SHARED_STORAGE=true in production/staging."
                )
            logger.warning(
                "SCALE-002: LocalStorageProvider active in production-like environment; "
                "configure STORAGE_PROVIDER=s3 for multi-node deployments."
            )

        cache_key = ("local", "", "", None, None)
        if cache_key not in cls._instances:
            cls._instances[cache_key] = LocalStorageProvider()
        return cls._instances[cache_key]
