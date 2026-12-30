"""Chooses the next step for a case. Fixed rules, no AI: a person makes the final decision.

Actions come only from `dataset/rules/sop_rules.json`.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.settings import get_settings
from app.modules.cases.schemas import CaseStatus
from app.modules.decisions.schemas import Recommendation
from app.modules.records import repository as records
from app.modules.retrieval.schemas import MatchStatus, SopSearchResult
from app.modules.triage.schemas import Analysis, Category, DisputeType


@lru_cache
def _rules() -> dict[str, dict[str, Any]]:
    path = Path(get_settings().data_dir) / "rules/sop_rules.json"
    return {rule["sop_id"]: rule for rule in json.loads(path.read_text())["rules"]}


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


def _choose(sop_id: str, analysis: Analysis) -> tuple[str, str, str]:
    """(SOP, action, reason). Search can swap two similar SOPs, so records or facts settle it."""
    if sop_id == "SOP-PAY-04":  # duplicate charge
        if _charged_twice(analysis):
            return (
                sop_id,
                "request_reversal",
                "Our records show two settled charges for this order.",
            )
        return sop_id, "route_payments_review", "Our records do not show two settled charges."

    if sop_id in ("SOP-REF-03", "SOP-REF-05"):  # refund overdue
        if analysis.partial_refund:
            return "SOP-REF-05", "explain_deduction", "Only part of the refund arrived."
        return "SOP-REF-03", "open_trace", "The refund has not arrived, so trace it."

    if sop_id == "SOP-BILL-07":  # wrong amount at checkout
        return sop_id, "manual_review", "A person must check the price shown at checkout."

    first: str = _rules()[sop_id]["allowed_actions"][0]
    return sop_id, first, f"This is the action in {sop_id}."


def _charged_twice(analysis: Analysis) -> bool:
    for order in records.find_orders_in(get_settings().sqlite_path, analysis.all_text()):
        amounts = [p["amount_minor_units"] for p in order["payments"] if p["status"] == "settled"]
        if len(amounts) > len(set(amounts)):
            return True
    return False


def _escalate(analysis: Analysis) -> Recommendation:
    """Possible fraud goes to the officer with a security action. No reply is drafted."""
    if analysis.account_taken_over:
        sop_id, action = "SOP-SEC-01", "escalate_security"
    else:
        sop_id, action = "SOP-FRAUD-02", "route_fraud_queue"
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
