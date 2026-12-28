"""Says which failures are worth trying again."""

from langgraph.types import RetryPolicy

from app.errors.domain import AppError


def is_temporary(error: Exception) -> bool:
    """Worth trying again: timeouts, dropped connections, server errors. Not our own errors."""
    if isinstance(error, TimeoutError):
        return True
    default = RetryPolicy().retry_on
    assert callable(default)
    return not isinstance(error, AppError) and bool(default(error))
