from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Category(StrEnum):
    DISPUTE = "DISPUTE"
    GENERAL_QUERY = "GENERAL_QUERY"
    NON_ACTIONABLE = "NON_ACTIONABLE"


class DisputeType(StrEnum):
    DUPLICATE_CHARGE = "DUPLICATE_CHARGE"
    UNAUTHORIZED_PAYMENT = "UNAUTHORIZED_PAYMENT"
    BILLING_MISMATCH = "BILLING_MISMATCH"
    REFUND_OVERDUE = "REFUND_OVERDUE"
    DELIVERY_ISSUE = "DELIVERY_ISSUE"
    ITEM_ISSUE = "ITEM_ISSUE"
    RETURN_OR_CANCELLATION = "RETURN_OR_CANCELLATION"
    OTHER = "OTHER"


class Priority(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class Entity(BaseModel):
    name: str
    value: str
    source_id: str
    quote: str


class Analysis(BaseModel):
    category: Category
    dispute_type: DisputeType | None
    priority: Priority
    entities: list[Entity]
    missing_facts: list[str]
    summary: str
    confidence: float = Field(ge=0, le=1)
    uncertain: bool
    act_by: datetime | None = None  # set by the rules, not the model
    reasons: list[str] = []
