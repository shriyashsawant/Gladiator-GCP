from collections.abc import Callable
from enum import StrEnum

from fastapi import Depends, Header
from pydantic import BaseModel

from app.core.settings import Settings, get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError


class Role(StrEnum):
    AGENT = "customer_support_agent"
    OFFICER = "dispute_resolution_officer"
    ADMIN = "administrator"


class User(BaseModel):
    user_id: str
    role: Role


DEV_TOKENS = {f"dev-{role.name.lower()}": role for role in Role}


def current_user(
    authorization: str = Header(default=""), settings: Settings = Depends(get_settings)
) -> User:
    token = authorization.removeprefix("Bearer ")
    # Fake tokens exist for local work only, so a deployed service can never accept them.
    dev_allowed = settings.auth_mode == "dev" and settings.app_env == "local"
    if dev_allowed and token in DEV_TOKENS:
        return User(user_id=token, role=DEV_TOKENS[token])
    raise AppError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.", 401)


def require(*roles: Role) -> Callable[[User], User]:
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise AppError(ErrorCode.FORBIDDEN, "Your role cannot do this.", 403)
        return user

    return check
