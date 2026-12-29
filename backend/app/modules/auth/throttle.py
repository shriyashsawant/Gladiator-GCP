"""Limit login attempts within this process; production also needs a shared limit."""

from collections import deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException

_attempts: deque[float] = deque()
_lock = Lock()
LIMIT = 20
WINDOW_SECONDS = 60


def check_login_rate() -> None:
    """Count all attempts together, including successful and unknown usernames."""
    now = monotonic()
    with _lock:
        while _attempts and _attempts[0] <= now - WINDOW_SECONDS:
            _attempts.popleft()
        if len(_attempts) >= LIMIT:
            raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
        _attempts.append(now)
