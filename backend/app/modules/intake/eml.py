"""Splits an .eml file into sender, subject, text and attachments, then makes the case."""

import mimetypes
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import Path

from pydantic import ValidationError

from app.core.identity import User
from app.core.masking import mask
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import Case, NewCase
from app.modules.extraction.readers import read_email
from app.modules.intake import service
from app.modules.intake.file_checks import MAX_BYTES, check_size, is_allowed, stored_name

MAX_ATTACHMENTS = 10


def _body(data: bytes) -> str:
    """The email's text, read the same way as when the case is processed."""
    try:
        return "\n".join(text for _, text in read_email(data))
    except (LookupError, ValueError):  # unknown character set
        return ""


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
            body=_body(data).strip()[:20_000] or "(no text)",
        )
    except ValidationError:
        raise AppError(ErrorCode.INVALID_INPUT, "The email has no usable sender.", 422) from None

    kept, names, skipped = _attachments(message)
    automatic = str(message.get("Auto-Submitted", "")).lower().startswith("auto-replied")
    return service.create_case(
        new, original=data, attachments=kept, names=names, skipped=skipped,
        automatic=automatic, user=user,
    )
