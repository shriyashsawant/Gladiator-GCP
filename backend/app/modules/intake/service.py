"""Turns a typed email into one case."""

import re
from datetime import UTC, datetime
from email.message import EmailMessage
from hashlib import sha256

from app.core.identity import User
from app.core.masking import mask
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.service import require_viewer
from app.modules.cases.store import get_store
from app.modules.extraction.service import document_previews

# Keep possible requests and risk signals visible even when the subject looks automated.
KEEP = re.compile(
    r"\?|lawyer|court|ombudsman|fraud|unauthori[sz]ed|data breach|social media|the press"
    r"|legal|chargeback|dispute|refund|charged|cancel|missing|complaint|investigate"
    r"|\bmy (?:order|parcel|money|account|payment)|(?:did not|didn't) authori[sz]e"
    r"|\bplease\s+(?!(?:contact|write to)\b)|\b(?:help|request|send|resend|replace)\b",
    re.I,
)
AUTO_SUBJECT = re.compile(
    r"^(?:auto(?:matic)?[ -]reply|out of (?:the )?office)(?:\s*[:-]|$)", re.I,
)
AWAY = re.compile(
    r"^(?:(?:i am|i['’]m) (?:currently )?)?(?:away|out of (?:the )?office|on leave|"
    r"on vacation|out visiting sites)\b", re.I,
)


def _failed_delivery(message: EmailMessage) -> bool:
    """Check the delivery report itself. Uploaded headers cannot authenticate its origin."""
    if str(message.get_param("report-type")).lower() != "delivery-status":
        return False
    parts = list(message.iter_parts())
    if len(parts) < 2 or parts[1].get_content_type() != "message/delivery-status":
        return False
    blocks = list(parts[1].iter_parts())
    if len(blocks) < 2 or not blocks[0].get("Reporting-MTA"):
        return False
    return all(
        block.get("Final-Recipient")
        and str(block.get("Action")).lower() == "failed"
        and re.fullmatch(r"5\.\d{1,3}\.\d{1,3}", str(block.get("Status")))
        for block in blocks[1:]
    )


def _plain_failure(new: NewCase) -> bool:
    """Some automated mail servers put the reporting host and SMTP error in plain text."""
    return (
        new.sender.lower().startswith(("mailer-daemon@", "postmaster@"))
        and re.search(r"(?im)^Reporting-MTA:\s*dns;\s*\S+", new.body) is not None
        and re.search(r"(?m)^5\d\d 5\.\d{1,3}\.\d{1,3}\b", new.body) is not None
    )


def no_reply_needed(new: NewCase, message: EmailMessage | None = None) -> str | None:
    """Require corroborating evidence and leave ambiguous cases for review."""
    if message and (len(new.subject) == 200 or len(new.body) == 20_000):
        return None  # The intake preview may have cut off an open request.
    if KEEP.search(" ".join(f"{new.subject} {new.body}".split())):
        return None
    auto = str(message.get("Auto-Submitted", "")) if message else ""
    auto = auto.partition(";")[0].strip().lower()
    if auto == "no":
        return None
    if message and message.get_content_type() == "multipart/report":
        return "Delivery failure notice." if _failed_delivery(message) else None
    if auto == "auto-generated" and _plain_failure(new):
        return "Delivery failure notice."
    if (auto == "auto-replied" or AUTO_SUBJECT.match(new.subject)) and AWAY.match(new.body):
        return "Automatic reply."
    return None


def create_case(
    new: NewCase,
    *,
    original: bytes | None = None,
    attachments: dict[str, bytes] | None = None,
    skipped: list[str] | None = None,
    message: EmailMessage | None = None,
    user: User | None = None,
) -> Case:
    """The same email always gets the same ID, so sending it twice makes one case."""
    # Manual IDs separate the subject and body with a newline. Keep that boundary unique.
    if "\n" in new.subject or "\r" in new.subject:
        raise AppError(ErrorCode.INVALID_INPUT, "Enter the subject on one line.", 422)
    content = original or "\n".join([new.sender, new.subject, new.body]).encode()
    case_id = f"DSP-{sha256(content).hexdigest()[:16]}"
    store = get_store()
    existing = store.get(case_id)
    if existing is not None:
        if user is not None:
            require_viewer(existing, user)
        return Case.model_validate(existing)

    # The unmasked original goes to private storage, where the extract step reads it.
    previews = document_previews(attachments or {})
    sources = {"message.txt": new.body.encode()} if original is None else {"original.eml": original}
    sources |= attachments or {}
    paths = [files.save(case_id, name, data) for name, data in sources.items()]
    reason = None if attachments or skipped else no_reply_needed(new, message)
    case = Case(
        case_id=case_id,
        sender=new.sender,
        subject=mask(new.subject),
        body=mask(new.body),
        status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
        reasons=[reason] if reason else [],
        files=paths,
        image_refs=[path for path in paths if path.endswith(files.IMAGES)],
        skipped_files=skipped or [],
        version=1,
        created_at=datetime.now(UTC),
    )
    # A concurrent submission may have finished while these files were being saved.
    fields = {**case.model_dump(), "extracted_attachments": previews}
    if store.create(case_id, fields):
        return case
    existing = store.get(case_id)
    if existing is not None and user is not None:
        require_viewer(existing, user)
    return Case.model_validate(existing)
