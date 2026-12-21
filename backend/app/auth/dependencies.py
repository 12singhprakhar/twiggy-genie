from collections.abc import Iterator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer

from app.auth.security import verify_token
from app.config import Settings
from app.models import User


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


Database = Annotated[Session, Depends(get_session)]
Config = Annotated[Settings, Depends(get_settings)]
bearer = HTTPBearer(auto_error=False)


def authenticate(session: Session, settings: Settings, token: str) -> User:
    """Shared REST/MCP boundary. Call once per authenticated request."""
    try:
        subject = verify_token(settings, token)
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise HTTPException(
            401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}
        ) from None
    user = session.scalar(
        select(User)
        .options(defer(User.password_hash, raiseload=True))
        .where(
            User.id == subject,
            or_(User.expires_at.is_(None), User.expires_at > func.clock_timestamp()),
        )
    )
    if user is None:
        raise HTTPException(
            401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


def current_user(
    request: Request,
    db: Database,
    settings: Config,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None or len(request.headers.getlist("authorization")) != 1:
        raise HTTPException(
            401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"}
        )
    return authenticate(db, settings, credentials.credentials)


Principal = Annotated[User, Depends(current_user)]
