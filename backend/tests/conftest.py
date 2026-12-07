import os
import re
import subprocess
import pytest
import redis
from backend.core.config import get_settings

_TEST_DB_NAME = f"raguard_test_pytest_{os.getpid()}"
_PROTECTED_DB_NAME = "raguard_db"
_CREATED_DISPOSABLE_DB = False


def validate_non_persistent_test_db_url(url: str) -> str:
    """Fail closed if a test database URL targets the persistent raguard_db database."""
    db_part = url.rsplit("/", 1)[-1].split("?", 1)[0].strip()
    if db_part == _PROTECTED_DB_NAME:
        raise RuntimeError(
            f"Refusing to run pytest against persistent database '{_PROTECTED_DB_NAME}'."
        )
    return url


def _rewrite_db_name(url: str, target_db: str) -> str:
    return re.sub(r"/[^/?]+(\?.*)?$", f"/{target_db}\\1", url)


def pytest_configure(config) -> None:
    """Force every pytest run onto an isolated disposable test database."""
    os.environ["APP_ENVIRONMENT"] = "testing"
    os.environ.setdefault("DATABASE_USE_PGBOUNCER", "false")

    get_settings.cache_clear()
    settings = get_settings()
    base_url = settings.database.url
    test_url = _rewrite_db_name(base_url, _TEST_DB_NAME)
    validate_non_persistent_test_db_url(test_url)

    os.environ["DATABASE_URL"] = test_url
    os.environ["TEST_DATABASE_URL"] = test_url
    os.environ["ALEMBIC_DATABASE_URL"] = _rewrite_db_name(
        settings.database.alembic_url, _TEST_DB_NAME
    )
    get_settings.cache_clear()


def pytest_sessionstart(session) -> None:
    """Create and schema-clone the disposable test database when Postgres is available."""
    global _CREATED_DISPOSABLE_DB
    validate_non_persistent_test_db_url(get_settings().database.url)

    try:
        probe = subprocess.run(
            ["docker", "exec", "veritas-rag-postgres-1", "psql", "-U", "raguard", "-d", "postgres", "-c", "SELECT 1;"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if probe.returncode != 0:
            return

        subprocess.run(
            [
                "docker", "exec", "veritas-rag-postgres-1",
                "psql", "-U", "raguard", "-d", "postgres",
                "-c", f"DROP DATABASE IF EXISTS {_TEST_DB_NAME} WITH (FORCE);",
            ],
            check=True,
            capture_output=True,
            timeout=10,
        )
        subprocess.run(
            [
                "docker", "exec", "veritas-rag-postgres-1",
                "psql", "-U", "raguard", "-d", "postgres",
                "-c", f"CREATE DATABASE {_TEST_DB_NAME} OWNER raguard;",
            ],
            check=True,
            capture_output=True,
            timeout=10,
        )
        subprocess.run(
            [
                "docker", "exec", "veritas-rag-postgres-1",
                "sh", "-c",
                f"pg_dump -U raguard -s raguard_db | psql -U raguard -d {_TEST_DB_NAME} >/dev/null",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        _CREATED_DISPOSABLE_DB = True
    except Exception:
        # Leave _CREATED_DISPOSABLE_DB False if Postgres/Docker is absent (pure unit tests).
        pass


def pytest_sessionfinish(session, exitstatus) -> None:
    """Drop the disposable test database after the test session."""
    if not _CREATED_DISPOSABLE_DB:
        return
    try:
        subprocess.run(
            [
                "docker", "exec", "veritas-rag-postgres-1",
                "psql", "-U", "raguard", "-d", "postgres",
                "-c", f"DROP DATABASE IF EXISTS {_TEST_DB_NAME} WITH (FORCE);",
            ],
            capture_output=True,
            timeout=10,
        )
    except Exception:
        pass


def _get_sync_redis() -> redis.Redis | None:
    try:
        settings = get_settings()
        url = settings.redis.test_url if settings.is_testing else settings.redis.url
        r = redis.Redis.from_url(url, socket_timeout=0.2)
        if r.ping():
            return r
    except Exception:
        pass
    return None


@pytest.fixture(autouse=True)
def reset_rate_limits():
    """Ensure deterministic rate-limit state across tests without modifying production limits."""
    r = _get_sync_redis()
    if r is not None:
        try:
            r.flushdb()
        except Exception:
            pass
    yield
    if r is not None:
        try:
            r.flushdb()
        except Exception:
            pass
