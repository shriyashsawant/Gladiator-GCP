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


def create_case(new: NewCase) -> Case:
    """The same email always gets the same ID, so sending it twice makes one case."""
    content = "\n".join([new.sender, new.subject, new.body])
    reason = no_reply_needed(new)
    case = Case(
        case_id=f"DSP-{sha256(content.encode()).hexdigest()[:16]}",
        sender=new.sender,
        subject=mask(new.subject),
        body=mask(new.body),
        status=CaseStatus.SUPPRESSED if reason else CaseStatus.RECEIVED,
        reasons=[reason] if reason else [],
        version=1,
        created_at=datetime.now(UTC),
    )
    # The unmasked original goes to private storage, where the extract step reads it.
    files.save(case.case_id, "message.txt", new.body.encode())
    store = get_store()
    if store.create(case.case_id, case.model_dump()):
        return case
    return Case.model_validate(store.get(case.case_id))
