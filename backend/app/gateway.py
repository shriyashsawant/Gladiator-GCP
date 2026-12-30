"""The public door: it serves the screen and passes only these requests to the private backend.

Run it from the same image as the backend:  uvicorn app.gateway:app
It needs BACKEND_URL. It holds no passwords and has no access to the database or the files.
"""

import os
import re
import time
from functools import lru_cache, partial
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from app.core.request_log import HEADER, record
from app.core.safety import protect
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.errors.handlers import register_handlers

# Every request the screen makes. Anything else stops here.
ALLOWED = (
    ("POST", "/api/login"),
    ("GET", "/api/cases"),
    ("POST", "/api/cases"),
    ("POST", "/api/cases/eml"),
    ("GET", "/api/cases/{}"),
    ("GET", "/api/cases/{}/history"),
    ("GET", "/api/cases/{}/files/{}"),
    ("POST", "/api/cases/{}/documents"),
    ("POST", "/api/cases/{}/process"),
    ("POST", "/api/cases/{}/reviews"),
    ("POST", "/api/cases/{}/restore"),
    ("POST", "/api/admin/sops/reindex"),
    ("GET", "/api/admin/cases/{}/history"),
    ("GET", "/api/admin/audit-events"),
)
SENT_ON = ("authorization", "content-type")  # no other header of the visitor's is passed on
SENT_BACK = ("content-type", "content-disposition")
TIMEOUT_SECONDS = 130  # a little longer than the backend's own limit


def allowed(method: str, path: str) -> bool:
    if {".", ".."} & set(path.split("/")):  # these would change the address after the check
        return False
    return any(
        method == verb and re.fullmatch(shape.replace("{}", "[^/]+"), path)
        for verb, shape in ALLOWED
    )


@lru_cache(maxsize=1)
def _identity_token(audience: str, _window: int) -> str:
    """Proves to the private backend that this is the gateway. Google's lasts one hour."""
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2 import id_token

    token: str = id_token.fetch_id_token(GoogleRequest(), audience)  # type: ignore[no-untyped-call]
    return token


async def _headers(request: Request, backend: str) -> dict[str, str]:
    headers = {name: request.headers[name] for name in SENT_ON if name in request.headers}
    # Cloud Run adds the visitor's real address at the end. The login limit needs it.
    visitor = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    headers["x-visitor-address"] = visitor or (request.client.host if request.client else "")
    headers[HEADER] = request.state.request_id  # the backend logs the same ID
    if backend.startswith("https://"):  # on a laptop the backend asks for no identity
        token = await run_in_threadpool(_identity_token, backend, int(time.time() // 3000))
        # Its own header, so the person's sign-in token in Authorization is left alone.
        headers["x-serverless-authorization"] = f"Bearer {token}"
    return headers


def create_gateway(backend: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(protect)
    app.middleware("http")(partial(record, public=True))
    register_handlers(app)
    client = httpx.AsyncClient(base_url=backend, transport=transport, timeout=TIMEOUT_SECONDS)

    async def forward(request: Request) -> Response:
        path = request.scope["path"]  # url.path would cut a file name at "#" or "?"
        if not allowed(request.method, path):
            raise AppError(ErrorCode.NOT_FOUND, "Not found.", 404)
        try:
            reply = await client.request(
                request.method,
                quote(path),
                params=request.url.query or None,
                content=await request.body(),
                headers=await _headers(request, backend),
            )
        except httpx.HTTPError:
            message = "The service is not available. Try again."
            raise AppError(ErrorCode.BUSY, message, 503, True) from None
        kept = {name: reply.headers[name] for name in SENT_BACK if name in reply.headers}
        return Response(reply.content, reply.status_code, kept)

    every = ["GET", "POST", "PUT", "PATCH", "DELETE"]
    app.add_api_route("/api/{rest:path}", forward, methods=every)
    static = Path(os.environ.get("STATIC_DIR", "static"))
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


app = create_gateway(os.environ.get("BACKEND_URL", ""))
