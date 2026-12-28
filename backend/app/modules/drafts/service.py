"""Writes a grounded reply for a person to review."""

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, Field

from app.core.models import structured
from app.core.settings import get_settings
from app.modules.drafts.schemas import Draft
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis, Category, Priority

log = logging.getLogger(__name__)


class ReplyText(BaseModel):
    """One short reply. The prompt says to use only supplied facts and no promises."""

    draft_text: str = Field(min_length=1, max_length=2000)


@lru_cache
def _templates() -> list[dict[str, Any]]:
    path = Path(get_settings().data_dir) / "rules/reply_templates.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return cast(list[dict[str, Any]], data["templates"])


def _facts(analysis: Analysis, case_id: str) -> dict[str, str]:
    found = {entity.name: entity.value for entity in analysis.entities
             if entity.value.strip() and entity.value in entity.quote}
    found["case_id"] = case_id
    return found


def _fill_template(template: dict[str, Any], facts: dict[str, str]) -> str | None:
    required = template.get("placeholders", [])
    if any(not facts.get(name) for name in required):
        return None
    text = template["text"]
    for name in required:
        text = text.replace("{" + name + "}", facts[name])
    if re.search(r"\{[^{}]+\}", text):
        return None
    return str(text)


def _template_reply(
    action_code: str, analysis: Analysis, sops: SopSearchResult, case_id: str, sop_id: str
) -> Draft | None:
    if sops.status != "matched":
        return None
    template = next((item for item in _templates() if item["sop_id"] == sop_id), None)
    if template is None:
        return None
    text = _fill_template(template, _facts(analysis, case_id))
    if text is None:
        return None
    sources = [template["template_id"], sop_id]
    sources.extend(policy.doc_id for policy in sops.policies if policy.doc_id not in sources)
    return Draft(action_code=action_code, draft_text=text, source_ids=sources,
                 missing_facts=analysis.missing_facts)


def _model_reply(
    action_code: str, analysis: Analysis, sops: SopSearchResult, case_id: str
) -> Draft:
    prompt = "Return exactly this neutral acknowledgement: Thank you for your message."
    result: ReplyText = structured(ReplyText).invoke(prompt)
    text = result.draft_text.strip()
    if text != "Thank you for your message.":
        raise ValueError("The draft model returned an unverified reply.")
    sources: list[str] = []
    return Draft(action_code=action_code, draft_text=text, source_ids=sources,
                 missing_facts=analysis.missing_facts)


def write_draft(
    action_code: str, analysis: Analysis, sops: SopSearchResult, case_id: str = "",
    source_ids: list[str] | None = None,
) -> Draft:
    """Use the approved matching template; call Gemini only when none fits."""
    if (analysis.category is Category.NON_ACTIONABLE or analysis.uncertain
            or analysis.priority is Priority.HIGH or analysis.confidence < 0.65
            or analysis.instructs_the_ai or analysis.missing_facts):
        raise ValueError("Unclear or non-actionable cases must not receive a reply draft.")
    if action_code in {"", "escalate_security", "route_fraud_queue"}:
        raise ValueError("Escalated cases must not receive a reply draft.")
    sop_id = next((source for source in source_ids or [] if source.startswith("SOP-")), "")
    rules_path = Path(get_settings().data_dir) / "rules/sop_rules.json"
    rules = json.loads(rules_path.read_text(encoding="utf-8"))["rules"]
    rule = next((item for item in rules if item["sop_id"] == sop_id), None)
    if sops.status != "matched" or not rule or not rule["reply_allowed"]:
        raise ValueError("No approved rule permits a draft.")
    if action_code not in rule["allowed_actions"]:
        raise ValueError("The action is not permitted by the recommended rule.")
    draft = _template_reply(action_code, analysis, sops, case_id, sop_id)
    if draft:
        return draft
    log.info("No approved reply template fits; using the structured reply model")
    return _model_reply(action_code, analysis, sops, case_id)
