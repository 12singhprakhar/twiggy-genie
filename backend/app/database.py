from sqlalchemy import Engine, create_engine, text

from app.config import Settings


def make_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.pool_size,
        max_overflow=settings.pool_overflow,
        pool_recycle=300,
        pool_timeout=3,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            "prepare_threshold": None,
        },
        hide_parameters=True,
    )


def check_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()
