"""Does this email need no answer? Fixed checks, no model call."""

from app.modules.cases.schemas import NewCase
from app.modules.guardrails.service import screen


def no_reply_needed(new: NewCase, automatic: bool = False) -> str | None:
    """Why this mail needs no answer, or None. A wrong guess can be restored."""
    if screen(f"{new.subject} {new.body}").needs_attention:
        return None
    if new.sender.lower().startswith(("mailer-daemon@", "postmaster@")):
        return "Delivery failure notice."
    if automatic or new.subject.lower().startswith(("automatic reply", "out of office:")):
        return "Automatic reply."
    return None
