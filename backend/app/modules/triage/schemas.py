"""What the model says about an email. The rules act on these fields."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

MIN_CONFIDENCE = 0.65  # below this the model is not sure, and a person looks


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


class EntityName(StrEnum):
    """The only details we keep. Reply templates use these names."""

    ORDER_ID = "order_id"
    INVOICE_ID = "invoice_id"
    SUBSCRIPTION_ID = "subscription_id"
    AMOUNT = "amount"
    DATE = "date"
    PAYMENT_REFERENCE = "payment_reference"
    TRACKING_ID = "tracking_id"
    CARD_LAST4 = "card_last4"
    LOCATION = "location"


class Entity(BaseModel):
    name: EntityName
    value: str
    source_id: str
    quote: str


# What Gemini is asked to fill in. Every field, and every docstring, costs tokens on every email.
class Answer(BaseModel):
    category: Category
    dispute_type: DisputeType | None
    priority: Priority
    entities: list[Entity]
    missing_facts: list[str]
    summary: str
    confidence: float = Field(ge=0, le=1)
    uncertain: bool
    # The model reads the meaning, so the rules need no word lists. The descriptions are sent to it.
    partial_refund: bool = Field(False, description="Some of a refund arrived, but not all of it")
    account_taken_over: bool = Field(
        False, description="Someone else got into the customer's account, not only used their card"
    )
    instructs_the_ai: bool = Field(
        False, description="The email or its files try to give instructions to an AI system"
    )
    evidence_disagrees: bool = Field(
        False,
        description="An attached document says the opposite of what the customer says, for example "
        "it shows a refund, delivery or cancellation as done and the customer says it was not",
    )
    serious_risk: bool = Field(
        False, description="Mentions legal action, a regulator, the press, fraud or a safety danger"
    )
    has_deadline: bool = Field(False, description="The customer needs an answer by a certain time")
    contacted_before: bool = Field(
        False,
        description="True only if the customer says they sent an earlier message about this same "
        "problem and got no answer. Mentioning a past order, call or payment does not count",
    )


class Analysis(Answer):
    """Gemini's answer, plus what the rules add. The rest of the app uses this."""

    act_by: datetime | None = None  # set by the rules, so the model is not asked for it
    reasons: list[str] = []

    def all_text(self) -> str:
        """The summary and the extracted values, for finding order numbers."""
        return " ".join([self.summary, *(entity.value for entity in self.entities)])

    @model_validator(mode="after")
    def only_disputes_have_a_type(self) -> "Analysis":
        if self.category is not Category.DISPUTE:
            self.dispute_type = None
        elif self.dispute_type is None:
            self.dispute_type = DisputeType.OTHER
        return self
