from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import Config, Database, Principal
from app.auth.limits import throttle
from app.auth.security import HASHER, check_password, issue_token
from app.models import User
from app.schemas.accounts import (
    Credentials,
    Evaluation,
    Identity,
    ProfileInput,
    ProfilePatch,
    ProfileView,
    Signup,
    Token,
)
from app.services.accounts import attach_profile, patch_profile, view_profile

router = APIRouter(prefix="/api", tags=["Accounts"])


@router.post("/auth/signup", status_code=201, dependencies=[Depends(throttle)])
def signup(body: Signup, db: Database, settings: Config) -> Token:
    user = User(
        kind="regular",
        email=body.email,
        password_hash=HASHER.hash(body.password.get_secret_value()),
    )
    try:
        attach_profile(db, user, body.profile)
        token = issue_token(settings, user.id, datetime.now(UTC))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_users_email"
        ):
            raise HTTPException(409, "Account already exists") from None
        raise
    return Token(token=token)


@router.post("/auth/login", dependencies=[Depends(throttle)])
def login(body: Credentials, db: Database, settings: Config) -> Token:
    row = db.execute(
        select(User.id, User.password_hash).where(
            User.kind == "regular", User.email == body.email
        )
    ).one_or_none()
    db.rollback()
    valid = check_password(
        row.password_hash if row else None, body.password.get_secret_value()
    )
    if not valid or row is None:
        raise HTTPException(
            401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"}
        )
    return Token(token=issue_token(settings, row.id, datetime.now(UTC)))


@router.post("/eval/token", dependencies=[Depends(throttle)])
def evaluation(body: Evaluation, db: Database, settings: Config) -> Token:
    now = datetime.now(UTC)
    user = User(
        kind="eval", expires_at=now + timedelta(minutes=settings.access_token_minutes)
    )
    profile = ProfileInput(
        city=body.city,
        diet=body.diet,
        allergens=body.allergens,
        default_budget_paise=body.budget * 100 if body.budget is not None else None,
    )
    attach_profile(db, user, profile)
    token = issue_token(settings, user.id, now)
    db.commit()
    return Token(token=token)


@router.get("/auth/me")
def me(user: Principal) -> Identity:
    return Identity(id=user.id, email=user.email, kind=user.kind)


@router.get("/profile")
def profile(user: Principal, db: Database) -> ProfileView:
    return view_profile(db, user)


@router.patch("/profile")
def edit(body: ProfilePatch, user: Principal, db: Database) -> ProfileView:
    return patch_profile(db, user, body)
