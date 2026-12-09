"""Authentication helpers and context middleware.

Provides utilities for extracting bearer credentials from HTTP requests
and managing request-scoped context.
"""

from fastapi import Request


def extract_bearer_token(request: Request) -> str | None:
    """Extract and clean Bearer token from the HTTP Authorization header.

    Args:
        request: The incoming FastAPI HTTP request.

    Returns:
        The raw token string if present and properly formatted, else None.
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        return None

    parts = auth_header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None

    return parts[1]


import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse
import structlog


def _auth_error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return canonical ErrorResponse envelope from authentication middleware."""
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
                "detail": {},
                "request_id": correlation_id,
            },
        },
        headers=merged_headers,
    )

from backend.core.auth.context import UserContext
from backend.core.exceptions.auth import ExpiredTokenException, InvalidTokenException
from backend.core.permissions.rbac import Role
from backend.database.rls import reset_rls_context, set_rls_context

logger = structlog.get_logger(__name__)

class JWTAuthenticationMiddleware(BaseHTTPMiddleware):
    """Enterprise JWT Middleware enforcing signature, expiry, and blocklist on all requests."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint):
        rls_tok = set_rls_context()
        try:
            token = extract_bearer_token(request)

            if not token:
                # 1. No Authorization header -> Continue request with empty fail-closed RLSContext
                request.state.user_context = None
                return await call_next(request)

            # 2. & 3. Valid/Invalid Authorization header
            try:
                from backend.core.security.jwt import get_jwt_service
                jwt_service = get_jwt_service()
                # This verifies signature, expiry, audience, issuer, and queries Redis blocklist
                token_payload = await jwt_service.verify_token(token)
                request.state.token_payload = token_payload

                # Construct the user context from the verified payload to UserContext
                effective_tenant_id = token_payload.workspace_id or token_payload.tenant_id

                from backend.core.config import get_settings
                app_settings = get_settings()
                is_demo_eligible = bool(
                    app_settings.features.demo_role_switcher_enabled
                    and app_settings.features.demo_account_user_id
                    and str(token_payload.sub).strip().lower() == str(app_settings.features.demo_account_user_id).strip().lower()
                )

                try:
                    parsed_role = Role.from_str(token_payload.role)
                except ValueError as e:
                    raise InvalidTokenException(f"Invalid or deprecated token role: {e!s}") from e

                request.state.user_context = UserContext(
                    id=uuid.UUID(token_payload.sub),
                    email=token_payload.email or "",
                    role=parsed_role,
                    is_active=True,
                    tenant_id=effective_tenant_id,
                    workspace_name=None,
                    demo_role_switcher_enabled=is_demo_eligible,
                    demo_simulated=token_payload.demo_simulated,
                )
                is_pa = (
                    parsed_role == Role.PLATFORM_ADMIN
                    and not bool(token_payload.demo_simulated)
                )
                set_rls_context(
                    tenant_id=str(effective_tenant_id) if effective_tenant_id else "",
                    user_id=str(token_payload.sub),
                    is_platform_admin=is_pa,
                )

            except ExpiredTokenException:
                return _auth_error_response(
                    request, 401, "AUTH_002", "Authentication token has expired"
                )
            except InvalidTokenException as e:
                return _auth_error_response(request, 401, "AUTH_001", str(e))
            except Exception as e:
                if type(e).__name__ == "TokenStoreUnavailableError":
                    return _auth_error_response(
                        request,
                        503,
                        "SERVICE_UNAVAILABLE",
                        "Authentication service temporarily unavailable",
                        headers={"Retry-After": "5"},
                    )
                logger.error("Unexpected error during JWT validation", error=str(e))
                return _auth_error_response(request, 401, "AUTH_001", "Authentication failed")

            return await call_next(request)
        finally:
            reset_rls_context(rls_tok)
