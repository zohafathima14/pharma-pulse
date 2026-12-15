"""Liveness and database readiness endpoints."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.init_db import check_database_connection
from app.db.session import get_db
from app.schemas.common import HealthResponse, ReadyResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["System"])


def _get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness health check",
)
def health_check(settings: Settings = Depends(_get_app_settings)) -> HealthResponse:
    """Confirm the API process is running."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
        version=settings.api_version,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse}},
    summary="Readiness check with database verification",
)
def readiness_check(db: Session = Depends(get_db)) -> ReadyResponse | JSONResponse:
    """Verify database connectivity before accepting traffic."""
    now = datetime.now(UTC)
    try:
        check_database_connection(db)
    except SQLAlchemyError:
        logger.warning("Readiness check failed: database unavailable")
        payload = ReadyResponse(
            status="not_ready",
            database="unavailable",
            timestamp=now,
        )
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))

    return ReadyResponse(
        status="ready",
        database="ok",
        timestamp=now,
    )
