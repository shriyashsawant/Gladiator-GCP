"""Validate the classification before any case update, record lookup or search."""

import re

from pydantic import BaseModel, ValidationError

from app.core.masking import mask_for_model
from app.errors.domain import ReviewRequired
from app.modules.extraction.schemas import TextElement
from app.modules.guardrails.service import screen
from app.modules.triage.schemas import MIN_CONFIDENCE, Analysis, Entity, EntityName

ORDER = re.compile(r"ORD-\d+")
SOURCE_ORDER = re.compile(r"\bORD-\d+\b")
REQUESTABLE = {name.value for name in EntityName} - {"card_last4", "location"}
# Links, markup, promises to the customer and requests for their secrets. Only those: a summary
# may well mention an OTP, a PIN code or a password, and secret values are caught by masking.
UNSAFE_SUMMARY = re.compile(
    r"https?://|www\.|<[^>]+>"
    r"|\byour (?:refund|payment|reversal) (?:is |has been )?(?:approved|guaranteed)\b"
    r"|\b(?:send|provide|share|enter|confirm) (?:us )?your (?:\w+ )?"
    r"(?:otp|cvv|password|pin|card|bank|account|login|security code|credentials)\b", re.I
)


def _check_summary(result: Analysis, elements: list[TextElement]) -> None:
    summary = result.summary
    signals = screen(summary)
    if signals.empty or signals.instructs_ai:
        raise ReviewRequired
    if len(summary) > 1000 or UNSAFE_SUMMARY.search(summary) or mask_for_model(summary) != summary:
        raise ReviewRequired

    # Downstream record lookups read both summaries and entity values.
    source_orders = {order for item in elements for order in SOURCE_ORDER.findall(item.text)}
    if not set(ORDER.findall(result.all_text())).issubset(source_orders):
        raise ReviewRequired


def _verified_entities(entities: list[Entity], elements: list[TextElement]) -> list[Entity]:
    sources: dict[str, list[str]] = {}
    for item in elements:
        sources.setdefault(item.source_id, []).append(item.text)

    verified = []
    for entity in entities:
        if not entity.value.strip() or len(entity.value) > 128 or len(entity.quote) > 512:
            continue
        if entity.value not in entity.quote:
            continue
        if any(entity.quote in text for text in sources.get(entity.source_id, [])):
            verified.append(entity)
    return verified


def check_answer(answer: BaseModel, elements: list[TextElement]) -> Analysis:
    try:
        result = Analysis.model_validate(answer, from_attributes=True)
    except ValidationError:
        raise ReviewRequired from None

    if result.instructs_the_ai or len(result.entities) > 32:
        raise ReviewRequired
    # These field names become a request for information on the case page.
    if not set(result.missing_facts) <= REQUESTABLE:
        raise ReviewRequired
    result.missing_facts = list(dict.fromkeys(result.missing_facts))

    verified = _verified_entities(result.entities, elements)
    unverified = len(verified) != len(result.entities)
    if result.confidence < MIN_CONFIDENCE or result.evidence_disagrees or unverified:
        result.uncertain = True
    result.entities = verified
    _check_summary(result, elements)
    return result
