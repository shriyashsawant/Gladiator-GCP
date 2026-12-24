from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.errors.domain import AppError


async def handle_app_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, AppError)
    body = {
        "code": error.code,
        "message": error.message,
        "request_id": str(uuid4()),
        "retryable": error.retryable,
    }
    return JSONResponse(body, status_code=error.http_status)


def register_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
