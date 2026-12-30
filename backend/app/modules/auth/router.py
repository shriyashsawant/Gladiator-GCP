"""The sign-in address."""

from fastapi import APIRouter, Depends, Request

from app.core.identity import current_user
from app.core.settings import Settings, get_settings
from app.errors.domain import AppError
from app.modules.auth import service, throttle
from app.modules.auth.schemas import Login, Token

router = APIRouter(prefix="/api/login", tags=["auth"])


@router.post("", response_model=Token)
def login(request: Login, http: Request, settings: Settings = Depends(get_settings)) -> Token:
    who = throttle.address(http)
    throttle.check(who)
    try:
        token = service.login(request, settings)
    except AppError:
        throttle.record_failure(who)
        raise
    # Logged only after the password was right: a wrong name field could hold anything.
    current_user(http, f"Bearer {token.access_token}", settings)
    return token
