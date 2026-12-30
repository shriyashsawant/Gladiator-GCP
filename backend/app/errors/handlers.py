"""Turns errors into replies that never repeat what the customer sent."""

from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors.codes import ErrorCode
from app.errors.domain import AppError


async def handle_app_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, AppError)
    request.state.error = error.code  # for the log line
    body = {
        "code": error.code,
        "message": error.message,
        "request_id": getattr(request.state, "request_id", None) or uuid4().hex,
        "retryable": error.retryable,
    }
    return JSONResponse(body, status_code=error.http_status)


async def handle_invalid_input(request: Request, _: Exception) -> JSONResponse:
    # FastAPI's own message repeats what was sent, which may be a customer's email.
    error = AppError(ErrorCode.INVALID_INPUT, "Check the fields and try again.", 422)
    return await handle_app_error(request, error)


def register_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, handle_invalid_input)
    app.add_exception_handler(AppError, handle_app_error)
