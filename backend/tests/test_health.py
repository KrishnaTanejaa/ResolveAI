"""Tests for /health and /ready endpoints."""

from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db.session import get_db
from app.main import app


def test_health_endpoint(client: TestClient) -> None:
    """GET /health returns 200 with service metadata."""
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "ResolveAI"
    assert "version" in body


def test_readiness_endpoint_success(client: TestClient) -> None:
    """GET /ready returns 200 when PostgreSQL is reachable."""
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_endpoint_unavailable_returns_503() -> None:
    """GET /ready returns HTTP 503 when the database is unavailable."""

    class FailingSession:
        def execute(self, *_args, **_kwargs) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    def override_failing_db() -> Generator[FailingSession, None, None]:
        yield FailingSession()

    app.dependency_overrides[get_db] = override_failing_db
    try:
        with TestClient(app) as failing_client:
            response = failing_client.get("/ready")
        assert response.status_code == 503
        assert response.json()["detail"] == "Database is unavailable"
    finally:
        app.dependency_overrides.clear()
