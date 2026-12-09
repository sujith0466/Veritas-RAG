from pathlib import Path
from typing import Annotated

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.auth.avatar_urls import verify_avatar_signature
from backend.core.auth.context import UserContext
from backend.core.dependencies.auth import get_optional_user
from backend.core.dependencies.database import get_db
from backend.core.dependencies.rate_limit import RateLimit
from backend.core.dependencies.workspace import authorize_tenant_workspace_access
from backend.core.permissions.rbac import Role

router = APIRouter(prefix="/storage", tags=["storage"])

# This should match LocalStorageProvider's base_path
STORAGE_DIR = Path("data/storage")
ALLOWED_BUCKETS = frozenset({"avatars", "documents"})


@router.get(
    "/{bucket}/{filename:path}",
    dependencies=[Depends(RateLimit("storage_download", 120, 60))],
)
async def get_file(
    bucket: str,
    filename: str,
    user: UserContext | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_db),
    exp: Annotated[int | None, Query()] = None,
    sig: Annotated[str | None, Query()] = None,
):
    """Serve files uploaded to local storage."""

    if bucket not in ALLOWED_BUCKETS:
        raise HTTPException(status_code=403, detail="Invalid storage bucket")

    # Authorization checks
    if bucket != "avatars":
        if not user:
            raise HTTPException(status_code=401, detail="Authentication required for this bucket")

        try:
            user_role = Role.from_str(user.role) if isinstance(user.role, str) else user.role
        except ValueError:
            raise HTTPException(status_code=403, detail="Forbidden: Unrecognized role.")
        if user_role in (Role.PLATFORM_SUPPORT, Role.PLATFORM_AUDITOR):
            raise HTTPException(status_code=403, detail="Platform diagnostic roles are excluded from customer storage access")

        # Tenant isolation across all protected buckets
        parts = filename.replace("\\", "/").split("/")
        if not parts or parts[0] != user.tenant_id:
            raise HTTPException(status_code=403, detail="Cross-tenant access forbidden")

        await authorize_tenant_workspace_access(str(user.tenant_id), user, session)

    file_path = STORAGE_DIR / bucket / filename

    # Security check to prevent directory traversal across storage root, buckets, and tenants
    try:
        storage_root = STORAGE_DIR.resolve()
        bucket_root = (STORAGE_DIR / bucket).resolve()
        if not bucket_root.is_relative_to(storage_root):
            raise HTTPException(status_code=403, detail="Forbidden")
        resolved_file = file_path.resolve()
        if not resolved_file.is_relative_to(bucket_root):
            raise HTTPException(status_code=403, detail="Forbidden")
        if bucket == "avatars":
            if resolved_file.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                raise HTTPException(status_code=403, detail="Invalid avatar file type")
            canonical_rel_path = resolved_file.relative_to(bucket_root).as_posix()
            if exp is not None or sig is not None:
                if not verify_avatar_signature(canonical_rel_path, exp, sig):
                    raise HTTPException(status_code=403, detail="Invalid or expired avatar signature")
            else:
                if not user:
                    raise HTTPException(status_code=401, detail="Valid signed avatar URL or authentication required")
                user_avatar_root = (bucket_root / str(user.id)).resolve()
                if not resolved_file.is_relative_to(user_avatar_root):
                    raise HTTPException(status_code=403, detail="Cross-user avatar access forbidden")
        else:
            tenant_root = (bucket_root / str(user.tenant_id)).resolve()
            if not resolved_file.is_relative_to(tenant_root):
                raise HTTPException(status_code=403, detail="Cross-tenant access forbidden")
    except ValueError:
         raise HTTPException(status_code=403, detail="Forbidden")

    if not resolved_file.exists() or not resolved_file.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(resolved_file)
