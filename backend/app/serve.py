"""Single process production entry point with a serialized release transaction."""

import json
import re
import sys
import time
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import Base
from app.seed import InvalidBatch, seed

SQL_ERRORS = {
    "28P01": "authentication_failed",
    "28000": "authentication_or_access_denied",
    "3D000": "database_missing",
    "42501": "insufficient_privileges",
    "42P01": "table_missing",
    "55P03": "lock_timeout",
    "57014": "statement_cancelled",
    "53300": "connection_limit",
    "57P03": "database_starting",
    "08001": "connection_failed",
    "08006": "connection_lost",
}


def diagnose(error: Exception) -> dict:
    """Only emit known labels. Even driver exception messages may contain credentials."""
    cause = getattr(error, "orig", error)
    details = {
        "exception": type(error).__name__,
        "driver_exception": type(cause).__name__,
    }
    state = getattr(cause, "sqlstate", None)
    if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
        details["sqlstate"] = state
    reason = SQL_ERRORS.get(state, "unexpected_failure")
    if isinstance(error, ValidationError):
        codes = {
            item["type"]
            for item in error.errors(include_input=False, include_context=False)
        }
        reason = "invalid_settings"
        if "render_internal_tls" in codes:
            reason = "render_internal_tls"
            details["action"] = (
                "Set DATABASE_URL to Render's External Database URL. Internal TLS cannot support verify-full."
            )
    elif isinstance(error, InvalidBatch):
        reason = "invalid_catalogue"
    elif isinstance(error, FileNotFoundError):
        reason = "missing_file"
    elif isinstance(error, OperationalError):
        message = str(cause).lower()
        for label, markers in (
            (
                "tls_verification_failed",
                ("certificate", "sslrootcert", "does not support ssl"),
            ),
            (
                "authentication_failed",
                ("password authentication failed", "no password supplied"),
            ),
            ("access_denied", ("pg_hba.conf",)),
            (
                "dns_failed",
                (
                    "resolve host",
                    "translate host",
                    "name resolution",
                    "name or service not known",
                ),
            ),
            ("connection_refused", ("connection refused",)),
            ("connection_timeout", ("timeout expired", "connection timed out")),
            ("database_starting", ("database system is starting up",)),
            ("connection_limit", ("too many clients", "remaining connection slots")),
        ):
            if any(marker in message for marker in markers):
                reason = label
                break
    return {**details, "reason": reason}


def log(stage: str, **fields) -> None:
    print(
        json.dumps({"event": "startup", "stage": stage, **fields}),
        file=sys.stderr,
        flush=True,
    )


def connect(engine: Engine) -> Connection:
    for attempt in range(1, 4):
        log("connect", attempt=attempt)
        try:
            return engine.connect()
        except OperationalError as error:
            details = diagnose(error)
            if attempt == 3 or details["reason"] not in {
                "connection_limit",
                "database_starting",
                "connection_failed",
                "connection_lost",
                "connection_refused",
                "connection_timeout",
                "dns_failed",
            }:
                raise
            log("retry", delay_seconds=attempt, **details)
            time.sleep(attempt)
    raise AssertionError("Unreachable")


def release(settings: Settings) -> None:
    engine = make_engine(settings)
    try:
        with connect(engine) as connection, connection.begin():
            log("release_lock")
            connection.execute(text("SET LOCAL lock_timeout = '30s'"))
            connection.execute(text("SET LOCAL statement_timeout = '120s'"))
            connection.execute(text("SELECT pg_advisory_xact_lock(820521950)"))
            log("migrate")
            cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
            log("schema_check")
            missing = set(Base.metadata.tables) - set(
                inspect(connection).get_table_names()
            )
            if missing:
                log("schema_incomplete", missing=sorted(missing))
                raise RuntimeError("Incomplete schema")
            log("seed")
            result = seed(connection)
            log("commit")
        log("release_complete", **result)
    finally:
        engine.dispose()


def main() -> None:
    try:
        log("settings")
        settings = Settings()
        log("database_engine")
        release(settings)
        log("application")
        application = create_app(settings)
    except Exception as error:  # noqa: BLE001 - redact all startup errors at process boundary
        log("failed", **diagnose(error))
        raise SystemExit(1) from None
    log("bind", port=settings.port)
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
