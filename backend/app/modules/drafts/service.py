"""Writes the reply a person will check (EDM-11).

A general query uses the approved template, with no model call. A dispute's filled template is
personalised by Gemini and checked. A template with a detail we do not have is left to the person.
Nothing is sent. The graph asks for a draft only when a case is safe to answer.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import writer
from app.modules.drafts.schemas import Draft
from app.modules.triage.schemas import Analysis, Category

# Used when there is no template, or a detail it needs is missing. It promises nothing.
NEUTRAL_REPLY = "Thank you for your message. We are checking the details."

# The only values a reply may repeat from the customer's email.
REFERENCE = r"#?([A-Z]{1,5}-?){0,2}\d[\d-]{0,20}"  # 23504, #23504, ORD-112371, GLD-INV-42
AMOUNT = r"(INR|Rs\.?|₹)? ?\d[\d,]{0,11}(\.\d{1,2})?( INR)?"  # 799, INR 1,299, ₹1,299.00
FORMATS = {
    "order_id": REFERENCE,
    "invoice_id": REFERENCE,
    "subscription_id": REFERENCE,
    "amount": AMOUNT,
}


def _valid_fact(name: str, value: str) -> bool:
    """Is this value shaped like a reference or an amount, and not like a sentence?"""
    return name in FORMATS and re.fullmatch(FORMATS[name], value, re.IGNORECASE) is not None


@lru_cache
def _templates() -> dict[str, dict[str, Any]]:
    """The approved wording, one template for each SOP that allows a reply."""
    path = Path(get_settings().data_dir) / "rules/reply_templates.json"
    return {item["sop_id"]: item for item in json.loads(path.read_text())["templates"]}


def write_draft(
    recommendation: Recommendation,
    analysis: Analysis,
    case_id: str,
    source_text: str,
    rule_text: str = "",
) -> Draft:
    assert recommendation.action_code is not None

    # A detail is used only if the customer's text really has it, not just the model's answer.
    facts: dict[str, str] = {
        entity.name: entity.value
        for entity in analysis.entities
        if _valid_fact(entity.name, entity.value) and entity.value in source_text
    }
    facts["case_id"] = case_id

    sources = recommendation.source_ids  # the SOP first, then the policies
    template = _templates().get(sources[0]) if sources else None
    text, written_by = NEUTRAL_REPLY, "fallback"
    if template and all(name in facts for name in template["placeholders"]):
        text, written_by = template["text"], "template"
        for name in template["placeholders"]:
            text = text.replace("{" + name + "}", facts[name])

    # Gemini writes only for a dispute whose template has no gap: with a gap it invents the facts.
    if template and written_by == "template":
        if analysis.category is Category.DISPUTE:
            reply = writer.write(source_text, rule_text, text)
            if reply:
                text, written_by = reply, "ai"
        sources = [template["template_id"], *sources]

    return Draft(
        action_code=recommendation.action_code,
        draft_text=text,
        source_ids=sources,
        missing_facts=analysis.missing_facts,
        written_by=written_by,
    )
