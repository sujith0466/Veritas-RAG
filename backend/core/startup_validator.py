from __future__ import annotations

import sys

from sqlalchemy import text
import structlog

from backend.core.config import get_settings

logger = structlog.get_logger(__name__)

class StartupValidator:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def validate(self) -> None:
        """Run all startup validations. Abort application on failure."""
        logger.info("Starting configuration and dependency validation phase")

        try:
            self.validate_configuration()

            # Skip infrastructure network validation if explicitly disabled via configuration
            if self.settings.startup.validate_infrastructure:
                await self.validate_infrastructure()
            else:
                logger.info("Skipping infrastructure validation per configuration flag")

            logger.info("All startup validations passed successfully")
        except Exception as e:
            logger.critical("STARTUP VALIDATION FAILED", error=str(e))
            sys.exit(1)

    def validate_configuration(self) -> None:
        """Layer 1: Configuration validation. No network I/O."""
        self._validate_environment()
        self._validate_jwt_security()
        self._validate_host_and_cors()
        self._validate_embeddings()
        self._validate_consistency()

    def _validate_host_and_cors(self) -> None:
        """Verify TrustedHost and CORS origins are fail-closed in production/staging."""
        if self.settings.app.is_production_like:
            sec = self.settings.security
            if not sec.allowed_hosts or "*" in sec.allowed_hosts:
                self._fail("Production/staging requires explicit non-wildcard ALLOWED_HOSTS")
            if not sec.cors_origins:
                self._fail("Production/staging requires explicit CORS_ORIGINS (or FRONTEND_URL)")
            for origin in sec.cors_origins:
                lower = origin.lower()
                if (
                    origin == "*"
                    or lower == "null"
                    or "localhost" in lower
                    or "127.0.0.1" in lower
                    or not lower.startswith("https://")
                ):
                    self._fail(f"Unsafe production/staging CORS origin rejected: {origin}")
        self._pass("Host and CORS configuration validated")

    def _validate_jwt_security(self) -> None:
        """Verify JWT security settings against environment requirements."""
        import os

        if self.settings.app.is_production_like:
            sec = self.settings.security
            allowed_algs = sec.allowed_jwt_algorithms
            signing_alg = sec.jwt_signing_algorithm

            # 1. HS256 validation
            if "HS256" in allowed_algs or signing_alg == "HS256":
                secret = (
                    sec.jwt_secret_key
                    or os.getenv("JWT_SECRET_KEY")
                    or os.getenv("APP_SECRET_KEY")
                )
                if not secret:
                    self._fail("Production environment requires JWT_SECRET_KEY or APP_SECRET_KEY for HS256")
                if secret == "fallback-secret-key-do-not-use-in-production":
                    self._fail("Rejecting hardcoded fallback JWT secret in production/staging environment")
                if len(secret.encode("utf-8")) < 32:
                    self._fail(
                        f"JWT_SECRET_KEY must be at least 32 bytes in production/staging (found {len(secret.encode('utf-8'))} bytes)"
                    )

            # 2. RS256 validation
            if "RS256" in allowed_algs or signing_alg == "RS256":
                pub_key = sec.jwt_public_key or os.getenv("JWT_PUBLIC_KEY")
                priv_key = sec.jwt_private_key or os.getenv("JWT_PRIVATE_KEY")
                if signing_alg == "RS256" and not priv_key:
                    self._fail("Production environment with RS256 signing requires JWT_PRIVATE_KEY")
                if not pub_key:
                    self._fail("Production environment with RS256 verification requires JWT_PUBLIC_KEY")

                # Active cryptographic roundtrip test if private key is present
                if priv_key and pub_key:
                    try:
                        import jwt
                        payload = {"sub": "startup-test", "iss": "raguard-auth-server", "aud": "raguard-api"}
                        token = jwt.encode(payload, priv_key, algorithm="RS256")
                        jwt.decode(
                            token,
                            pub_key,
                            algorithms=["RS256"],
                            audience="raguard-api",
                            issuer="raguard-auth-server",
                        )
                    except Exception as e:
                        self._fail(f"RS256 cryptographic roundtrip test failed: {e}")

        self._pass("JWT security configuration validated")

    async def validate_infrastructure(self) -> None:
        """Layer 2: Infrastructure validation. Performs network I/O."""
        await self._validate_database()
        await self._validate_redis()
        await self._validate_qdrant()

    def _validate_environment(self) -> None:
        """Verify environment variables and configuration objects."""
        # Pydantic BaseSettings already enforces most requirements at instantiation.
        # We verify that standard critical config objects exist.
        db_errors = self.settings.database.validate_configuration(
            is_production_like=self.settings.app.is_production_like
        )
        if db_errors:
            self._fail("; ".join(db_errors))
        for db_warn in self.settings.database.check_production_warnings(
            is_production_like=self.settings.app.is_production_like
        ):
            logger.warning("Database production configuration warning", detail=db_warn)
        if not self.settings.qdrant.host:
            self._fail("Missing qdrant.host configuration")
        if not self.settings.embeddings.default_provider:
            self._fail("Missing embeddings.default_provider configuration")

        self._pass("Environment Configuration")

    async def _validate_database(self) -> None:
        """Verify database connectivity and basic execution with retry for transient readiness."""
        import asyncio
        from backend.database.engine import get_session_factory
        session_maker = get_session_factory()
        max_attempts = 1 if self.settings.is_testing else 5
        delay = 0.0 if self.settings.is_testing else 1.0

        for attempt in range(1, max_attempts + 1):
            try:
                async with session_maker() as session:
                    await session.execute(text("SELECT 1"))
                self._pass("Database connection established")
                return
            except Exception as e:
                if attempt < max_attempts:
                    logger.warning(
                        "Database connection check failed during startup validation, retrying...",
                        attempt=attempt,
                        max_attempts=max_attempts,
                        error=str(e),
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 1.5, 4.0)
                else:
                    self._fail(f"Database unavailable: {e}")

    async def _validate_redis(self) -> None:
        """Verify Redis connectivity if enabled in deployment with retry for transient readiness."""
        if not self.settings.redis.url:
            return  # Not configured/required

        import asyncio
        from backend.cache.client import get_redis_client
        max_attempts = 1 if self.settings.is_testing else 5
        delay = 0.0 if self.settings.is_testing else 1.0

        for attempt in range(1, max_attempts + 1):
            try:
                redis = get_redis_client()
                await redis.ping()
                self._pass("Redis connection established")
                return
            except Exception as e:
                if attempt < max_attempts:
                    logger.warning(
                        "Redis connection check failed during startup validation, retrying...",
                        attempt=attempt,
                        max_attempts=max_attempts,
                        error=str(e),
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 1.5, 4.0)
                else:
                    self._fail(f"Redis unavailable: {e}")

    async def _validate_qdrant(self) -> None:
        """Verify Qdrant is reachable without mutating data with retry for transient readiness."""
        import asyncio
        from backend.vector_db.client import get_qdrant_client
        max_attempts = 1 if self.settings.is_testing else 5
        delay = 0.0 if self.settings.is_testing else 1.0

        for attempt in range(1, max_attempts + 1):
            try:
                client = get_qdrant_client()
                # Just verify we can fetch collections (read-only)
                await client.get_collections()
                self._pass("Qdrant reachable and authenticated")
                return
            except Exception as e:
                if attempt < max_attempts:
                    logger.warning(
                        "Qdrant connection check failed during startup validation, retrying...",
                        attempt=attempt,
                        max_attempts=max_attempts,
                        error=str(e),
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 1.5, 4.0)
                else:
                    self._fail(f"Qdrant unavailable or authentication failed: {e}")

    def _validate_embeddings(self) -> None:
        """Verify embedding configuration."""
        if not self.settings.embeddings.openai_model:
            self._fail("Missing embeddings.openai_model configuration")

        self._pass(f"Embedding configuration validated (model={self.settings.embeddings.openai_model})")

    def _validate_consistency(self) -> None:
        """Verify internal configuration contracts."""
        # Confirm collection naming function exists and operates
        try:
            from backend.modules.vector.collection_resolver import resolve_collection_name

            test_name = resolve_collection_name("test_tenant", settings=self.settings)
            if not test_name:
                self._fail("QdrantSettings.collection_name returned empty string")
        except Exception as e:
            self._fail(f"Collection naming function is missing or invalid: {e}")

        self._pass("Configuration contracts and consistency validated")

    def _pass(self, message: str) -> None:
        logger.info(f"[PASS] {message}")

    def _fail(self, message: str) -> None:
        logger.error(f"[FAIL] {message}")
        raise ValueError(message)

async def run_startup_validation() -> None:
    validator = StartupValidator()
    await validator.validate()
