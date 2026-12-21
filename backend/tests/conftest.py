from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import make_engine
from app.seed import seed


@pytest.fixture(scope="module")
def database():
    engine = make_engine(Settings())
    try:
        with engine.connect() as conn:
            # No public fallback. Roll back DDL and data together at teardown.
            schema = "test_" + uuid4().hex
            conn.execute(sa.text(f"CREATE SCHEMA {schema}"))
            conn.execute(sa.text(f"SET LOCAL search_path TO {schema}"))
            cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            report = seed(conn)
            yield conn, report
            command.downgrade(cfg, "base")
            conn.rollback()
    finally:
        engine.dispose()


@pytest.fixture
def db(database):
    conn, _ = database
    with conn.begin_nested() as savepoint:
        with Session(conn, join_transaction_mode="create_savepoint") as session:
            yield session
        savepoint.rollback()
