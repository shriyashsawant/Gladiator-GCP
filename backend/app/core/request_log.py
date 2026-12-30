"""One log line for every API request: who did what, and how it ended.

Cloud Run sends each printed JSON line to Cloud Logging. The same request ID is in the gateway's
line, the backend's line and the error the person sees. Nothing that was sent or returned is
logged: no passwords, tokens, email text, files or replies.
"""

import json
import re
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response

from app.core.settings import get_settings

HEADER = "x-request-id"


def _request_id(request: Request, public: bool) -> str:
    """Behind the gateway, keep its ID. Otherwise make one: a visitor's is never trusted."""
    sent = request.headers.get(HEADER, "")
    if not public and get_settings().behind_gateway and re.fullmatch("[0-9a-f]{32}", sent):
        return sent
    return uuid4().hex


def _write(request: Request, status: int, started: float, failure: str | None) -> None:
    user = getattr(request.state, "user", None)  # set once the person is known
    line = {
        "severity": "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO",
        "message": f"{request.method} {request.scope['path'][:200]} {status}",
        "request_id": request.state.request_id,
        "user": user.user_id if user else None,
        "role": user.role if user else None,
        "case_id": getattr(request.state, "case_id", None) or request.path_params.get("case_id"),
        "status": status,
        "error": failure or getattr(request.state, "error", None),
        "ms": round((time.monotonic() - started) * 1000),
    }
    print(json.dumps({key: value for key, value in line.items() if value is not None}), flush=True)


async def record(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
    public: bool = False,  # true in the gateway, which visitors reach directly
) -> Response:
    path = request.scope["path"]
    if not path.startswith("/api/") or path == "/api/health":  # screen files and health checks
        return await call_next(request)
    request.state.request_id = _request_id(request, public)
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Exception as error:
        # Only the kind of error: its message could repeat what a customer sent.
        _write(request, 500, started, type(error).__name__)
        raise
    _write(request, response.status_code, started, None)
    response.headers[HEADER] = request.state.request_id
    return response
