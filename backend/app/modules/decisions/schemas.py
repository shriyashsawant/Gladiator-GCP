"""The suggested next step for a case."""

from pydantic import BaseModel

from app.modules.cases.schemas import CaseStatus


class Recommendation(BaseModel):
    status: CaseStatus
    action_code: str | None
    reason: str
    source_ids: list[str]
