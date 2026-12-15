"""Common API response and error schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class PaginatedResponse[T](BaseModel):
    """Standard paginated collection envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class StatusUpdateRequest(BaseModel):
    """Shared request payload for activating or deactivating a master record."""

    is_active: bool
    reason: str | None = Field(default=None, max_length=500)


class FieldError(BaseModel):
    """Field-level validation or domain error detail."""

    field: str
    code: str
    message: str


class ErrorResponse(BaseModel):
    """Standardized error envelope returned by all error handlers."""

    code: str
    message: str
    field_errors: list[FieldError] = Field(default_factory=list)
    request_id: str


class HealthResponse(BaseModel):
    """Liveness response payload."""

    status: Literal["ok"]
    service: str
    environment: str
    version: str
    timestamp: datetime


class ReadyResponse(BaseModel):
    """Readiness response payload including database verification."""

    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unavailable"]
    timestamp: datetime
