"""Short-lived, purpose-bound HMAC-SHA256 signing and verification for avatar URLs."""

from __future__ import annotations

import hashlib
import hmac
import time

from backend.core.config import get_settings

AVATAR_URL_TTL_SECONDS = 900  # 15 minutes
_AVATAR_PATH_PREFIX = "/api/v1/storage/avatars/"


def _derive_avatar_signing_key() -> bytes:
    settings = get_settings()
    secret = settings.app.secret_key or settings.security.jwt_secret_key or ""
    if not secret:
        raise RuntimeError("APP_SECRET_KEY must be configured to sign avatar URLs")
    return hashlib.sha256(f"veritas-avatar-url-v1:{secret}".encode("utf-8")).digest()


def sign_avatar_url(
    avatar_url: str | None,
    ttl_seconds: int = AVATAR_URL_TTL_SECONDS,
    now: int | None = None,
) -> str | None:
    """Attach a short-lived HMAC signature to internal avatar storage URLs.

    External URLs (e.g., OAuth provider or CDN URLs) and None are returned unchanged.
    """
    if not avatar_url or not isinstance(avatar_url, str):
        return avatar_url
    base_url = avatar_url.split("?", 1)[0]
    if not base_url.startswith(_AVATAR_PATH_PREFIX):
        return avatar_url

    relative_path = base_url[len(_AVATAR_PATH_PREFIX) :].replace("\\", "/").lstrip("/")
    if not relative_path:
        return avatar_url

    current = int(time.time()) if now is None else int(now)
    exp = current + ttl_seconds
    payload = f"avatar:{relative_path}:{exp}".encode("utf-8")
    sig = hmac.new(_derive_avatar_signing_key(), payload, hashlib.sha256).hexdigest()
    return f"{base_url}?exp={exp}&sig={sig}"


def verify_avatar_signature(
    relative_path: str,
    exp: int | None,
    sig: str | None,
    now: int | None = None,
) -> bool:
    """Verify a short-lived, purpose-bound avatar URL signature."""
    rel = (relative_path or "").replace("\\", "/").lstrip("/")
    if not rel or exp is None or not sig or not isinstance(sig, str):
        return False

    current = int(time.time()) if now is None else int(now)
    if int(exp) <= current:
        return False

    payload = f"avatar:{rel}:{int(exp)}".encode("utf-8")
    expected = hmac.new(_derive_avatar_signing_key(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)
