"""Password Hashing Utility.

Provides bcrypt-based password hashing and verification.
"""

import re
import bcrypt

MAX_BCRYPT_BYTES = 72
BCRYPT_ROUNDS = 12
_PASSWORD_SPECIAL_RE = re.compile(r"[!@#$%^&*(),.?\":{}|<>\-_\+=\[\]\\/;'~`]")


def validate_password_strength(password: str) -> str:
    """Validate password complexity and bcrypt 72-byte UTF-8 ceiling."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password.encode("utf-8")) > MAX_BCRYPT_BYTES:
        raise ValueError("Password must not exceed 72 bytes.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one number.")
    if not _PASSWORD_SPECIAL_RE.search(password):
        raise ValueError("Password must contain at least one special character.")
    return password


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a hashed password using constant-time bcrypt."""
    if not plain_password or not hashed_password:
        return False
    plain_bytes = plain_password.encode("utf-8")
    if len(plain_bytes) > MAX_BCRYPT_BYTES:
        return False
    try:
        return bcrypt.checkpw(plain_bytes, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt (cost factor 12) with a unique CSPRNG salt."""
    pw_bytes = password.encode("utf-8")
    if len(pw_bytes) > MAX_BCRYPT_BYTES:
        raise ValueError("Password exceeds maximum length of 72 bytes.")
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8")
