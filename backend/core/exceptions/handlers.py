"""FastAPI exception handlers.

Maps Veritas RAG custom exceptions and standard HTTP exceptions to a consistent
JSON error response envelope. All error responses follow the ErrorResponse schema
so clients have a single parsing contract regardless of error type.
"""

from collections.abc import Callable, Coroutine
from typing import Any
import uuid

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException
import structlog

from .auth import AuthenticationException, AuthorizationException
from .base import InfrastructureException, RAGuardException

logger = structlog.get_logger(__name__)


def _error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    detail: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a standardised error response payload."""
    correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    merged_headers = dict(headers) if headers else {}
    merged_headers["X-Correlation-ID"] = correlation_id
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {
                "code": error_code,
                "message": message,
                "detail": detail or {},
                "request_id": correlation_id,
            },
        },
        headers=merged_headers,
    )


# ── Handler: Veritas RAG domain/infrastructure exceptions ─────────────────────────


async def raguard_exception_handler(
    request: Request, exc: RAGuardException
) -> JSONResponse:
    """Handle all custom Veritas RAG exceptions uniformly."""
    log = logger.bind(
        error_code=exc.error_code,
        path=request.url.path,
        method=request.method,
    )
    if isinstance(exc, InfrastructureException):
        log.error("Infrastructure exception", error=str(exc))
    elif isinstance(exc, (AuthenticationException, AuthorizationException)):
        log.warning("Auth exception", error=str(exc))
    else:
        log.info("Application exception", error=str(exc))

    return _error_response(
        request=request,
        status_code=exc.http_status,
        error_code=exc.error_code,
        message=exc.message,
        detail=exc.detail,
    )


# ── Handler: Pydantic request validation errors ────────────────────────────────


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle Pydantic v2 validation errors from FastAPI request parsing."""
    errors = [
        {
            "field": ".".join(str(loc) for loc in err["loc"]),
            "message": err["msg"],
            "type": err["type"],
        }
        for err in exc.errors()
    ]
    logger.warning(
        "Request validation failed",
        path=request.url.path,
        error_count=len(errors),
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        error_code="VAL_002",
        message="Request body validation failed",
        detail={"errors": errors},
    )


# ── Handler: Starlette HTTP exceptions (404, 405, etc.) ───────────────────────


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Handle standard HTTP exceptions raised by FastAPI/Starlette."""
    logger.info(
        "HTTP exception",
        status_code=exc.status_code,
        path=request.url.path,
    )
    # Map HTTP status to a semantic error code
    code_map: dict[int, str] = {
        400: "HTTP_400",
        401: "AUTH_001",
        403: "AUTH_004",
        404: "NOT_FOUND_001",
        405: "HTTP_405",
        429: "RATE_001",
        500: "INTERNAL_001",
    }
    error_code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
    return _error_response(
        request=request,
        status_code=exc.status_code,
        error_code=error_code,
        message=exc.detail if isinstance(exc.detail, str) else str(exc.detail),
        headers=getattr(exc, "headers", None),
    )


async def sqlalchemy_exception_handler(
    request: Request, exc: SQLAlchemyError
) -> JSONResponse:
    """Handle unmapped SQLAlchemy database failures safely without leaking SQL/DSN details."""
    logger.exception(
        "Database error",
        path=request.url.path,
        method=request.method,
        exc_type=type(exc).__name__,
    )
    is_transient = isinstance(
        exc, (OperationalError, SQLAlchemyTimeoutError, InterfaceError)
    ) or (isinstance(exc, DBAPIError) and exc.connection_invalidated)
    if is_transient:
        return _error_response(
            request=request,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="DB_001",
            message="Database service temporarily unavailable",
            headers={"Retry-After": "5"},
        )
    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="DB_002",
        message="A database error occurred",
    )


# ── Handler: Unhandled exceptions ─────────────────────────────────────────────


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all for unexpected exceptions.

    Logs the full traceback for operator visibility but returns a safe,
    non-leaking error message to the client.
    """
    correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    logger.exception(
        "Unhandled exception",
        path=request.url.path,
        method=request.method,
        correlation_id=correlation_id,
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="INTERNAL_000",
        message="An internal server error occurred",
        detail={"correlation_id": correlation_id},
    )


def get_exception_handlers() -> list[
    tuple[
        type[Exception],
        Callable[[Request, Any], Coroutine[Any, Any, JSONResponse]],
    ]
]:
    """Return the list of (exception_type, handler) pairs to register with FastAPI."""
    return [
        (RAGuardException, raguard_exception_handler),
        (RequestValidationError, validation_exception_handler),
        (StarletteHTTPException, http_exception_handler),
        (SQLAlchemyError, sqlalchemy_exception_handler),
        (Exception, unhandled_exception_handler),
    ]
