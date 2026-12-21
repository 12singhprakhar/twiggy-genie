from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(
        _env_file=None,
        postgres_user="test",
        postgres_db="test",
        postgres_password="test-only",
        jwt_secret="unit-test-only-" * 3,
        cors_origins=["http://localhost:5173"],
    )
    with TestClient(create_app(settings)) as session:
        yield session


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready(client):
    with patch("app.api.health.check_database") as check:
        response = client.get("/ready")
        check.assert_called_once_with(client.app.state.engine)
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_database_outage(client):
    with patch("app.api.health.check_database", side_effect=SQLAlchemyError("private")):
        response = client.get("/ready")
        assert client.get("/health").status_code == 200
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "private" not in response.text


def test_cors(client):
    origin = "http://localhost:5173"
    header = "access-control-allow-origin"
    assert client.get("/health", headers={"Origin": origin}).headers[header] == origin
    assert (
        header
        not in client.get("/health", headers={"Origin": "https://example.org"}).headers
    )


def test_unknown_route(client):
    assert client.get("/missing").json()["error"]["code"] == "HTTP_404"


def test_invalid_settings():
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, postgres_port=70000, postgres_password="")
    assert {"postgres_port", "postgres_password"} <= {
        item["loc"][0] for item in error.value.errors()
    }
