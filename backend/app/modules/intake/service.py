"""Turns a typed email into one case."""

import re
from datetime import UTC, datetime
from hashlib import sha256

from app.core.identity import User
from app.core.masking import mask
from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.service import require_viewer
from app.modules.cases.store import get_store
from app.modules.extraction.service import previews

# A mail with any of these is always read, even if it looks like a notice.
RISK = re.compile(
    r"lawyer|court|ombudsman|fraud|unauthori[sz]ed|data breach|social media|the press", re.I
)


def no_reply_needed(new: NewCase, automatic: bool = False) -> str | None:
    """Why this mail needs no answer, or None. A wrong guess can be restored."""
    if RISK.search(f"{new.subject} {new.body}"):
        return None
    if new.sender.lower().startswith(("mailer-daemon@", "postmaster@")):
        return "Delivery failure notice."
    if automatic or new.subject.lower().startswith(("automatic reply", "out of office:")):
        return "Automatic reply."
    return None


def _saved(case_id: str, user: User | None) -> Case:
    """The case this email already made. An officer may only read their own."""
    case = get_store().get(case_id)
    assert case is not None
    if user:
        require_viewer(case, user)
    return Case.model_validate(case)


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
        return _saved(case_id, user)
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
    if get_store().create(case_id, fields):
        return case
    return _saved(case_id, user)  # the same email arrived twice at once
