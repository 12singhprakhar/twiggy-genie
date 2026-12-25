from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import check_database

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "Database unavailable"}})
def ready(request: Request) -> dict[str, str]:
    try:
        engine = request.app.state.engine
        if request.app.state.settings.app_env == "production":
            with engine.connect() as conn:
                if not conn.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM restaurants) AND EXISTS (SELECT 1 FROM dishes) AND EXISTS (SELECT 1 FROM alembic_version WHERE version_num='0005')"
                    )
                ):
                    raise SQLAlchemyError("Release incomplete")
        else:
            check_database(engine)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ready"}
