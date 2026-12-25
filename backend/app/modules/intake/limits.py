from app.errors.codes import ErrorCode
from app.errors.domain import AppError

MAX_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 5


def invalid_file() -> AppError:
    return AppError(ErrorCode.INVALID_INPUT, "The file type or content is unsupported.", 422)


def too_large() -> AppError:
    return AppError(ErrorCode.FILE_TOO_LARGE, "The upload exceeds file limits.", 413)
