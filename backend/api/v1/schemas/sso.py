"""SSO Config schemas."""

from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    parsed = urlsplit(stripped)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must use http:// or https:// with a valid host")
    return stripped


class IdentityProviderCreateRequest(BaseModel):
    """Schema for creating an IdP."""
    name: str = Field(..., min_length=1, max_length=100, json_schema_extra={"example": "Corporate Okta"})
    type: Literal["SAML", "OIDC"] = Field(..., json_schema_extra={"example": "SAML"})
    entity_id_issuer: str = Field(..., min_length=1, max_length=512, json_schema_extra={"example": "http://www.okta.com/exk12345"})
    sso_url: str = Field(..., max_length=2048, json_schema_extra={"example": "https://org.okta.com/app/app/sso/saml"})
    logout_url: str | None = Field(None, max_length=2048, json_schema_extra={"example": "https://org.okta.com/app/app/sso/logout"})
    metadata_url: str | None = Field(None, max_length=2048, json_schema_extra={"example": "https://org.okta.com/app/app/sso/saml/metadata"})
    certificates: dict | list | None = Field(None, description="Certificates or JWKS keys")
    attribute_mapping: dict[str, str] = Field(..., json_schema_extra={"example": {"email": "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"}})
    domain_restrictions: list[str] | None = Field(None, json_schema_extra={"example": ["acme.com"]})
    jit_enabled: bool = Field(False)
    force_sso: bool = Field(False)

    @field_validator("sso_url", "logout_url", "metadata_url")
    @classmethod
    def validate_urls(cls, v: str | None) -> str | None:
        return _validate_http_url(v)


class IdentityProviderUpdateRequest(BaseModel):
    """Schema for updating an IdP."""
    name: str | None = Field(None, min_length=1, max_length=100)
    is_active: bool | None = None
    entity_id_issuer: str | None = Field(None, min_length=1, max_length=512)
    sso_url: str | None = Field(None, max_length=2048)
    logout_url: str | None = Field(None, max_length=2048)
    metadata_url: str | None = Field(None, max_length=2048)
    certificates: dict | list | None = None
    attribute_mapping: dict[str, str] | None = None
    domain_restrictions: list[str] | None = None
    jit_enabled: bool | None = None
    force_sso: bool | None = None

    @field_validator("sso_url", "logout_url", "metadata_url")
    @classmethod
    def validate_urls(cls, v: str | None) -> str | None:
        return _validate_http_url(v)

class IdentityProviderResponse(BaseModel):
    """Schema for IdP response."""
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    type: str
    is_active: bool
    entity_id_issuer: str
    sso_url: str
    logout_url: str | None
    metadata_url: str | None
    certificates: dict | list | None
    attribute_mapping: dict[str, str]
    domain_restrictions: list[str] | None
    jit_enabled: bool
    force_sso: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
