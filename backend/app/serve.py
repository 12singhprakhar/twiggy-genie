"""Single process production entry point with a serialized release transaction."""

import json
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.seed import seed


def release(settings: Settings) -> None:
    engine = make_engine(settings)
    try:
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '30s'"))
            connection.execute(text("SET LOCAL statement_timeout = '120s'"))
            connection.execute(text("SELECT pg_advisory_xact_lock(820521950)"))
            cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
            result = seed(connection)
        print(json.dumps(result, sort_keys=True), flush=True)
    finally:
        engine.dispose()


def main() -> None:
    try:
        settings = Settings()
        release(settings)
        application = create_app(settings)
    except Exception as error:  # noqa: BLE001 - redact all startup errors at process boundary
        print(
            f"Startup failed ({type(error).__name__}). Check settings, database TLS, permissions and catalogue.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    uvicorn.run(
        application,
        host="0.0.0.0",
        port=settings.port,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        timeout_graceful_shutdown=25,
    )


if __name__ == "__main__":
    main()
