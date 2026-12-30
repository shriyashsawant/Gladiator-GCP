"""What a case, a review and a history entry look like."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.identity import Role
from app.core.masking import mask_for_model


class CaseStatus(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    ESCALATE = "ESCALATE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    SUPPRESSED = "SUPPRESSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)  # finished: nothing may change them


# The demo has one officer. A case assigned to nobody is with the support agent.
OFFICER = "officer"


class Tab(StrEnum):
    ACT_NOW = "act_now"
    NEEDS_INFORMATION = "needs_information"
    NO_REPLY = "no_reply"
    CLOSED = "closed"
    WITH_OFFICER = "with_officer"  # the agent can look, not decide


# Which statuses each inbox tab shows.
TAB_STATUSES = {
    Tab.ACT_NOW: (CaseStatus.RECEIVED, CaseStatus.READY_FOR_REVIEW, CaseStatus.ESCALATE),
    Tab.NEEDS_INFORMATION: (CaseStatus.NEEDS_INFORMATION,),
    Tab.NO_REPLY: (CaseStatus.SUPPRESSED,),
    Tab.CLOSED: DECIDED,
    Tab.WITH_OFFICER: (
        CaseStatus.RECEIVED,
        CaseStatus.NEEDS_INFORMATION,
        CaseStatus.READY_FOR_REVIEW,
        CaseStatus.ESCALATE,
    ),
}
PAGE_SIZE = 10


class NewCase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)  # so blanks fail min_length

    sender: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    subject: str = Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")  # one line
    body: str = Field(min_length=1, max_length=20_000)


class Case(NewCase):
    body: str = ""  # masked text, filled once the email has been read
    case_id: str
    status: CaseStatus
    version: int
    processing_failed: bool = False  # safe UI signal; never expose exception text or checkpoints
    image_refs: list[str] = []
    files: list[str] = []  # storage paths, which the extract step reads
    file_names: dict[str, str] = {}  # stored name -> the name the customer gave it, masked
    skipped_files: list[str] = []  # attachments inside an .eml that were not kept
    category: str | None = None  # these three are what the AI decided, for the list
    dispute_type: str | None = None
    priority: str | None = None
    act_by: datetime | None = None
    reasons: list[str] = []
    assigned_to: str | None = None
    returned: bool = False  # the officer sent it back to the agent
    created_at: datetime


class CasePage(BaseModel):
    items: list[Case]  # at most PAGE_SIZE, nearest deadline first
    counts: dict[Tab, int]  # how many cases each tab holds
    page: int


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    ESCALATE = "escalate"  # the agent hands a case to the officer; it stays waiting
    SEND_BACK = "send_back"  # the officer returns it to the agent; it stays waiting


class AuditActorRole(StrEnum):
    SYSTEM = "system"


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    decision: Decision
    reason: str = Field(min_length=1, max_length=1_000)
    expected_version: int = Field(ge=1)
    edited_text: str | None = Field(None, max_length=20_000)  # as long as an email
    chosen_action: str | None = Field(None, max_length=200)

    @model_validator(mode="after")
    def has_what_it_needs(self) -> "Review":
        if self.decision is Decision.EDIT and not (self.edited_text or "").strip():
            raise ValueError("An edit needs the edited text.")
        if self.decision is Decision.REJECT and not self.chosen_action:
            raise ValueError("A rejection needs the action chosen instead.")
        return self


class Restore(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=1_000)


class AuditSource(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    doc_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    score: float = Field(allow_inf_nan=False)
    version: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,30}$")
    section: str | None = Field(default=None, max_length=100)

    @field_validator("section")
    @classmethod
    def redact_section(cls, value: str | None) -> str | None:
        return mask_for_model(value) if value else value


class HistoryEvent(BaseModel):
    actor_id: str
    actor_role: Role | AuditActorRole
    action: str
    reason: str
    at: datetime
    recommended_action: str | None = None
    recommended_text: str | None = None
    chosen_action: str | None = None
    final_text: str | None = None
    event_type: Literal["automated", "human"] | None = None
    previous_status: CaseStatus | None = None
    new_status: CaseStatus | None = None
    category: str | None = None
    action_code: str | None = None
    assigned_to: str | None = None
    count: int | None = None
    initiated_by: str | None = None
    retrieval_status: str | None = None
    sop_matches: list[AuditSource] = []
    policy_matches: list[AuditSource] = []
    historical_matches: list[AuditSource] = []
    duration_ms: int | None = None
    failure: str | None = None


class AutomatedAuditEvent(HistoryEvent):
    """A system transition; free text is redacted before it reaches history."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    actor_id: Literal["system"] = "system"
    actor_role: Literal[AuditActorRole.SYSTEM] = AuditActorRole.SYSTEM
    action: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    reason: str = Field(min_length=1, max_length=1_000)
    at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    event_type: Literal["automated"] = "automated"
    category: str | None = Field(default=None, pattern=r"^[A-Z_]+$")
    action_code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$")
    assigned_to: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    count: int | None = Field(default=None, ge=0)
    initiated_by: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    retrieval_status: Literal["matched", "weak", "no_match"] | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    failure: str | None = Field(default=None, max_length=100)

    @field_validator("failure")
    @classmethod
    def redact_failure(cls, value: str | None) -> str | None:
        return mask_for_model(value) if value else value

    @field_validator("reason")
    @classmethod
    def redact_reason(cls, value: str) -> str:
        return mask_for_model(value)

    @model_validator(mode="after")
    def no_human_decision_fields(self) -> "AutomatedAuditEvent":
        if any(value is not None for value in (
            self.recommended_action, self.recommended_text, self.chosen_action, self.final_text
        )):
            raise ValueError("Automated events cannot contain human decision content.")
        return self
