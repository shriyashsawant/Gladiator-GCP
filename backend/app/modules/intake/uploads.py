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
MAX_ATTACHMENTS = 5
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
        raise AppError(ErrorCode.FILE_TOO_LARGE, "The file exceeds the 10 MB upload limit.", 413)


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
        workflow.forget(case_id, files.save(case_id, stored, data), data=data)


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


def _attachments(message: EmailMessage) -> tuple[dict[str, bytes], list[str]]:
    """(files to keep by stored name, names of the ones left out)."""
    kept: dict[str, bytes] = {}
    skipped: list[str] = []
    count = 0
    for part in message.walk():
        kind = part.get_content_type()
        name = part.get_filename()
        attached = name or part.is_attachment()
        if not attached and kind != "message/rfc822":
            if part.is_multipart() or kind in ("text/plain", "text/html"):
                continue  # MIME wrappers and the message body

        count += 1
        if count > MAX_ATTACHMENTS:
            detail = f"The email exceeds the limit of {MAX_ATTACHMENTS} attachments."
            raise AppError(ErrorCode.INVALID_INPUT, detail, 422)
        if part.is_multipart():
            continue  # forwarded messages are retained in the original email

        name = name or f"inline{mimetypes.guess_extension(kind) or ''}"
        payload = part.get_payload(decode=True)
        data = payload if isinstance(payload, bytes) else b""

        check_size(data)
        if is_allowed(name, data):
            kept[stored_name(name, data)] = data
        else:
            skipped.append(mask(name))
    return kept, skipped


def create_from_eml(name: str, data: bytes, *, user: User | None = None) -> Case:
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

    kept, skipped = _attachments(message)
    return service.create_case(
        new, original=data, attachments=kept, skipped=skipped, message=message, user=user,
    )
