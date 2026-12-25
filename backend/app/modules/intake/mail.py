"""Parse the untrusted MIME envelope without running extraction or loading remote content."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from hashlib import sha256
from pathlib import PurePosixPath

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import NewCase
from app.modules.intake.documents import (
    Document,
    check_size,
    validate_document,
)
from app.modules.intake.limits import MAX_ATTACHMENTS, MAX_BYTES, invalid_file, too_large
from app.modules.intake.service import validate_submission
from app.modules.intake.text import body_text

_MAIL_TYPES = {None, "message/rfc822", "application/octet-stream"}
_MULTIPART = {"multipart/mixed", "multipart/alternative", "multipart/related"}
_TEXT = {"text/plain", "text/html"}
_INLINE = {"image/png": "inline.png", "image/jpeg": "inline.jpg", "image/webp": "inline.webp"}
_TRANSFER = {"7bit", "8bit", "binary", "base64", "quoted-printable"}
_IDS = re.compile(r"<[^\s<>@]{1,128}@[^\s<>@]{1,128}>")


@dataclass(frozen=True, slots=True)
class Mail:
    submission: NewCase
    documents: list[Document]
    identifiers: dict[str, list[str]]


def _invalid_mail() -> AppError:
    return AppError(ErrorCode.INVALID_INPUT, "The email is malformed or unsupported.", 422)


def _check_part(part: EmailMessage) -> None:
    if part.defects or part.get_content_disposition() not in {None, "attachment", "inline"}:
        raise _invalid_mail()
    for header in ("Content-Type", "Content-Transfer-Encoding", "Content-Disposition"):
        values = part.get_all(header, [])
        if len(values) > 1 or any(getattr(value, "defects", ()) for value in values):
            raise _invalid_mail()


def _decode(part: EmailMessage) -> bytes:
    encoding = str(part.get("Content-Transfer-Encoding", "7bit")).lower()
    if encoding not in _TRANSFER:
        raise _invalid_mail()
    if encoding == "quoted-printable":
        payload = str(part.get_payload())
        if re.search(r"=(?![0-9a-fA-F]{2}|\r?\n)", payload):
            raise _invalid_mail()
    raw = part.get_payload(decode=True)
    if not isinstance(raw, bytes) or part.defects:
        raise _invalid_mail()
    return raw


def _parse_mime(raw: bytes) -> EmailMessage:
    # Bound header parsing and line-object allocation even for messages below the byte limit.
    if raw.count(b"\n") > 200_000 or raw.count(b"\r") > 200_000:
        raise too_large()
    if not re.search(rb"\r?\n\r?\n|\r\r", raw[:65536]):
        raise _invalid_mail()
    # Stop excessively nested messages during parsing, before walking the resulting tree.
    count = 0

    def new_part(policy: policy.Policy[EmailMessage]) -> EmailMessage:
        nonlocal count
        count += 1
        if count > 40:
            raise too_large()
        return EmailMessage(policy=policy)

    bounded = policy.default.clone(message_factory=new_part)
    return BytesParser(policy=bounded).parsebytes(raw)


def _leaves(message: EmailMessage) -> Iterator[EmailMessage]:
    for part in message.walk():
        _check_part(part)
        if part.is_multipart():
            if (part.get_content_type() not in _MULTIPART
                    or part.get_filename() or part.is_attachment()):
                raise _invalid_mail()
        else:
            yield part


def _parts(message: EmailMessage) -> tuple[str, list[Document]]:
    documents: list[Document] = []
    bodies: dict[str, str] = {}
    total = 0
    for part in _leaves(message):
        kind = part.get_content_type()
        data = _decode(part)
        total += len(data)
        if total > MAX_BYTES:
            raise too_large()
        filename = part.get_filename()
        if kind in _TEXT and not filename and not part.is_attachment():
            if kind in bodies:
                raise _invalid_mail()
            bodies[kind] = data.decode(part.get_content_charset() or "ascii")
            continue
        if len(documents) >= MAX_ATTACHMENTS:
            raise too_large()
        if not filename and part.get("Content-ID") and not part.is_attachment():
            filename = _INLINE.get(kind)
        document = validate_document(filename, kind, data)
        total += document.expanded_size - len(data)
        if total > MAX_BYTES:
            raise too_large()
        documents.append(document)
    return body_text(bodies), documents


def _identifiers(message: EmailMessage) -> dict[str, list[str]]:
    # Retain matching keys without copying arbitrary header text into Firestore.
    identifiers: dict[str, list[str]] = {}
    for header in ("Message-ID", "In-Reply-To", "References"):
        values = message.get_all(header, [])
        if len(values) > 1:
            raise _invalid_mail()
        if not values:
            continue
        value = str(values[0])
        tokens = _IDS.findall(value)
        if len(value) > 4096 or len(tokens) > 20 or _IDS.sub("", value).strip():
            raise _invalid_mail()
        if header == "Message-ID" and len(tokens) != 1:
            raise _invalid_mail()
        identifiers[header.lower()] = [sha256(token.encode()).hexdigest() for token in tokens]
    return identifiers


def parse_email(filename: str | None, declared: str | None, raw: bytes) -> Mail:
    check_size(raw)
    if PurePosixPath(filename or "").suffix.lower() != ".eml" or declared not in _MAIL_TYPES:
        raise invalid_file()
    try:
        message = _parse_mime(raw)
        senders = message.get_all("From", [])
        subjects = message.get_all("Subject", [])
        if len(senders) != 1 or len(subjects) != 1 or senders[0].defects:
            raise _invalid_mail()
        addresses = senders[0].addresses
        if len(addresses) != 1:
            raise _invalid_mail()
        body, documents = _parts(message)
        submission = NewCase(sender=addresses[0].addr_spec, subject=str(subjects[0]), body=body)
        validate_submission(submission)
        return Mail(submission, documents, _identifiers(message))
    except AppError:
        raise
    except Exception:
        raise _invalid_mail() from None
