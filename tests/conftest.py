"""Shared Pytest fixtures using isolated temporary test databases."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from app.core.config import Settings
from app.db.session import build_engine
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated testing settings backed by a temporary SQLite file."""
    db_file = tmp_path / "test_pharmacy.db"
    return Settings(
        _env_file=None,
        environment="testing",
        database_url=f"sqlite:///{db_file}",
        jwt_secret=SecretStr("test-only-jwt-secret-key-at-least-32-bytes-long"),
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
        ai_enabled=False,
    )


@pytest.fixture
def test_engine(test_settings: Settings) -> Iterator[Engine]:
    """Provide an isolated SQLAlchemy engine disposed after each test."""
    engine = build_engine(test_settings)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def app_instance(test_settings: Settings, test_engine: Engine) -> FastAPI:
    """Create a FastAPI app bound to the isolated test settings and engine."""
    return create_app(settings=test_settings, engine=test_engine)


@pytest.fixture
def client(app_instance: FastAPI) -> Iterator[TestClient]:
    """Provide a FastAPI TestClient executing lifespan hooks."""
    with TestClient(app_instance) as test_client:
        yield test_client
