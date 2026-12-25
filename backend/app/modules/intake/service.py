import json
import re
from datetime import UTC, datetime
from enum import Enum
from hashlib import sha256
from threading import Lock

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.store import get_store

_SUBMISSION_LOCK = Lock()
_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_DOMAIN = rf"{_LABEL}(?:\.{_LABEL})+"
_ADDRESS = rf"{_ATOM}(?:\.{_ATOM})*@{_DOMAIN}"
_SENDER = re.compile(_ADDRESS)

# Possessive repeats keep a long run of digits or separators from backtracking.
_NUMBER_SEPARATOR = r"[\s./\-\u2010-\u2015\u2212]*+"
_CARD_NUMBER = re.compile(rf"(?<!\w)\d(?:{_NUMBER_SEPARATOR}\d){{12,}}+")
_ACCOUNT_NUMBER = re.compile(
    r"\b((?:account|acct)\b\.?(?:\s+(?:number|no)\b\.?)?[\s:#=]*+)"
    rf"\d(?:{_NUMBER_SEPARATOR}\d){{3,}}+",
    re.IGNORECASE,
)


class VerifiedNotice(Enum):
    """An authenticated mail source verified this notice has no customer request."""

    BOUNCE = "Verified delivery failure."
    AUTO_REPLY = "Verified automatic reply."


def _validate(new: NewCase) -> None:
    local_part, _, _ = new.sender.rpartition("@")
    if len(local_part) > 64 or not _SENDER.fullmatch(new.sender):
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a valid sender email address.", 422)
    if not new.subject.strip() or any(char in new.subject for char in "\r\n\0"):
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a non-blank, single-line subject.", 422)
    if not new.body.strip() or "\0" in new.body:
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a valid, non-blank email body.", 422)


def _mask(text: str) -> str:
    text = _ACCOUNT_NUMBER.sub(r"\1****", text)
    return _CARD_NUMBER.sub("****", text)


def create_case(new: NewCase, *, verified_notice: VerifiedNotice | None = None) -> Case:
    """Accept notice evidence only from a server-side caller that verified this message."""
    _validate(new)
    content = json.dumps([new.sender, new.subject, new.body], ensure_ascii=True)
    case_id = f"DSP-{sha256(content.encode('ascii')).hexdigest()}"
    body = _mask(new.body)

    # The deployment uses one process. Keep the read and initial write together so
    # a concurrent replay cannot reset a case another request has just created.
    with _SUBMISSION_LOCK:
        store = get_store()
        existing = store.get(case_id)
        if existing is not None:
            return Case.model_validate({**existing, "body": existing.get("body") or body})

        reason = verified_notice.value if isinstance(verified_notice, VerifiedNotice) else None
        case = Case(
            case_id=case_id,
            sender=new.sender,
            subject=_mask(new.subject),
            body=body,
            status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
            reasons=[reason] if reason else [],
            version=1,
            created_at=datetime.now(UTC),
        )
        store.write(case_id, case.model_dump(mode="json"))
        return case
