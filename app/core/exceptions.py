"""Typed application exceptions mapped consistently to HTTP error envelopes."""

from typing import Any


class AppError(Exception):
    """Base exception for controlled domain, security, and infrastructure errors."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        field_errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.field_errors = field_errors or []


class AuthenticationError(AppError):
    """Raised when credentials are missing or invalid."""

    status_code = 401
    code = "UNAUTHENTICATED"


class InvalidTokenError(AuthenticationError):
    """Raised when a JWT or refresh token is expired, malformed, or revoked."""

    status_code = 401
    code = "INVALID_TOKEN"


class PermissionDeniedError(AppError):
    """Raised when an authenticated actor lacks required permissions."""

    status_code = 403
    code = "PERMISSION_DENIED"


class CsrfValidationError(AppError):
    """Raised when CSRF origin or double-submit token validation fails."""

    status_code = 403
    code = "CSRF_VALIDATION_FAILED"


class ResourceNotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    status_code = 404
    code = "RESOURCE_NOT_FOUND"


class ConflictError(AppError):
    """Raised when an operation violates uniqueness or account-state invariants."""

    status_code = 409
    code = "CONFLICT"


class DomainValidationError(AppError):
    """Raised when a semantic business or password policy rule fails."""

    status_code = 422
    code = "VALIDATION_ERROR"


class DatabaseUnavailableError(AppError):
    """Raised when database connectivity or readiness checks fail."""

    status_code = 503
    code = "DATABASE_UNAVAILABLE"
