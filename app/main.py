"""FastAPI application entry point and factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from app.api.error_handlers import register_exception_handlers
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.db.session import build_engine, create_session_factory

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    engine: Engine | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    owns_engine = engine is None
    db_engine = engine or build_engine(app_settings)
    session_factory = create_session_factory(db_engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting application",
            extra={
                "extra_fields": {
                    "environment": app_settings.environment,
                    "version": app_settings.api_version,
                    "ai_enabled": app_settings.ai_enabled,
                }
            },
        )
        yield
        if owns_engine:
            db_engine.dispose()
        logger.info("Application shutdown complete")

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.api_version,
        openapi_url=f"{app_settings.api_v1_prefix}/openapi.json",
        docs_url=f"{app_settings.api_v1_prefix}/docs",
        redoc_url=f"{app_settings.api_v1_prefix}/redoc",
        lifespan=lifespan,
    )

    application.state.settings = app_settings
    application.state.engine = db_engine
    application.state.session_factory = session_factory

    if app_settings.cors_allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-CSRF-Token",
                "X-Request-Id",
            ],
            expose_headers=["X-Request-Id"],
        )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-Id") or f"req_{uuid4().hex[:16]}"
        request.state.request_id = req_id
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-Id"] = req_id
        return response

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=app_settings.api_v1_prefix)

    return application


app = create_app()
