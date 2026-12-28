"""Checks a username and password, and gives back a token."""

from hmac import compare_digest

from app.core.identity import Role, User, issue_token, unauthenticated
from app.core.settings import Settings
from app.modules.auth.schemas import Login, Token


def login(request: Login, settings: Settings) -> Token:
    """Three demo users, one for each role. Their passwords come from the settings."""
    users = {
        "agent": (Role.AGENT, settings.agent_password),
        "officer": (Role.OFFICER, settings.officer_password),
        "admin": (Role.ADMIN, settings.admin_password),
    }
    role, expected = users.get(request.username, (None, ""))
    right = compare_digest(request.password.encode(), expected.encode())
    if not (role and expected and right):
        raise unauthenticated()
    return Token(access_token=issue_token(User(user_id=request.username, role=role), settings))
