"""The application's own errors."""

from app.errors.codes import ErrorCode


class ReviewRequired(Exception):
    """Stop automatic classification without exposing the input or model response."""


class AppError(Exception):
    def __init__(
        self, code: ErrorCode, message: str, http_status: int, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable
