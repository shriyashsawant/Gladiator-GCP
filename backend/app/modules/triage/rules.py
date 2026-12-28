"""Sets priority and the deadline from what the model found. Fixed rules, no word lists."""

from datetime import datetime, timedelta

from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority


def apply(analysis: Analysis, received_at: datetime) -> Analysis:
    kind = analysis.dispute_type
    if kind is DisputeType.UNAUTHORIZED_PAYMENT:
        priority, hours, reason = Priority.HIGH, 4, "Possible unauthorised payment"
    elif analysis.serious_risk:
        priority, hours, reason = Priority.HIGH, 4, "Legal, safety, fraud or public risk"
    elif kind is DisputeType.DUPLICATE_CHARGE:
        priority, hours, reason = Priority.MEDIUM, 4, "Double charge"
    elif analysis.category is Category.DISPUTE:
        priority, hours, reason = Priority.MEDIUM, 24, "Dispute"
    elif analysis.has_deadline:
        priority, hours, reason = Priority.MEDIUM, 24, "The customer gave a deadline"
    else:
        priority, hours, reason = Priority.LOW, 72, "Standard response window"

    reasons = [reason]
    if analysis.contacted_before:
        priority, hours = Priority.HIGH, hours // 2
        reasons.append("The customer wrote about this before")

    act_by = received_at + timedelta(hours=hours)
    return analysis.model_copy(update={"priority": priority, "act_by": act_by, "reasons": reasons})
