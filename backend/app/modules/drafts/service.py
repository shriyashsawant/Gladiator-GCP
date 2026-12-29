"""Writes the reply a person will check (EDM-11). Approved wording only, and no model call.

Nothing is sent. The graph asks for a draft only when a case is safe to answer.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.triage.schemas import Analysis

# Used when there is no template, or a detail it needs is missing. It promises nothing.
NEUTRAL_REPLY = "Thank you for your message."


def _valid_fact(name: str, value: str) -> bool:
    """Accept only short reference codes and amounts in supported formats."""
    if name in ("order_id", "invoice_id", "subscription_id"):
        pattern = r"(?=[A-Za-z0-9-]{1,40}\Z)(?=.*[0-9])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
        return bool(re.fullmatch(pattern, value))
    if name == "amount":
        pattern = r"(?:INR ?|Rs\.? ?|₹)?[0-9]{1,9}(?:\.[0-9]{1,2})?"
        return bool(re.fullmatch(pattern, value, re.IGNORECASE))
    return False


@lru_cache
def _templates() -> dict[str, dict[str, Any]]:
    """The approved wording, one template for each SOP that allows a reply."""
    path = Path(get_settings().data_dir) / "rules/reply_templates.json"
    return {item["sop_id"]: item for item in json.loads(path.read_text())["templates"]}


def write_draft(
    recommendation: Recommendation, analysis: Analysis, case_id: str, source_text: str
) -> Draft:
    assert recommendation.action_code is not None

    # A detail is used only if the customer's text really has it, not just the model's answer.
    facts: dict[str, str] = {
        entity.name: entity.value
        for entity in analysis.entities
        if _valid_fact(entity.name, entity.value) and entity.value in source_text
    }
    facts["case_id"] = case_id

    text = NEUTRAL_REPLY
    sources = recommendation.source_ids  # the SOP first, then the policies
    template = _templates().get(sources[0]) if sources else None
    if template and all(name in facts for name in template["placeholders"]):
        text = template["text"]
        for name in template["placeholders"]:
            text = text.replace("{" + name + "}", facts[name])
        sources = [template["template_id"], *sources]

    return Draft(
        action_code=recommendation.action_code,
        draft_text=text,
        source_ids=sources,
        missing_facts=analysis.missing_facts,
    )
