"""Does this email need no answer? Fixed checks, no model call."""

import re

from app.modules.cases.schemas import NewCase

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
