from hmac import compare_digest

from app.core.identity import issue_token, unauthenticated
from app.core.settings import Settings
from app.modules.auth import repository
from app.modules.auth.schemas import Login, Token


def login(request: Login, settings: Settings) -> Token:
    expected = settings.demo_password.encode()
    user = repository.find_user(settings.sqlite_path, request.username)
    if not (expected and user and compare_digest(request.password.encode(), expected)):
        raise unauthenticated()
    return Token(access_token=issue_token(user, settings))
