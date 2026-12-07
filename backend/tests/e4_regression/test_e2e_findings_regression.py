"""Regression tests for defects discovered during automated E2E verification."""

import re
from pathlib import Path
import uuid
from datetime import datetime, timezone

from backend.api.v1.schemas.users import UserResponse
from backend.document.validators.mime_magic import ALLOWED_EXTENSIONS


def test_user_response_coalesces_null_preferences() -> None:
    """FIND-E2E-01: UserResponse must not crash when nullable DB preference columns are None."""
    now = datetime.now(timezone.utc)
    resp = UserResponse(
        id=uuid.uuid4(),
        email="nullprefs@example.test",
        username=None,
        full_name="Null Prefs User",
        avatar_url=None,
        role="MEMBER",
        is_active=True,
        created_at=now,
        updated_at=now,
        profile_data=None,
        preferences=None,
        workspace_settings=None,
        timezone=None,
        language=None,
        theme_preference=None,
    )
    assert resp.timezone == "UTC"
    assert resp.language == "en-US"
    assert resp.theme_preference == "system"


def test_user_response_preserves_non_null_preferences() -> None:
    """FIND-E2E-01: UserResponse must preserve explicit non-null user preference values."""
    now = datetime.now(timezone.utc)
    resp = UserResponse(
        id=uuid.uuid4(),
        email="customprefs@example.test",
        username=None,
        full_name="Custom Prefs User",
        avatar_url=None,
        role="MEMBER",
        is_active=True,
        created_at=now,
        updated_at=now,
        profile_data=None,
        preferences=None,
        workspace_settings=None,
        timezone="America/New_York",
        language="fr-FR",
        theme_preference="dark",
    )
    assert resp.timezone == "America/New_York"
    assert resp.language == "fr-FR"
    assert resp.theme_preference == "dark"


def test_upload_dropzone_extensions_match_backend_allowlist() -> None:
    """FIND-E2E-02: Frontend UploadDropzone extensions must stay aligned with backend ALLOWED_EXTENSIONS."""
    dropzone_path = (
        Path(__file__).resolve().parents[3]
        / "frontend"
        / "src"
        / "pages"
        / "documents"
        / "components"
        / "UploadDropzone.tsx"
    )
    content = dropzone_path.read_text(encoding="utf-8")
    match = re.search(r"const\s+ALLOWED_EXTENSIONS\s*=\s*\[([^\]]+)\]", content)
    assert match is not None, "ALLOWED_EXTENSIONS not found in UploadDropzone.tsx"
    frontend_exts = {
        ext.strip().strip("'\"")
        for ext in match.group(1).split(",")
        if ext.strip()
    }
    # .zip is routed to onZipSelect for batch ZIP ingestion on the frontend
    assert frontend_exts - {".zip"} == ALLOWED_EXTENSIONS
