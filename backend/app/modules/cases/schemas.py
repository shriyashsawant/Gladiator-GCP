from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class CaseStatus(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    ESCALATE = "ESCALATE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    SUPPRESSED = "SUPPRESSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class NewCase(BaseModel):
    sender: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20_000)


class Case(NewCase):
    body: str = ""  # masked text, filled once the email has been read
    case_id: str
    status: CaseStatus
    version: int
    image_refs: list[str] = []
    act_by: datetime | None = None
    reasons: list[str] = []
    assigned_to: str | None = None
    created_at: datetime


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    ESCALATE = "escalate"  # hand a dispute to an officer; it stays waiting


class Review(BaseModel):
    decision: Decision
    reason: str = Field(min_length=1, max_length=1_000)
    expected_version: int
    edited_text: str | None = None
    chosen_action: str | None = None


class HistoryEvent(BaseModel):
    actor_id: str
    action: str
    reason: str
    at: datetime
    recommended_action: str | None = None
    recommended_text: str | None = None
    chosen_action: str | None = None
    final_text: str | None = None
