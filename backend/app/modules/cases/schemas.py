from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.identity import Role
from app.modules.triage.schemas import Category


class CaseStatus(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    ESCALATE = "ESCALATE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    SUPPRESSED = "SUPPRESSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class NewCase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    sender: str = Field(
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20_000)


class Case(NewCase):
    body: str = ""
    case_id: str
    status: CaseStatus
    version: int
    category: Category | None = None
    image_refs: list[str] = Field(default_factory=list)
    act_by: datetime | None = None
    reasons: list[str] = Field(default_factory=list)
    assigned_to: str | None = None
    created_at: datetime


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    ESCALATE = "escalate"


class Review(BaseModel):
    decision: Decision
    reason: str = Field(min_length=1, max_length=1000)
    expected_version: int = Field(ge=1)
    edited_text: str | None = None
    chosen_action: str | None = None

    @model_validator(mode="after")
    def validate_review(self) -> "Review":
        if not self.reason.strip():
            raise ValueError("Reason is required")
        if self.decision is Decision.EDIT:
            if not (self.edited_text or "").strip():
                raise ValueError("Edited text is required")
        if self.decision is Decision.REJECT:
            if not (self.chosen_action or "").strip():
                raise ValueError("Chosen action is required")
        return self


class Restore(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class HistoryEvent(BaseModel):
    actor_id: str
    actor_role: Role
    action: str
    reason: str
    at: datetime
    recommended_action: str | None = None
    recommended_text: str | None = None
    chosen_action: str | None = None
    final_text: str | None = None