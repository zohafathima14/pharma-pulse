"""Unit tests for Argon2id password hashing and JWT token utilities."""

from datetime import timedelta

import jwt
import pytest
from app.core.config import Settings
from app.core.exceptions import InvalidTokenError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from pydantic import SecretStr


@pytest.fixture
def sec_settings() -> Settings:
    """Return isolated settings for security unit tests."""
    return Settings(
        _env_file=None,
        environment="testing",
        jwt_secret=SecretStr("unit-test-jwt-secret-key-minimum-32-bytes"),
        access_token_expire_minutes=15,
    )


def test_password_hash_and_verify_argon2id() -> None:
    """Password hashing produces Argon2id digest and verifies matching password."""
    hashed = hash_password("StrongPharmacyPass!2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPharmacyPass!2026", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_verify_password_handles_malformed_hash_safely() -> None:
    """Malformed or empty hashes return False instead of raising."""
    assert verify_password("anything", "not-a-valid-argon2-hash") is False
    assert verify_password("", "$argon2id$v=19$m=65536,t=3,p=4$invalid") is False


def test_empty_password_hash_rejected() -> None:
    """Empty or whitespace-only passwords cannot be hashed."""
    with pytest.raises(ValueError, match="empty"):
        hash_password("   ")


def test_jwt_creation_and_validation(sec_settings: Settings) -> None:
    """Created access JWT decodes with expected subject, role, and token type."""
    token = create_access_token(
        subject="user-123",
        role="MANAGER",
        settings=sec_settings,
    )
    payload = decode_access_token(token, sec_settings)
    assert payload.sub == "user-123"
    assert payload.role == "MANAGER"
    assert payload.token_type == "access"
    assert payload.jti


def test_expired_jwt_is_rejected(sec_settings: Settings) -> None:
    """Expired JWT tokens raise InvalidTokenError."""
    token = create_access_token(
        subject="user-123",
        role="STAFF",
        settings=sec_settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, sec_settings)


def test_tampered_or_malformed_jwt_is_rejected(sec_settings: Settings) -> None:
    """Malformed tokens and tokens signed with a wrong secret are rejected."""
    with pytest.raises(InvalidTokenError):
        decode_access_token("not.a.jwt", sec_settings)

    other_settings = Settings(
        _env_file=None,
        environment="testing",
        jwt_secret=SecretStr("different-jwt-secret-key-minimum-32-bytes"),
    )
    foreign_token = create_access_token(
        subject="user-123",
        role="ADMIN",
        settings=other_settings,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(foreign_token, sec_settings)


def test_wrong_token_type_is_rejected(sec_settings: Settings) -> None:
    """Tokens with non-access type claim are rejected."""
    forged_type_token = jwt.encode(
        {
            "sub": "user-123",
            "role": "ADMIN",
            "type": "refresh",
            "jti": "abc",
            "iat": 1700000000,
            "exp": 9999999999,
        },
        sec_settings.jwt_secret.get_secret_value(),
        algorithm=sec_settings.jwt_algorithm,
    )
    with pytest.raises(InvalidTokenError, match="type"):
        decode_access_token(forged_type_token, sec_settings)


def test_refresh_token_generation_and_hashing() -> None:
    """Refresh tokens are unique and deterministically SHA-256 hashed."""
    raw_1 = generate_refresh_token()
    raw_2 = generate_refresh_token()
    assert raw_1 != raw_2
    assert len(raw_1) >= 40
    assert len(hash_refresh_token(raw_1)) == 64
    assert hash_refresh_token(raw_1) == hash_refresh_token(raw_1)
