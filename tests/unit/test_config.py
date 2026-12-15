"""Unit tests for Pydantic Settings configuration and production guardrails."""

import pytest
from app.core.config import Settings
from pydantic import SecretStr, ValidationError


def test_development_defaults_load_safely() -> None:
    """Local development settings load with safe defaults and AI disabled."""
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.is_sqlite is True
    assert settings.ai_enabled is False


def test_cors_origins_accepts_comma_separated_string() -> None:
    """CORS_ALLOWED_ORIGINS accepts comma-separated URLs from env files."""
    settings = Settings(
        _env_file=None,
        cors_allowed_origins="http://localhost:3000, https://stitch.example.com ",
    )
    assert settings.cors_allowed_origins == [
        "http://localhost:3000",
        "https://stitch.example.com",
    ]


def test_short_jwt_secret_rejected() -> None:
    """JWT secrets shorter than 32 bytes are rejected in all environments."""
    with pytest.raises(ValidationError, match="32 bytes"):
        Settings(_env_file=None, jwt_secret=SecretStr("too-short"))


def test_production_rejects_default_or_unsafe_jwt_secret() -> None:
    """Production mode refuses placeholder or default JWT secrets."""
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+psycopg://user:pass@db:5432/pharmacy",
            jwt_secret=SecretStr("dev-only-insecure-secret-change-me-32bytes"),
        )


def test_production_rejects_sqlite_database() -> None:
    """Production mode rejects SQLite URLs and enforces PostgreSQL."""
    with pytest.raises(ValidationError, match="SQLite"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="sqlite:///./prod.db",
            jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
        )


def test_production_rejects_wildcard_cors() -> None:
    """Production mode rejects wildcard CORS origins."""
    with pytest.raises(ValidationError, match="CORS"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql+psycopg://user:pass@db:5432/pharmacy",
            jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
            cors_allowed_origins=["*"],
        )


def test_valid_production_configuration_succeeds() -> None:
    """Valid PostgreSQL + strong secret + explicit CORS passes validation."""
    settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://user:pass@db:5432/pharmacy",
        jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
        cors_allowed_origins=["https://app.pharmacy.example"],
    )
    assert settings.environment == "production"
    assert settings.is_sqlite is False


def test_development_defaults_include_vite_localhost_and_127_origins() -> None:
    """Development mode allows localhost and 127.0.0.1 Vite origins by default."""
    settings = Settings(_env_file=None)
    assert "http://localhost:5173" in settings.cors_allowed_origins
    assert "http://127.0.0.1:5173" in settings.cors_allowed_origins


def test_production_does_not_inherit_development_cors_origins() -> None:
    """Production mode does not silently trust local dev origins when unset."""
    settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://user:pass@db:5432/pharmacy",
        jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
    )
    assert settings.cors_allowed_origins == []


def test_postgres_url_normalizes_to_psycopg_driver() -> None:
    """Managed Postgres URLs normalize to psycopg v3 dialect automatically."""
    s1 = Settings(
        _env_file=None,
        environment="production",
        database_url="postgres://user:pass@db.example.com:5432/pharma?sslmode=require",
        jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
    )
    s2 = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql://user:pass@db.example.com:5432/pharma?sslmode=require",
        jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
    )
    expected = "postgresql+psycopg://user:pass@db.example.com:5432/pharma?sslmode=require"
    assert s1.database_url == expected
    assert s2.database_url == expected


def test_samesite_none_requires_secure_cookies() -> None:
    """SameSite=None cookies are rejected unless Secure cookies are enabled."""
    with pytest.raises(ValidationError, match="SameSite=None"):
        Settings(
            _env_file=None,
            environment="development",
            refresh_cookie_samesite="none",
        )

    prod = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://user:pass@db.example.com:5432/pharma",
        jwt_secret=SecretStr("a9f4c8e1d2b7049a8e6c3f1b5d2a7c9e"),
        refresh_cookie_samesite="none",
        cors_allowed_origins=["https://pharma-pulse-web.up.railway.app"],
    )
    assert prod.refresh_cookie_samesite == "none"
    assert prod.use_secure_cookies is True
