"""The sign-in address."""

from fastapi import APIRouter, Depends

from app.core.settings import Settings, get_settings
from app.modules.auth import service
from app.modules.auth.schemas import Login, Token

router = APIRouter(prefix="/api/login", tags=["auth"])


@router.post("", response_model=Token)
def login(request: Login, settings: Settings = Depends(get_settings)) -> Token:
    return service.login(request, settings)
