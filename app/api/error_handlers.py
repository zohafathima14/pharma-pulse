"""Global exception handlers mapping domain/validation errors to standard envelopes."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import AppError
from app.core.logging import request_id_ctx
from app.schemas.common import ErrorResponse, FieldError

logger = logging.getLogger(__name__)


def _current_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request_id_ctx.get() or "unknown"


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Handle controlled application errors without leaking stack traces."""
    req_id = _current_request_id(request)
    payload = ErrorResponse(
        code=exc.code,
        message=exc.message,
        field_errors=[FieldError(**err) for err in exc.field_errors],
        request_id=req_id,
    )
    return JSONResponse(status_code=exc.status_code, content=payload.model_dump())


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Convert Pydantic/FastAPI validation errors to the standard error envelope."""
    req_id = _current_request_id(request)
    field_errors = [
        FieldError(
            field=".".join(str(part) for part in err.get("loc", ())),
            code=str(err.get("type", "validation_error")).upper(),
            message=str(err.get("msg", "Invalid input.")),
        )
        for err in exc.errors()
    ]
    payload = ErrorResponse(
        code="VALIDATION_ERROR",
        message="Request validation failed.",
        field_errors=field_errors,
        request_id=req_id,
    )
    return JSONResponse(status_code=422, content=payload.model_dump())


async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler returning a generic 500 error while logging correlation ID."""
    req_id = _current_request_id(request)
    logger.exception("Unhandled server exception", extra={"request_id": req_id})
    payload = ErrorResponse(
        code="INTERNAL_ERROR",
        message="An unexpected internal error occurred.",
        field_errors=[],
        request_id=req_id,
    )
    return JSONResponse(status_code=500, content=payload.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Register standard exception handlers on the FastAPI instance."""
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)
