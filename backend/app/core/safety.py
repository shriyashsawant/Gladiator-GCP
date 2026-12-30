"""Protection for every request, because the address is public."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.errors.handlers import handle_app_error

# The largest upload is one file of 10 MiB, plus the form around it.
MAX_REQUEST_BYTES = 11 * 1024 * 1024

# Tell the browser: no guessing file types, no framing, HTTPS only, and send no address onwards.
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
}


def _too_large(request: Request) -> bool:
    """Also true for a body sent without its size, which could be any size."""
    if "transfer-encoding" in request.headers:
        return True
    return int(request.headers.get("content-length", 0)) > MAX_REQUEST_BYTES


async def protect(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if _too_large(request):
        error = AppError(ErrorCode.FILE_TOO_LARGE, "The request is too large.", 413)
        response: Response = await handle_app_error(request, error)
    else:
        response = await call_next(request)
    response.headers.update(HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # case data is not kept by the browser
    return response
