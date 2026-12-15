"""Security primitives: Argon2id password hashing and JWT token handling."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt.exceptions import InvalidTokenError as PyJWTError
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.exceptions import InvalidTokenError

_password_hasher = PasswordHasher()


class TokenPayload(BaseModel):
    """Validated claims extracted from an access JWT."""

    sub: str
    role: str
    token_type: str = Field(alias="type")
    jti: str
    iat: int
    exp: int


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using Argon2id."""
    if not plain_password or not plain_password.strip():
        raise ValueError("Password must not be empty.")
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against a stored Argon2id hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def create_access_token(
    *,
    subject: str,
    role: str,
    settings: Settings,
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Create a signed JWT access token with explicit expiry and JTI."""
    if not subject or not role:
        raise ValueError("Token subject and role are required.")

    now = datetime.now(UTC)
    expire_at = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))

    claims: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire_at.timestamp()),
    }
    if extra_claims:
        for reserved in ("sub", "role", "type", "jti", "iat", "exp"):
            if reserved in extra_claims:
                raise ValueError(f"Cannot override reserved JWT claim: {reserved}")
        claims.update(extra_claims)

    return jwt.encode(
        claims,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings) -> TokenPayload:
    """Decode and validate a JWT access token, raising InvalidTokenError on failure."""
    if not token or not token.strip():
        raise InvalidTokenError("Authentication token is missing.")

    try:
        raw_payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "role", "type", "jti", "iat", "exp"]},
        )
        payload = TokenPayload.model_validate(raw_payload)
    except (PyJWTError, ValueError) as exc:
        raise InvalidTokenError("Invalid or expired authentication token.") from exc

    if payload.token_type != "access":  # noqa: S105 (JWT token type discriminator, not a secret)
        raise InvalidTokenError("Invalid token type.")

    return payload


def generate_refresh_token() -> str:
    """Generate a cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Hash a refresh token with SHA-256 before database persistence."""
    if not raw_token:
        raise ValueError("Refresh token must not be empty.")
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
