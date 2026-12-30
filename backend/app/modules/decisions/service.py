"""Chooses the next step for a case. Fixed rules, no AI: a person makes the final decision.

The rules, their actions and the choice between two actions are in
`dataset/rules/sop_rules.json`.
"""

import json
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.core.status import CaseStatus
from app.modules.decisions.schemas import Recommendation
from app.modules.records import repository as records
from app.modules.retrieval.schemas import MatchStatus, SopSearchResult
from app.modules.triage.schemas import Analysis, Category, DisputeType


@lru_cache
def _rulebook() -> dict[str, Any]:
    path = Path(get_settings().data_dir) / "rules/sop_rules.json"
    book: dict[str, Any] = json.loads(path.read_text())
    return book


@lru_cache
def _rules() -> dict[str, dict[str, Any]]:
    return {rule["sop_id"]: rule for rule in _rulebook()["rules"]}


def recommend(analysis: Analysis, sops: SopSearchResult) -> Recommendation:
    """The first rule that applies wins."""
    if analysis.category is Category.NON_ACTIONABLE:  # here only if unsure or high priority
        return _ask_a_person("This may need no reply. A person must check.")

    if analysis.dispute_type is DisputeType.UNAUTHORIZED_PAYMENT:  # possible fraud: officer
        return _escalate(analysis)

    if analysis.instructs_the_ai:  # orders aimed at the AI: a person
        return _ask_a_person("This email tries to give the AI instructions. A person must check.")

    if analysis.missing_facts:
        return _ask_a_person("Ask the customer for: " + ", ".join(analysis.missing_facts))

    if analysis.uncertain:  # facts disagree: a person
        return _ask_a_person("The facts are unclear or disagree. A person must check them.")

    if sops.status is not MatchStatus.MATCHED:  # no clear rule: officer decides
        disputed = analysis.category is Category.DISPUTE  # disputes go to the officer
        who = "The officer" if disputed else "The support agent"
        reason = f"No rule clearly covers this. {who} decides."
        return _result(CaseStatus.READY_FOR_REVIEW, None, reason, [])

    sop_id, action, reason = _choose(sops.hits[0].sop_id, analysis)
    sources = [sop_id, *(policy.doc_id for policy in sops.policies)]
    missing = _missing(sop_id, analysis)
    if missing:  # no action until the customer has told us enough
        return _result(CaseStatus.NEEDS_INFORMATION, None, missing, sources)
    return _result(CaseStatus.READY_FOR_REVIEW, action, reason, sources)


def _missing(sop_id: str, analysis: Analysis) -> str:
    """What the rule still needs from the customer, or an order we cannot find. Empty if nothing."""
    needed = _rules()[sop_id].get("needs_one_of", [])
    given = {entity.name for entity in analysis.entities}
    if needed and not given.intersection(needed):
        return "Ask the customer for: " + " or ".join(needed).replace("_", " ")

    path = get_settings().sqlite_path
    for entity in analysis.entities:
        if entity.name == "order_id" and entity.value.startswith("ORD-"):
            if records.find_order(path, entity.value) is None:
                return f"{entity.value} is not in our records. Check the number with the customer."
    return ""


def _plain_reason(sop_id: str) -> str:
    return f"This is the action in {sop_id}."


def _choose(sop_id: str, analysis: Analysis) -> tuple[str, str, str]:
    """(SOP, action, reason): the rule's first outcome that is true.

    Search can swap two similar SOPs, so an outcome may hand over to the other (`use`).
    A rule without outcomes means its first allowed action.
    """
    rule = _rules()[sop_id]
    for outcome in rule.get("outcomes", []):
        when = outcome.get("when")
        if when and not CHECKS[when](analysis):
            continue
        if "use" in outcome:
            return _choose(outcome["use"], analysis)
        return sop_id, outcome["action"], outcome.get("reason", _plain_reason(sop_id))
    return sop_id, rule["allowed_actions"][0], _plain_reason(sop_id)


def _charged_twice(analysis: Analysis) -> bool:
    for order in records.find_orders_in(get_settings().sqlite_path, analysis.all_text()):
        amounts = [p["amount_minor_units"] for p in order["payments"] if p["status"] == "settled"]
        if len(amounts) > len(set(amounts)):
            return True
    return False


# What a rule's `when` may ask.
CHECKS: dict[str, Callable[[Analysis], bool]] = {
    "charged_twice": lambda analysis: _charged_twice(analysis),
    "partial_refund": lambda analysis: analysis.partial_refund,
}


def _escalate(analysis: Analysis) -> Recommendation:
    """Possible fraud goes to the officer with a security action. No reply is drafted."""
    rules = _rulebook()["unauthorised_payment"]
    sop_id = rules["account_taken_over" if analysis.account_taken_over else "otherwise"]
    action = _rules()[sop_id]["allowed_actions"][0]
    reason = "Possible unauthorised payment. The officer must handle it."
    return _result(CaseStatus.ESCALATE, action, reason, [sop_id])


def _ask_a_person(reason: str) -> Recommendation:
    return _result(CaseStatus.NEEDS_INFORMATION, None, reason, [])


def _result(
    status: CaseStatus, action: str | None, reason: str, sources: list[str]
) -> Recommendation:
    result = Recommendation(status=status, action_code=action, reason=reason, source_ids=sources)
    if not sources:
        return result
    rule = _rules()[sources[0]]  # the SOP comes first
    return result.model_copy(
        update={
            "approver_role": rule["approver_role"],
            "reply_allowed": rule["reply_allowed"],
            "evidence": rule["required_evidence"],
        }
    )
