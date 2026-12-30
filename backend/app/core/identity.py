"""Who is calling: the three roles, the sign-in token and the role check on each request."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from fastapi import Depends, Header, Request
from pydantic import BaseModel

from app.core.settings import Settings, get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError

TOKEN_LIFETIME = timedelta(hours=8)


class Role(StrEnum):
    AGENT = "customer_support_agent"
    OFFICER = "dispute_resolution_officer"
    ADMIN = "administrator"


class User(BaseModel):
    user_id: str
    role: Role


def unauthenticated() -> AppError:
    return AppError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.", 401)


def signing_key(settings: Settings) -> str:
    if len(settings.jwt_secret) < 32:
        raise unauthenticated()
    return settings.jwt_secret


def issue_token(user: User, settings: Settings) -> str:
    claims = {"sub": user.user_id, "role": user.role, "exp": datetime.now(UTC) + TOKEN_LIFETIME}
    return jwt.encode(claims, signing_key(settings), algorithm="HS256")


def current_user(
    request: Request,
    authorization: str = Header(default=""),
    settings: Settings = Depends(get_settings),
) -> User:
    token = authorization.removeprefix("Bearer ")
    try:
        claims = jwt.decode(
            token, signing_key(settings), algorithms=["HS256"],
            options={"require": ["exp", "sub", "role"]},
        )
        user = User(user_id=claims["sub"], role=claims["role"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise unauthenticated() from error
    request.state.user = user  # for the log line
    return user


def require(*roles: Role) -> Callable[[User], User]:
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise AppError(ErrorCode.FORBIDDEN, "Your role cannot do this.", 403)
        return user

    return check
