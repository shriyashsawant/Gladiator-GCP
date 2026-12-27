"""Case files: Cloud Storage when a bucket is set, otherwise a local folder."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError

TYPES = {
    ".eml": "message/rfc822",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

IMAGES = (".png", ".jpg", ".jpeg", ".webp")
EMAILS = ("original.eml", "message.txt")  # the email itself; anything else is an attachment


def path_of(case_id: str, name: str) -> str:
    """`cases/{id}/email/…` or `cases/{id}/attachments/…`; refuses anything pointing elsewhere."""
    safe = re.fullmatch(r"[A-Za-z0-9_-]+", case_id) and re.fullmatch(r"[\w .()-]+", name)
    if not safe or name.startswith(".") or Path(name).suffix.lower() not in TYPES:
        raise AppError(ErrorCode.INVALID_INPUT, "That file name or type is not allowed.", 422)
    folder = "email" if name in EMAILS else "attachments"
    return f"cases/{case_id}/{folder}/{name}"


def content_type(name: str) -> str:
    return TYPES[Path(name).suffix.lower()]


@lru_cache
def bucket() -> Any:
    """One client for the life of the app."""
    from google.cloud import storage  # type: ignore[attr-defined]

    return storage.Client().bucket(get_settings().bucket)


def save(case_id: str, name: str, data: bytes) -> str:
    path = path_of(case_id, name)
    if get_settings().bucket:
        bucket().blob(path).upload_from_string(data, content_type=content_type(name))
    else:
        target = Path(get_settings().files_dir) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return path


def read(case_id: str, name: str) -> bytes:
    path = path_of(case_id, name)
    try:
        if get_settings().bucket:
            data: bytes = bucket().blob(path).download_as_bytes()
            return data
        return (Path(get_settings().files_dir) / path).read_bytes()
    except Exception as error:
        if type(error).__name__ in ("NotFound", "FileNotFoundError"):
            raise AppError(ErrorCode.NOT_FOUND, "No such file.", 404) from None
        raise
