"""SQLAlchemy 2.x Async Engine and Session Management.

Provides connection pooling, async session factory (`async_sessionmaker`),
and health check capabilities for the PostgreSQL database.
"""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any
import weakref

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
import structlog

from backend.core.config import get_settings
from backend.database.rls import apply_rls_context_to_sync_connection

logger = structlog.get_logger(__name__)

class _EngineState:
    engines: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
    sessionmakers: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
    raw_engines: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
    fallback_engine: AsyncEngine | None = None
    fallback_sessionmaker: async_sessionmaker[AsyncSession] | None = None
    fallback_raw_engine: AsyncEngine | None = None

_state = _EngineState()

def get_engine() -> AsyncEngine:
    """Return the AsyncEngine instance, isolated per event loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        if loop in _state.engines:
            return _state.engines[loop]
    elif _state.fallback_engine is not None:
        return _state.fallback_engine

    settings = get_settings().database
    url = settings.url
    if settings.use_pgbouncer and settings.pgbouncer_url:
        url = settings.pgbouncer_url

    engine_kwargs: dict[str, Any] = {
        "echo": settings.echo,
        "pool_pre_ping": True,
    }

    import sys
    is_celery = any("celery" in arg for arg in sys.argv)

    if is_celery:
        from sqlalchemy.pool import NullPool
        engine_kwargs["poolclass"] = NullPool
    elif "sqlite" not in url:
        # When PgBouncer transaction pooling is active, allow higher app-side overflow
        # so concurrent burst requests do not starve on QueuePool while PgBouncer
        # keeps actual PostgreSQL server connections bounded.
        eff_pool_size = max(settings.pool_size, 15) if settings.use_pgbouncer else settings.pool_size
        eff_max_overflow = max(settings.max_overflow, 35) if settings.use_pgbouncer else settings.max_overflow
        engine_kwargs.update(
            {
                "pool_size": eff_pool_size,
                "max_overflow": eff_max_overflow,
                "pool_timeout": settings.pool_timeout,
                "pool_recycle": settings.pool_recycle,
            }
        )

    if "asyncpg" in url:
        connect_args: dict[str, Any] = {
            "timeout": getattr(settings, "connect_timeout", 10),
            "command_timeout": getattr(settings, "command_timeout", 30),
        }
        if settings.use_pgbouncer:
            connect_args["statement_cache_size"] = 0
        else:
            connect_args["server_settings"] = {
                "statement_timeout": str(settings.statement_timeout_ms),
                "lock_timeout": str(settings.lock_timeout_ms),
                "idle_in_transaction_session_timeout": str(settings.idle_in_transaction_timeout_ms),
            }
        engine_kwargs["connect_args"] = connect_args

    logger.info("Initializing SQLAlchemy AsyncEngine", url=url.split("@")[-1], loop_id=id(loop) if loop else 0, is_celery=is_celery)
    engine = create_async_engine(url, **engine_kwargs)

    @event.listens_for(engine.sync_engine, "begin")
    def _bind_rls_on_begin(conn: Any) -> None:
        apply_rls_context_to_sync_connection(conn)

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _before_cursor_execute(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        import time

        conn.info.setdefault("_query_start_time", []).append(time.perf_counter())

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _after_cursor_execute(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        import time

        stack = conn.info.get("_query_start_time")
        if stack:
            duration = max(0.0, time.perf_counter() - stack.pop())
            op = (statement.lstrip().split(None, 1)[0].upper() if statement else "OTHER")
            if op not in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                op = "OTHER"
            try:
                from backend.observability.metrics.prometheus import record_db_query_duration

                record_db_query_duration(op, duration)
            except Exception:
                pass

    @event.listens_for(engine.sync_engine, "handle_error")
    def _handle_cursor_error(exception_context: Any) -> None:
        conn = getattr(exception_context, "connection", None)
        if conn is not None:
            stack = conn.info.get("_query_start_time")
            if stack:
                stack.pop()

    if loop is not None:
        _state.engines[loop] = engine
    else:
        _state.fallback_engine = engine

    return engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the async_sessionmaker isolated per event loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        if loop in _state.sessionmakers:
            return _state.sessionmakers[loop]
    elif _state.fallback_sessionmaker is not None:
        return _state.fallback_sessionmaker

    engine = get_engine()
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    if loop is not None:
        _state.sessionmakers[loop] = factory
    else:
        _state.fallback_sessionmaker = factory

    return factory


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an isolated AsyncSession per request."""
    session_maker = get_session_factory()
    async with session_maker() as session:
        try:
            yield session
        except Exception as exc:
            try:
                await session.rollback()
            except Exception:
                pass
            logger.error(
                "Database transaction rolled back due to error", error=str(exc)
            )
            raise
        finally:
            try:
                await session.close()
            except Exception:
                pass


def get_raw_engine() -> AsyncEngine:
    """Return the raw PostgreSQL AsyncEngine instance (bypassing PgBouncer), isolated per event loop.

    PERF-002: Reuses singleton engine across health checks instead of instantiating new engines per probe.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        if loop in _state.raw_engines:
            return _state.raw_engines[loop]
    elif _state.fallback_raw_engine is not None:
        return _state.fallback_raw_engine

    settings = get_settings().database
    url = settings.url
    raw_kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if "sqlite" not in url:
        raw_kwargs["pool_size"] = 1
        raw_kwargs["max_overflow"] = 0
    if "asyncpg" in url:
        raw_kwargs["connect_args"] = {
            "timeout": settings.connect_timeout,
            "command_timeout": settings.command_timeout,
        }
    raw_engine = create_async_engine(url, **raw_kwargs)

    if loop is not None:
        _state.raw_engines[loop] = raw_engine
    else:
        _state.fallback_raw_engine = raw_engine

    return raw_engine


async def check_db_health() -> bool:
    """Check database connectivity by executing SELECT 1 through the configured route.

    When PgBouncer is enabled, executing SELECT 1 via `get_engine()` verifies both
    PgBouncer and PostgreSQL backend connectivity without holding a direct raw pool
    per API worker process.
    """
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database health check failed", error=str(exc))
        return False


async def close_db() -> None:
    """Dispose the database engines cleanly during application shutdown."""
    for loop, engine in list(_state.engines.items()):
        logger.info("Disposing SQLAlchemy AsyncEngine", loop_id=id(loop))
        await engine.dispose()
    _state.engines.clear()
    _state.sessionmakers.clear()

    for loop, engine in list(_state.raw_engines.items()):
        logger.info("Disposing raw SQLAlchemy AsyncEngine", loop_id=id(loop))
        await engine.dispose()
    _state.raw_engines.clear()

    if _state.fallback_engine:
        await _state.fallback_engine.dispose()
        _state.fallback_engine = None
        _state.fallback_sessionmaker = None

    if _state.fallback_raw_engine:
        await _state.fallback_raw_engine.dispose()
        _state.fallback_raw_engine = None


_TRANSIENT_SQLSTATES = {"40001", "40P01", "57P01", "57P02", "57P03", "08000", "08003", "08006"}


def is_transient_db_error(exc: BaseException) -> bool:
    """Return True for transient PostgreSQL/asyncpg errors safe for bounded retry."""
    from sqlalchemy.exc import DBAPIError, OperationalError

    if isinstance(exc, OperationalError):
        return True
    if isinstance(exc, DBAPIError):
        if getattr(exc, "connection_invalidated", False):
            return True
        orig = getattr(exc, "orig", None)
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if sqlstate in _TRANSIENT_SQLSTATES:
            return True
        orig_name = type(orig).__name__ if orig is not None else ""
        if orig_name in {
            "DeadlockDetectedError",
            "SerializationError",
            "ConnectionDoesNotExistError",
            "InterfaceError",
        }:
            return True
    return False


async def with_db_retry(
    operation: Any,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.05,
    max_delay: float = 1.0,
) -> Any:
    """Execute an async DB operation with bounded jittered exponential backoff on transient errors."""
    import random

    last_exc: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            return await operation()
        except Exception as exc:
            last_exc = exc
            if attempt >= max_attempts - 1 or not is_transient_db_error(exc):
                raise
            cap = min(max_delay, base_delay * (2**attempt))
            delay = random.uniform(0.0, cap)
            logger.warning(
                "Transient database error; retrying",
                attempt=attempt + 1,
                max_attempts=max_attempts,
                delay_s=round(delay, 3),
                error=str(exc),
            )
            await asyncio.sleep(delay)
    if last_exc is not None:
        raise last_exc
