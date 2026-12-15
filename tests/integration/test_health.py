"""Integration tests for FastAPI startup, health, readiness, and error handling."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError


def test_health_endpoint_returns_ok_and_request_id(client: TestClient) -> None:
    """GET /api/v1/health returns liveness metadata and echoes/sets X-Request-Id."""
    response = client.get("/api/v1/health", headers={"X-Request-Id": "req-test-001"})
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "req-test-001"

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Pharmacy Stock & Expiry Monitor"
    assert body["environment"] == "testing"
    assert body["version"] == "1.0.0"
    assert "timestamp" in body


def test_readiness_endpoint_succeeds_when_db_is_reachable(client: TestClient) -> None:
    """GET /api/v1/ready returns 200 ready when database query succeeds."""
    response = client.get("/api/v1/ready")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ready"
    assert body["database"] == "ok"
    assert "timestamp" in body


def test_readiness_endpoint_returns_503_when_db_is_unavailable(
    app_instance: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/ready returns 503 when database connectivity fails."""

    def _raise_db_error(_db) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr("app.api.v1.health.check_database_connection", _raise_db_error)

    with TestClient(app_instance) as test_client:
        response = test_client.get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["database"] == "unavailable"


def test_openapi_schema_exposed_under_v1(client: TestClient) -> None:
    """OpenAPI schema is generated under /api/v1/openapi.json."""
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/ready" in schema["paths"]
