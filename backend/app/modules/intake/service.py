"""Turns a typed email into one case."""

from datetime import UTC, datetime
from hashlib import sha256

from app.core.identity import User
from app.core.masking import mask
from app.modules.cases import files
from app.modules.cases.schemas import AutomatedAuditEvent, Case, CaseStatus, NewCase
from app.modules.cases.service import require_viewer
from app.modules.cases.store import get_store
from app.modules.extraction.service import previews
from app.modules.intake.noreply import no_reply_needed


def _saved(case_id: str, user: User | None) -> Case:
    """The case this email already made. An officer may only read their own."""
    case = get_store().get(case_id)
    assert case is not None
    if user:
        require_viewer(case, user)
    return Case.model_validate(case)


def _duplicate(case_id: str, user: User | None) -> Case:
    case = _saved(case_id, user)  # check access before recording the request
    get_store().append_audit(case_id, AutomatedAuditEvent(
        action="duplicate_intake", reason="An existing email was submitted again.",
        initiated_by=user.user_id if user else None,
    ))
    return case


def create_case(
    new: NewCase,
    *,
    original: bytes | None = None,
    attachments: dict[str, bytes] | None = None,
    names: dict[str, str] | None = None,
    skipped: list[str] | None = None,
    automatic: bool = False,  # the email's own header says a machine replied
    user: User | None = None,
) -> Case:
    """The same email always gets the same ID, so sending it twice makes one case."""
    content = original or "\n".join([new.sender, new.subject, new.body]).encode()
    case_id = f"DSP-{sha256(content).hexdigest()[:16]}"
    if get_store().get(case_id):  # sent before: save nothing again
        return _duplicate(case_id, user)
    # The unmasked original goes to private storage, where the extract step reads it.
    sources = {"message.txt": new.body.encode()} if original is None else {"original.eml": original}
    sources |= attachments or {}
    paths = [files.save(case_id, name, data) for name, data in sources.items()]
    # An email with files is evidence, so a person always sees it.
    reason = None if attachments or skipped else no_reply_needed(new, automatic)
    case = Case(
        case_id=case_id,
        sender=new.sender,
        subject=mask(new.subject),
        body=mask(new.body),
        status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
        reasons=[reason] if reason else [],
        files=paths,
        file_names=names or {},
        image_refs=[path for path in paths if path.endswith(files.IMAGES)],
        skipped_files=skipped or [],
        version=1,
        created_at=datetime.now(UTC),
    )
    fields = {**case.model_dump(), "extracted_attachments": previews(attachments or {})}
    events = [AutomatedAuditEvent(
        action="case_created", reason="Email accepted as a case.", new_status=case.status,
        initiated_by=user.user_id if user else None,
    )]
    if reason:
        events.append(AutomatedAuditEvent(
            action="intake_suppressed", reason=reason, new_status=CaseStatus.SUPPRESSED,
        ))
    if attachments:
        events.append(AutomatedAuditEvent(
            action="attachments_received", reason="Email attachments retained.",
            count=len(attachments),
        ))
    if skipped:
        events.append(AutomatedAuditEvent(
            action="attachments_skipped", reason="Email attachments not retained.",
            count=len(skipped),
        ))
    if get_store().create_audited(case_id, fields, events):
        return case
    return _duplicate(case_id, user)  # the same email arrived twice at once
