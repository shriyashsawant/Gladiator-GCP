"""Rules both stores follow: who may decide, and who holds the lock."""

from datetime import UTC, datetime, timedelta
from typing import Any

from app.modules.cases.schemas import DECIDED


class Busy(Exception):
    """Someone else holds the lock on this document."""


ANY = "*"  # as a holder: every case, whoever has it


def can_decide(document: dict[str, Any] | None, version: int) -> bool:
    """Nobody else has decided or changed the case since `version`."""
    if document is None or document["version"] != version:
        return False
    return document["status"] not in DECIDED


def claimed_fields(document: dict[str, Any], seconds: int) -> dict[str, Any]:
    now = datetime.now(UTC)
    until = document.get("locked_until")
    if until and until > now:
        raise Busy
    return {"locked_until": now + timedelta(seconds=seconds)}
