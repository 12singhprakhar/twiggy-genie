from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app


def production(**changes):
    options = {
        "app_env": "production",
        "render_external_hostname": "demo.example.org",
        "port": 10012,
        "jwt_secret": "x" * 40,
        "gemini_api_key": "test-only",
        "DATABASE_URL": "postgres://user:test-only@db.example.org/catalog?sslmode=require",
    }
    return Settings(_env_file=None, **(options | changes))


def test_managed_url():
    s = production()
    assert s.database_url.drivername == "postgresql+psycopg"
    assert s.database_url.query["sslmode"] == "verify-full"
    assert s.genie_mcp_url == "http://127.0.0.1:10012/mcp"
    assert "test-only" not in repr(s)
    assert production(genie_mcp_url="https://demo.example.org/mcp").port == 10012


@pytest.mark.parametrize(
    "change",
    [
        {
            "DATABASE_URL": "postgres://user:test-only@db.example.org/catalog?sslmode=disable"
        },
        {"genie_mcp_url": "https://foreign.example.org/mcp"},
        {"genie_mcp_url": "https://demo.example.org/mcp/mcp"},
        {"render_external_hostname": "*"},
        {"log_level": "DEBUG"},
        {"cors_origins": ["http://example.org"]},
    ],
)
def test_fail_closed(change):
    with pytest.raises(ValidationError) as error:
        production(**change)
    assert "test-only" not in str(error.value)


def test_production_boundary(tmp_path: Path):
    (tmp_path / "index.html").write_text("Genie", encoding="utf8")
    (tmp_path / "assets").mkdir()
    cfg = production(web_dist=tmp_path)
    with TestClient(create_app(cfg), base_url="https://demo.example.org") as client:
        assert client.get("/profile").text == "Genie"
        assert client.get("/health").json() == {"status": "ok"}
        assert (
            client.get("/health", headers={"host": "other.example.org"}).status_code
            == 400
        )
        assert (
            client.post(
                "/mcp", headers={"origin": "https://other.example.org"}
            ).status_code
            == 403
        )
        assert client.post("/mcp").status_code == 401
        assert client.get("/mcp/mcp").status_code == 404
        assert client.get("/api/unknown").status_code == 404
        with patch.object(client.app.state.engine, "connect") as conn:
            conn.return_value.__enter__.return_value.scalar.return_value = False
            assert client.get("/ready").status_code == 503
