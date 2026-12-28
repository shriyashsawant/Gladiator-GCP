"""Uploads: check type and size, keep the file, note its path on the case.

Only the first bytes are checked here. Reading the content safely is the extract step's job.
"""

import mimetypes
import re
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from hashlib import sha256
from html import unescape
from pathlib import Path

from pydantic import ValidationError

from app.core.identity import User
from app.core.masking import mask
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.schemas import DECIDED, Case, NewCase
from app.modules.cases.service import find, require_viewer
from app.modules.intake import service
from app.modules.workflow import service as workflow

MAX_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 10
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


# ---- Checking one file ----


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


# ---- A file added to a case ----


def add_document(case_id: str, user: User, name: str, data: bytes) -> None:
    check_size(data)
    if not is_allowed(name, data):
        message = "Only PDF, DOCX, text and image files are accepted."
        raise AppError(ErrorCode.INVALID_INPUT, message, 422)

    case = find(case_id)
    require_viewer(case, user)
    if case["status"] in DECIDED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)

    stored = stored_name(name, data)
    if files.path_of(case_id, stored) not in case.get("files", []):  # same file sent twice
        workflow.forget(case_id, files.save(case_id, stored, data), mask(name))


# ---- Reading an .eml file ----


def _body(message: EmailMessage) -> str:
    """The plain text, or the HTML with its tags removed."""
    part = message.get_body(("plain", "html"))
    if part is None:
        return ""
    try:
        text = str(part.get_content())
    except (LookupError, ValueError):  # unknown character set
        return ""
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?is)<(script|style).*?</\1>|<[^>]+>", " ", text)
        text = unescape(text)
    return text


def _is_attachment(part: EmailMessage) -> bool:
    """A file sent with the email, not the message text or its wrappers."""
    if part.is_multipart():
        return False
    body = part.get_content_type() in ("text/plain", "text/html")
    return bool(part.get_filename()) or part.is_attachment() or not body


def _attachments(message: EmailMessage) -> tuple[dict[str, bytes], dict[str, str], list[str]]:
    """(files to keep by stored name, their real names, names of the ones left out)."""
    kept: dict[str, bytes] = {}
    names: dict[str, str] = {}
    skipped: list[str] = []
    parts = [part for part in message.walk() if _is_attachment(part)]
    if len(parts) > MAX_ATTACHMENTS:
        limit = f"An email can have at most {MAX_ATTACHMENTS} attachments."
        detail = f"{limit} This one has {len(parts)}."
        raise AppError(ErrorCode.INVALID_INPUT, detail, 422)

    for part in parts:
        kind = part.get_content_type()
        name = part.get_filename() or f"inline{mimetypes.guess_extension(kind) or ''}"
        payload = part.get_payload(decode=True)
        data = payload if isinstance(payload, bytes) else b""

        if len(data) <= MAX_BYTES and is_allowed(name, data):
            kept[stored_name(name, data)] = data
            names[stored_name(name, data)] = mask(name)
        else:
            skipped.append(mask(name))
    return kept, names, skipped


def create_from_eml(name: str, data: bytes, user: User | None = None) -> Case:
    """One case per email. The original is kept, so nothing left out here is lost."""
    check_size(data)
    if Path(name).suffix.lower() != ".eml" or not data:
        raise AppError(ErrorCode.INVALID_INPUT, "Upload an .eml file.", 422)

    message = BytesParser(policy=policy.default).parsebytes(data)
    try:
        new = NewCase(
            sender=parseaddr(str(message.get("From", "")))[1],
            subject=" ".join(str(message.get("Subject", "")).split())[:200] or "(no subject)",
            body=_body(message).strip()[:20_000] or "(no text)",
        )
    except ValidationError:
        raise AppError(ErrorCode.INVALID_INPUT, "The email has no usable sender.", 422) from None

    kept, names, skipped = _attachments(message)
    automatic = str(message.get("Auto-Submitted", "")).lower().startswith("auto-replied")
    return service.create_case(
        new, original=data, attachments=kept, names=names, skipped=skipped,
        automatic=automatic, user=user,
    )
