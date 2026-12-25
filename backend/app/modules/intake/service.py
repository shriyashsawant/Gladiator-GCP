"""Turns a typed email into one case."""

import re
from datetime import UTC, datetime
from hashlib import sha256

from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, NewCase
from app.modules.cases.store import get_store

# Card numbers: 4-4-4-rest, or 4-6-5 (Amex), with optional spaces or hyphens.
CARD = re.compile(r"\b(?:\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,7}|\d{4}[ -]?\d{6}[ -]?\d{5})\b")
# "account 1234", "account number is 1234", "A/c no. 1234"
ACCOUNT = re.compile(r"\b((?:account|acct|a/c)(?: number| no\.?)?(?: is)?[ :#-]*)\d{4,}", re.I)

# A mail with any of these is always read, even if it looks like a notice.
RISK = re.compile(
    r"lawyer|court|ombudsman|fraud|unauthori[sz]ed|data breach|social media|the press", re.I
)


def mask(text: str) -> str:
    return CARD.sub("****", ACCOUNT.sub(r"\1****", text))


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
        image_refs=[path for path in paths if path.endswith(files.IMAGES)],
        skipped_files=skipped or [],
        version=1,
        created_at=datetime.now(UTC),
    )
    store = get_store()
    if store.create(case_id, case.model_dump()):
        return case
    return Case.model_validate(store.get(case_id))
