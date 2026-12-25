"""Turns a typed email into one case."""

import re
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.service import require_case_access
from app.modules.cases.store import get_store
from app.modules.intake.storage import get_archive, staging, unavailable
from app.modules.workflow import service as workflow

_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_DOMAIN = rf"{_LABEL}(?:\.{_LABEL})+"
_ADDRESS = rf"{_ATOM}(?:\.{_ATOM})*@{_DOMAIN}"
_SENDER = re.compile(_ADDRESS)

# Match grouped cards and Amex, keeping separate order numbers and phone numbers intact.
SEP = r"[\s./\-\u2010-\u2015\u2212]*+"
CARD = re.compile(
    rf"\b\d{{4}}{SEP}(?:\d{{4}}{SEP}\d{{4}}{SEP}\d{{1,7}}|\d{{6}}{SEP}\d{{5}})\b"
)
ACCOUNT = re.compile(
    r"\b((?:account|acct|a/c)\b\.?(?:\s+(?:number|no)\b\.?)?(?:\s+is)?[\s:#=\-]*+)"
    rf"\d(?:{SEP}\d){{3,}}+",
    re.I,
)


def mask(text: str) -> str:
    return CARD.sub("****", ACCOUNT.sub(r"\1****", text))


def no_reply_needed(new: NewCase) -> str | None:
    """Why this mail needs no answer, or None. A wrong guess can be restored."""
    if new.sender.lower().startswith(("mailer-daemon@", "postmaster@")):
        return "Delivery failure notice."
    if new.subject.lower().startswith(("automatic reply", "out of office:")):
        return "Automatic reply."
    return None


def validate_submission(new: NewCase) -> None:
    local_part, _, _ = new.sender.rpartition("@")
    if len(local_part) > 64 or not _SENDER.fullmatch(new.sender):
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a valid sender email address.", 422)
    if not new.subject.strip() or any(char in new.subject for char in "\r\n\0"):
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a non-blank, single-line subject.", 422)
    if not new.body.strip() or "\0" in new.body:
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a valid, non-blank email body.", 422)


def build_case(new: NewCase, case_id: str, user: User | None) -> Case:
    reason = no_reply_needed(new)
    return Case(
        case_id=case_id,
        sender=new.sender,
        subject=mask(new.subject),
        body=mask(new.body),
        status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
        reasons=[reason] if reason else [],
        assigned_to=user.user_id if user and user.role is Role.OFFICER else None,
        version=1,
        created_at=datetime.now(UTC),
    )


def replay(case: Case, record: dict[str, Any], user: User | None) -> Case:
    if user is not None:
        require_case_access(record, user)
    until = record.get("locked_until")
    if until and until > datetime.now(UTC):
        raise AppError(ErrorCode.BUSY, "This case is already being processed.", 409, True)
    return submission_response(case, record)


def create_case(new: NewCase, *, user: User | None = None) -> Case:
    """Keep the reviewed form ID and private source file for extraction."""
    if user is not None and user.role not in (Role.AGENT, Role.OFFICER):
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot do this.", 403)
    validate_submission(new)
    content = "\n".join([new.sender, new.subject, new.body])
    case_id = f"DSP-{sha256(content.encode()).hexdigest()[:16]}"
    case = build_case(new, case_id, user)
    store = get_store()
    existing = store.get(case_id)
    if existing is not None:
        return replay(case, existing, user)
    try:
        with staging(get_archive()) as batch:
            batch.put(files.path_of(case_id, "message.txt"), new.body.encode(), "text/plain")
        if not store.create(case_id, case.model_dump()):
            return replay(case, require_case_record(store.get(case_id)), user)
    except AppError:
        raise
    except Exception:
        raise unavailable() from None
    return process_saved_email(case, user)


def require_case_record(record: dict[str, Any] | None) -> dict[str, Any]:
    if record is None:
        raise AppError(ErrorCode.BUSY, "The case changed. Reload and retry.", 409, True)
    return record


def process_saved_email(case: Case, user: User | None) -> Case:
    """Only a successful create can start the initial run."""
    if case.status == CaseStatus.SUPPRESSED:
        return case
    try:
        _, record = workflow.process_locked(case.case_id, user)
    except Exception as error:
        if isinstance(error, AppError) and error.code in (ErrorCode.FORBIDDEN, ErrorCode.NOT_FOUND):
            raise
        record = case.model_dump()
    return submission_response(case, record)


def submission_response(case: Case, record: dict[str, Any]) -> Case:
    # Extraction can replace body with document text. Return only the masked submission.
    response = Case.model_validate({
        **record, "sender": case.sender, "subject": case.subject, "body": case.body,
    })
    if response.status == CaseStatus.RECEIVED:
        response.reasons = [f"Processing incomplete. Retry POST /api/cases/{case.case_id}/process."]
    return response
