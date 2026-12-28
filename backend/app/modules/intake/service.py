"""Turns a typed email into one case."""

import re
from datetime import UTC, datetime
from hashlib import sha256

from app.core.masking import mask
from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.store import get_store

# A mail with any of these is always read, even if it looks like a notice.
RISK = re.compile(
    r"lawyer|court|ombudsman|fraud|unauthori[sz]ed|data breach|social media|the press", re.I
)


def no_reply_needed(new: NewCase) -> str | None:
    """Why this mail needs no answer, or None. A wrong guess can be restored."""
    if RISK.search(f"{new.subject} {new.body}"):
        return None
    if new.sender.lower().startswith(("mailer-daemon@", "postmaster@")):
        return "Delivery failure notice."
    if new.subject.lower().startswith(("automatic reply", "out of office:")):
        return "Automatic reply."
    return None


def create_case(
    new: NewCase,
    *,
    original: bytes | None = None,
    attachments: dict[str, bytes] | None = None,
    names: dict[str, str] | None = None,
    skipped: list[str] | None = None,
) -> Case:
    """The same email always gets the same ID, so sending it twice makes one case."""
    content = original or "\n".join([new.sender, new.subject, new.body]).encode()
    case_id = f"DSP-{sha256(content).hexdigest()[:16]}"
    # The unmasked original goes to private storage, where the extract step reads it.
    sources = {"message.txt": new.body.encode()} if original is None else {"original.eml": original}
    sources |= attachments or {}
    paths = [files.save(case_id, name, data) for name, data in sources.items()]
    reason = no_reply_needed(new)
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
    store = get_store()
    if store.create(case_id, case.model_dump()):
        return case
    return Case.model_validate(store.get(case_id))
