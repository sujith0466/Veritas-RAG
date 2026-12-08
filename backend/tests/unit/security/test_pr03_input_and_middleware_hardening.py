"""Regression tests for WP-SEC-4: DTO bounds, SSO URLs, LIKE escaping, TrustedHost, and CSP."""

from unittest.mock import MagicMock, patch
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from backend.api.v1.schemas.sso import IdentityProviderCreateRequest, IdentityProviderUpdateRequest
from backend.core.utils.sql import escape_like
from backend.document.api.v1.storage_webhooks import PresignedUploadRequest
from backend.modules.chat.schemas.chat_dto import (
    ChatMessageCreateDTO,
    ChatRequestDTO,
    ChatSessionCreateDTO,
    ChatSessionUpdateDTO,
)


def test_chat_dto_rejects_empty_oversized_and_invalid_bounds():
    with pytest.raises(ValidationError):
        ChatRequestDTO(query="")
    with pytest.raises(ValidationError):
        ChatRequestDTO(query="a" * 4001)
    with pytest.raises(ValidationError):
        ChatRequestDTO(query="ok", max_answer_tokens=0)
    with pytest.raises(ValidationError):
        ChatRequestDTO(query="ok", max_answer_tokens=8193)
    with pytest.raises(ValidationError):
        ChatSessionCreateDTO(title="t" * 256)
    with pytest.raises(ValidationError):
        ChatSessionUpdateDTO(title="t" * 256)
    with pytest.raises(ValidationError):
        ChatMessageCreateDTO(role="admin", message="hello")
    with pytest.raises(ValidationError):
        ChatMessageCreateDTO(role="user", message="")

    valid = ChatRequestDTO(query="What is Veritas RAG?", max_answer_tokens=2048)
    assert valid.max_answer_tokens == 2048


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "/relative/path",
    ],
)
def test_sso_schemas_reject_non_http_urls(bad_url: str):
    with pytest.raises(ValidationError):
        IdentityProviderCreateRequest(
            name="Test IdP",
            type="SAML",
            entity_id_issuer="https://idp.example.com/entity",
            sso_url=bad_url,
            attribute_mapping={"email": "email"},
        )
    with pytest.raises(ValidationError):
        IdentityProviderUpdateRequest(logout_url=bad_url)
    with pytest.raises(ValidationError):
        IdentityProviderUpdateRequest(metadata_url=bad_url)


def test_sso_schema_rejects_invalid_type_and_presigned_upload_bounds():
    with pytest.raises(ValidationError):
        IdentityProviderCreateRequest(
            name="Test IdP",
            type="INVALID",
            entity_id_issuer="https://idp.example.com/entity",
            sso_url="https://idp.example.com/sso",
            attribute_mapping={"email": "email"},
        )
    with pytest.raises(ValidationError):
        PresignedUploadRequest(
            filename="a" * 256,
            file_size_bytes=1024,
            mime_type="application/pdf",
        )
    with pytest.raises(ValidationError):
        PresignedUploadRequest(
            filename="doc.pdf",
            file_size_bytes=52_428_801,
            mime_type="application/pdf",
        )


def test_escape_like_escapes_wildcards():
    assert escape_like("100%_test\\name") == "100\\%\\_test\\\\name"


@pytest.mark.asyncio
async def test_folder_repository_search_escapes_like_wildcards():
    from backend.repositories.folder_repository import FolderRepository

    captured_stmt = {}

    class _FakeResult:
        def scalars(self):
            return self

        def all(self):
            return []

    class _FakeSession:
        async def execute(self, stmt):
            captured_stmt["stmt"] = stmt
            return _FakeResult()

    repo = FolderRepository(_FakeSession())
    await repo.search_folders(uuid.uuid4(), "100%_")
    compiled = str(captured_stmt["stmt"].compile(compile_kwargs={"literal_binds": True}))
    assert "ESCAPE '\\'" in compiled or "ESCAPE '\\\\'" in compiled
    assert "100\\%\\_%" in compiled


def test_trusted_host_middleware_and_production_docs_disabled():
    from backend.core.config import get_settings
    from backend.main import create_app

    settings = get_settings()
    with (
        patch.object(settings.security, "allowed_hosts_str", "api.veritas.local"),
        patch.object(settings.app, "environment", "production"),
    ):
        app = create_app()
        client = TestClient(app, base_url="https://api.veritas.local")

        # Spoofed Host header rejected by TrustedHostMiddleware
        bad_resp = client.get("/health", headers={"Host": "evil.attacker.com"})
        assert bad_resp.status_code == 400

        # Swagger docs disabled in production
        docs_resp = client.get("/docs")
        assert docs_resp.status_code == 404

        # Non-API CSP in production tightens connect-src
        assert "connect-src 'self' wss:" in docs_resp.headers.get("content-security-policy", "")
