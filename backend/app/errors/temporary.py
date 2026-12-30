"""Says which failures are worth trying again."""

from langgraph.types import RetryPolicy

from app.errors.codes import ErrorCode
from app.errors.domain import AppError


def is_temporary(error: Exception) -> bool:
    """Only transient provider failures and network errors are worth trying again."""
    if isinstance(error, AppError):
        return error.code is ErrorCode.MODEL_UNAVAILABLE and error.retryable
    if isinstance(error, TimeoutError):
        return True
    default = RetryPolicy().retry_on
    assert callable(default)
    return bool(default(error))
