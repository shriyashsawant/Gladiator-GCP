"""Set priority and review deadlines using local checks and the verified analysis."""

from datetime import datetime, timedelta

from app.modules.guardrails.service import Signals
from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority

URGENT_HOURS = 4


def held_priority(
    signals: Signals, received_at: datetime | None
) -> tuple[str | None, datetime | None, list[str]]:
    if not signals.serious_risk:
        return None, None, []
    deadline = received_at + timedelta(hours=URGENT_HOURS) if received_at else None
    return Priority.HIGH.value, deadline, ["Possible legal, safety or fraud risk. Review urgently."]


def _priority(analysis: Analysis) -> tuple[Priority, int, str]:
    if analysis.dispute_type is DisputeType.UNAUTHORIZED_PAYMENT:
        return Priority.HIGH, URGENT_HOURS, "Possible unauthorised payment"
    if analysis.serious_risk:
        return Priority.HIGH, URGENT_HOURS, "Legal, safety, fraud or public risk"
    if analysis.dispute_type is DisputeType.DUPLICATE_CHARGE:
        return Priority.MEDIUM, 4, "Double charge"
    if analysis.category is Category.DISPUTE:
        return Priority.MEDIUM, 24, "Dispute"
    if analysis.has_deadline:
        return Priority.MEDIUM, 24, "The customer gave a deadline"
    return Priority.LOW, 72, "Standard response window"


def apply(analysis: Analysis, received_at: datetime, *, signals: Signals | None = None) -> Analysis:
    result = analysis.model_copy()
    if signals and signals.serious_risk:
        result.serious_risk = True

    result.priority, hours, reason = _priority(result)
    result.reasons = [reason]
    if result.contacted_before:
        result.priority = Priority.HIGH
        hours //= 2
        result.reasons.append("The customer wrote about this before")

    result.act_by = received_at + timedelta(hours=hours)
    return result
