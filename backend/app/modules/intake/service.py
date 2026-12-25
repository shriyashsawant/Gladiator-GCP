import json
import re
from datetime import UTC, datetime
from enum import Enum
from hashlib import sha256
from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.service import require_case_access
from app.modules.cases.store import get_store
from app.modules.workflow import service as workflow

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


def validate_submission(new: NewCase) -> None:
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


def build_case(
    new: NewCase, case_id: str, *,
    verified_notice: VerifiedNotice | None = None, assigned_to: str | None = None,
) -> Case:
    reason = verified_notice.value if isinstance(verified_notice, VerifiedNotice) else None
    return Case(
        case_id=case_id,
        sender=new.sender,
        subject=_mask(new.subject),
        body=_mask(new.body),
        status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
        reasons=[reason] if reason else [],
        assigned_to=assigned_to,
        version=1,
        created_at=datetime.now(UTC),
    )


def create_case(
    new: NewCase, *, user: User | None = None, verified_notice: VerifiedNotice | None = None,
) -> Case:
    """Accept notice evidence only from a server-side caller that verified this message."""
    if user is not None and user.role not in (Role.AGENT, Role.OFFICER):
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot do this.", 403)
    validate_submission(new)
    content = json.dumps([new.sender, new.subject, new.body], ensure_ascii=True)
    case_id = f"DSP-{sha256(content.encode('ascii')).hexdigest()}"
    assignee = user.user_id if user is not None and user.role is Role.OFFICER else None
    case = build_case(new, case_id, verified_notice=verified_notice, assigned_to=assignee)

    with workflow.only_one(case_id):
        store = get_store()
        existing = store.get(case_id)
        if existing is not None:
            if user is not None:
                require_case_access(existing, user)
            return submission_response(case, existing)
        # Keep the masked source available when the graph replaces the case body with extracts.
        fields = {**case.model_dump(mode="json"), "submitted_body": case.body}
        if not store.write_if_unchanged(case_id, None, fields):
            raise AppError(ErrorCode.BUSY, "The case changed. Reload and retry.", 409, True)
        if case.status == CaseStatus.SUPPRESSED:
            return case
        return process_saved_email(case, user)


def process_saved_email(case: Case, user: User | None) -> Case:
    """Run under the case lock after publishing the email and any attachments."""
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
