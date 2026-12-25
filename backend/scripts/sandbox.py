"""Real TCP requests to Uvicorn with isolated PostgreSQL and deterministic service hours."""

import socket
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import Settings
from app.database import make_engine
from app.guardrails import commerce
from app.main import create_app
from app.seed import seed


@contextmanager
def isolated_server(**overrides):
    cfg = Settings(
        simulator_enabled=False,
        delivery_paise=0,
        confirmation_seconds=300,
        jwt_secret=uuid4().hex + uuid4().hex,
        **overrides,
    )
    admin = make_engine(cfg)
    schema = "mcp_test_" + uuid4().hex
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(
        cfg.database_url,
        connect_args={"options": f"-c search_path={schema}"},
        hide_parameters=True,
    )
    try:
        with engine.begin() as conn:
            alembic = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            alembic.attributes["connection"] = conn
            command.upgrade(alembic, "head")
            seed(conn)
        with (
            patch("app.main.make_engine", lambda settings: engine),
            patch.object(
                commerce, "now", lambda: datetime(2026, 12, 24, 14, tzinfo=UTC)
            ),
            socket.socket() as sock,
        ):
            sock.bind(("127.0.0.1", 0))
            base = f"http://127.0.0.1:{sock.getsockname()[1]}"
            cfg.genie_mcp_url = base + "/mcp"
            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(cfg),
                    log_config=None,
                    access_log=False,
                    ws="none",
                    proxy_headers=False,
                )
            )
            thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 40
                while (
                    not server.started
                    and thread.is_alive()
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.05)
                assert server.started
                yield base, cfg
            finally:
                server.should_exit = True
                thread.join(20)
                assert not thread.is_alive()
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
