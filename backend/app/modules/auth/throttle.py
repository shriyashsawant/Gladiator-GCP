"""Slows down password guessing: after 20 wrong passwords in a minute, that address must wait.

The count is kept in this process, so each running instance has its own.
"""

from time import monotonic

from fastapi import Request

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError

LIMIT = 20
WINDOW_SECONDS = 60

_failures: dict[str, list[float]] = {}  # address -> times of its wrong passwords


def address(request: Request) -> str:
    """Who is asking. Cloud Run adds the real address at the end of this header."""
    # Behind the gateway that address is the gateway's, so it sends the visitor's separately.
    # Trusted only then: a public backend would let anyone claim any address.
    if get_settings().behind_gateway and (visitor := request.headers.get("x-visitor-address")):
        return visitor
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return forwarded or (request.client.host if request.client else "")


def _recent(who: str) -> list[float]:
    since = monotonic() - WINDOW_SECONDS
    return [time for time in _failures.get(who, []) if time > since]


def check(who: str) -> None:
    if len(_recent(who)) >= LIMIT:
        message = "Too many wrong passwords. Try again in a minute."
        raise AppError(ErrorCode.BUSY, message, 429, retryable=True)


def record_failure(who: str) -> None:
    _failures[who] = [*_recent(who), monotonic()]
