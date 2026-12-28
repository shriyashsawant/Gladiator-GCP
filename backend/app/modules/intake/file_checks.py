"""Is this file safe to keep? Only the first bytes are checked; reading it is extraction's job."""

from hashlib import sha256
from pathlib import Path

from app.errors.codes import ErrorCode
from app.errors.domain import AppError

MAX_BYTES = 10 * 1024 * 1024
# What each allowed type starts with.
STARTS = {
    ".pdf": b"%PDF-",
    ".docx": b"PK\x03\x04",
    ".png": b"\x89PNG",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".webp": b"RIFF",
    ".txt": b"",
}


def check_size(data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise AppError(ErrorCode.FILE_TOO_LARGE, "Files are limited to 10 MB.", 413)


def is_allowed(name: str, data: bytes) -> bool:
    """A known type, not empty, and the content starts the way that type should."""
    extension = Path(name).suffix.lower()
    return extension in STARTS and bool(data) and data.startswith(STARTS[extension])


def stored_name(name: str, data: bytes) -> str:
    """A name made from the content, so uploaded names cannot clash or escape the folder."""
    return sha256(data).hexdigest()[:16] + Path(name).suffix.lower()
