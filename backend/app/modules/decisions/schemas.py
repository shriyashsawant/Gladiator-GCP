"""The suggested next step for a case."""

from pydantic import BaseModel

from app.modules.cases.schemas import CaseStatus


class Recommendation(BaseModel):
    status: CaseStatus
    action_code: str | None
    reason: str
    source_ids: list[str]
    # Copied from the rule, for the screen and the steps after this one.
    approver_role: str | None = None
    reply_allowed: bool = True
    evidence: list[str] = []  # what the officer should check
