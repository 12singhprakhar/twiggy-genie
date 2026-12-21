"""Transport-independent password and access token primitives."""

from datetime import datetime, timedelta
from functools import lru_cache
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import Settings

HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, type=Type.ID)
ISSUER = "twiggy-genie"
AUDIENCE = "twiggy-commerce"


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return HASHER.hash(uuid4().hex)


def check_password(encoded: str | None, password: str) -> bool:
    try:
        valid = HASHER.verify(encoded or dummy_hash(), password)
    except (InvalidHashError, VerificationError):
        return False
    return bool(encoded and valid)


def issue_token(settings: Settings, subject: UUID, now: datetime) -> str:
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(subject),
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_minutes),
            "jti": uuid4().hex,
            "purpose": "access",
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def verify_token(settings: Settings, token: str) -> UUID:
    if len(token) > 4096 or not token.isascii():
        raise jwt.InvalidTokenError()
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={
            "require": ["iss", "aud", "sub", "iat", "exp", "jti", "purpose"],
            "strict_aud": True,
        },
    )
    if (
        claims["purpose"] != "access"
        or type(claims["iat"]) is not int
        or type(claims["exp"]) is not int
        or claims["exp"] <= claims["iat"]
    ):
        raise jwt.InvalidTokenError()
    return UUID(claims["sub"])
