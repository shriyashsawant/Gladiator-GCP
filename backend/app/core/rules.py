"""Set inbox priority and deadlines from the classification and case text."""

import re
from datetime import datetime, timedelta

from app.modules.extraction.schemas import Extraction
from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority

RISK = re.compile(
    r"\b(?:lawyers?|courts?|ombudsman|fraud(?:ulent)?|unauthori[sz]ed|data breach|"
    r"(?:the )?press|social media|chargebacks?|safety)\b",
    re.IGNORECASE,
)
TIME_BOUND = re.compile(
    r"\b(?:deadline|(?:by|before) (?:today|tonight|tomorrow)|within \d+ (?:hours?|days?))\b",
    re.IGNORECASE,
)
FOLLOW_UP = re.compile(
    r"\b(?:following up on my (?:previous|earlier|last) (?:email|message)|"
    r"i (?:already|previously) (?:wrote|emailed|contacted you))\b",
    re.IGNORECASE,
)


def _missing_facts(analysis: Analysis, text: str) -> list[str]:
    missing = dict.fromkeys(fact.strip() for fact in analysis.missing_facts)
    missing.pop("", None)
    # The duplicate-charge decision looks up settled payments by order ID.
    has_order_number = re.search(r"\bORD-\d+\b", text)
    if analysis.dispute_type is DisputeType.DUPLICATE_CHARGE and not has_order_number:
        missing["order number"] = None
    return list(missing)


def apply(
    analysis: Analysis, extraction: Extraction, received_at: datetime
) -> Analysis:
    text = "\n".join(element.text for element in extraction.elements)
    kind = analysis.dispute_type
    if kind is DisputeType.UNAUTHORIZED_PAYMENT:
        priority, hours, reasons = Priority.HIGH, 4, ["Possible unauthorised payment"]
    elif RISK.search(text):
        priority, hours, reasons = Priority.HIGH, 4, ["Risk reported in case text"]
    elif kind is DisputeType.DUPLICATE_CHARGE:
        priority, hours, reasons = Priority.MEDIUM, 4, ["Double charge"]
    elif analysis.category is Category.DISPUTE:
        priority, hours, reasons = Priority.MEDIUM, 24, ["Dispute"]
    elif TIME_BOUND.search(text):
        priority, hours, reasons = Priority.MEDIUM, 24, ["Time-bound request"]
    else:
        priority, hours, reasons = Priority.LOW, 72, ["Standard response window"]

    if FOLLOW_UP.search(text):
        priority = Priority.HIGH
        hours //= 2
        reasons.append("Customer reported a previous contact")

    return analysis.model_copy(update={
        "priority": priority,
        "act_by": received_at + timedelta(hours=hours),
        "reasons": reasons,
        "missing_facts": _missing_facts(analysis, text),
        # The decision step uses this flag to send the case for human review.
        "uncertain": analysis.uncertain or priority is Priority.HIGH,
    })
