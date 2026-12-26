from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app import serve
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


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_render_external_url(scheme):
    s = production(
        DATABASE_URL=f"{scheme}://user:pass%40word@dpg-example-a.region-postgres.render.com/catalog"
    )
    assert s.database_url.password == "pass@word"
    assert s.database_url.drivername == "postgresql+psycopg"
    assert s.database_url.query["sslmode"] == "verify-full"


def test_internal_url_diagnostic(capsys):
    with (
        patch.object(
            serve,
            "Settings",
            side_effect=lambda: production(
                DATABASE_URL="postgresql://private:private-value@dpg-example-a/catalog"
            ),
        ),
        patch.object(serve, "release") as release,
        pytest.raises(SystemExit) as failure,
    ):
        serve.main()
    assert failure.value.code == 1
    release.assert_not_called()
    log = capsys.readouterr().err
    assert "render_internal_tls" in log and "External Database URL" in log
    assert not any(
        value in log
        for value in (
            "private",
            "dpg-example",
            "test-only",
            "postgresql://",
            "Traceback",
        )
    )


def test_transient_connection_retry(capsys):
    engine = Mock()
    failure = OperationalError(
        None, None, RuntimeError("connection refused secret-value")
    )
    engine.connect.side_effect = [failure, failure, Mock()]
    with patch.object(serve.time, "sleep") as sleep:
        assert serve.connect(engine)
        assert [entry.args for entry in sleep.call_args_list] == [(1,), (2,)]
    assert "secret-value" not in capsys.readouterr().err
    engine.connect.side_effect = failure
    engine.reset_mock()
    with patch.object(serve.time, "sleep"), pytest.raises(OperationalError):
        serve.connect(engine)
    assert engine.connect.call_count == 3


def test_no_retry_or_bind_on_certificate_error(capsys):
    engine = Mock()
    engine.connect.side_effect = OperationalError(
        None, None, RuntimeError("certificate verify failed private-value")
    )
    with (
        patch.object(serve, "Settings", return_value=production()),
        patch.object(serve, "make_engine", return_value=engine),
        patch.object(serve.uvicorn, "run") as run,
        pytest.raises(SystemExit),
    ):
        serve.main()
    engine.connect.assert_called_once()
    run.assert_not_called()
    log = capsys.readouterr().err
    assert "tls_verification_failed" in log and "private-value" not in log


def test_missing_tables_stop_seed():
    with (
        patch.object(serve, "make_engine"),
        patch.object(serve.command, "upgrade"),
        patch.object(serve, "inspect") as inspector,
        patch.object(serve, "seed") as seed,
        pytest.raises(RuntimeError, match="Incomplete schema"),
    ):
        inspector.return_value.get_table_names.return_value = []
        serve.release(production())
    seed.assert_not_called()


def test_permission_diagnostic():
    error = RuntimeError("private-value")
    error.sqlstate = "42501"
    details = serve.diagnose(OperationalError(None, None, error))
    assert details["reason"] == "insufficient_privileges"
    assert "private-value" not in str(details)


def test_authorized_vercel_origin():
    origin = "https://frontend-fixture.vercel.app"
    cfg = production(cors_origins=[origin])
    with TestClient(create_app(cfg), base_url="https://demo.example.org") as client:
        for path, method in [
            ("/api/auth/login", "POST"),
            ("/api/cart", "GET"),
            ("/api/profile", "PATCH"),
            ("/api/chat", "POST"),
            ("/api/orders/example/stream", "GET"),
            ("/mcp", "POST"),
        ]:
            headers = {
                "Origin": origin,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization,content-type",
            }
            result = client.options(path, headers=headers)
            assert result.status_code == 200
            assert result.headers["access-control-allow-origin"] == origin
            headers["Origin"] = "https://other-fixture.vercel.app"
            assert client.options(path, headers=headers).status_code == 403
        for allowed in (origin, "https://demo.example.org"):
            res = client.get("/health", headers={"Origin": allowed})
            assert res.status_code == 200
            assert res.headers["access-control-allow-origin"] == allowed
        assert (
            client.get(
                "/health", headers={"Host": "frontend-fixture.vercel.app"}
            ).status_code
            == 400
        )
