"""Centralized application configuration using Pydantic Settings."""

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEV_JWT_SECRET = "dev-only-insecure-secret-change-me-32bytes"
_UNSAFE_SECRET_MARKERS = ("change-me", "replace-me", "dev-only", "secret", "example")
_DEV_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


class Settings(BaseSettings):
    """Typed, environment-aware application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Pharmacy Stock & Expiry Monitor"
    environment: Literal["development", "testing", "production"] = "development"
    api_version: str = "1.0.0"
    api_v1_prefix: str = "/api/v1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Optional AI assistant stays disabled by default.
    ai_enabled: bool = False
    default_pharmacy_timezone: str = "Asia/Kolkata"
    default_expiry_urgent_days: int = Field(default=7, ge=1, le=3650)
    default_expiry_warning_days: int = Field(default=30, ge=1, le=3650)
    default_expiry_upcoming_days: int = Field(default=90, ge=1, le=3650)

    # Persistence: SQLite default for local development; PostgreSQL required in production.
    database_url: str = "sqlite:///./pharmacy_dev.db"

    # Security / JWT configuration
    jwt_secret: SecretStr = Field(default=SecretStr(_DEV_JWT_SECRET))
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)

    # Refresh & CSRF cookie configuration
    refresh_cookie_name: str = "pharmacy_refresh_token"
    csrf_cookie_name: str = "pharmacy_csrf_token"
    refresh_cookie_path: str = "/api/v1/auth"
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_secure: bool | None = None

    # Brute-force protection
    max_failed_login_attempts: int = Field(default=5, ge=1, le=20)
    account_lockout_minutes: int = Field(default=15, ge=1, le=1440)

    # CORS allowlist for decoupled frontend (Vite dev & Google Stitch)
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(_DEV_CORS_ORIGINS)
    )

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("api_v1_prefix must start with '/'.")
        return cleaned.rstrip("/") or "/api/v1"

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned.startswith("postgres://"):
            return "postgresql+psycopg://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://"):
            return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        return cleaned

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("cors_allowed_origins JSON must be a list of strings.")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [part.strip() for part in raw.split(",") if part.strip()]
        raise ValueError("Invalid cors_allowed_origins format.")

    @model_validator(mode="after")
    def _validate_environment_policies(self) -> "Settings":
        secret_value = self.jwt_secret.get_secret_value()
        if len(secret_value.encode("utf-8")) < 32:
            raise ValueError("jwt_secret must be at least 32 bytes long.")
        if not (
            self.default_expiry_urgent_days
            <= self.default_expiry_warning_days
            <= self.default_expiry_upcoming_days
        ):
            raise ValueError("Expiry thresholds must satisfy urgent <= warning <= upcoming days.")

        if self.environment == "production":
            lowered = secret_value.lower()
            if secret_value == _DEV_JWT_SECRET or any(
                marker in lowered for marker in _UNSAFE_SECRET_MARKERS
            ):
                raise ValueError(
                    "Production environment requires a strong, non-default JWT_SECRET."
                )
            if self.database_url.lower().startswith("sqlite"):
                raise ValueError(
                    "SQLite is not permitted in production; configure PostgreSQL DATABASE_URL."
                )
            if "cors_allowed_origins" not in self.model_fields_set:
                self.cors_allowed_origins = []
            if "*" in self.cors_allowed_origins:
                raise ValueError("Wildcard '*' CORS origin is not permitted in production.")
        if self.refresh_cookie_samesite == "none" and not self.use_secure_cookies:
            raise ValueError(
                "SameSite=None cookies require Secure cookies (use_secure_cookies=True)."
            )
        return self

    @property
    def is_sqlite(self) -> bool:
        """Return True when the configured database URL targets SQLite."""
        return self.database_url.lower().startswith("sqlite")

    @property
    def use_secure_cookies(self) -> bool:
        """Return True when cookies must carry the Secure attribute."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
