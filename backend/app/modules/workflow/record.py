"""Turns the graph's state into the readable fields of a case document."""

from pathlib import Path
from typing import Any

from app.core.identity import Role
from app.modules.cases.schemas import OFFICER
from app.modules.decisions.schemas import Recommendation
from app.modules.extraction.schemas import TextElement
from app.modules.triage.schemas import Analysis, Category, DisputeType


def _texts(elements: list[TextElement]) -> tuple[str, list[dict[str, str]]]:
    """What was read, split into the email's own text and one entry for each attachment."""
    body: list[str] = []
    attachments: dict[str, list[str]] = {}
    for element in elements:
        name = element.source_id
        if name == "message.txt" or Path(name).suffix.lower() == ".eml":
            body.append(element.text)
        elif name != "subject":
            attachments.setdefault(name, []).append(element.text)
    found = [{"name": name, "text": "\n".join(parts)} for name, parts in attachments.items()]
    return "\n".join(body), found


def _for_officer(analysis: Analysis, result: Recommendation | None) -> bool:
    """Clear disputes go straight to the officer. Unclear ones stay with the agent,
    unless money or safety could be at risk."""
    if result is not None and result.approver_role == Role.OFFICER:
        return True
    if analysis.category is not Category.DISPUTE:
        return False
    fraud = analysis.dispute_type is DisputeType.UNAUTHORIZED_PAYMENT
    return not analysis.uncertain or fraud or analysis.serious_risk


def fields(values: dict[str, Any]) -> dict[str, Any]:
    """Refresh results; keep the assigned reviewer until classification finishes."""
    extraction = values.get("extraction")
    analysis = values.get("analysis")
    result = values.get("recommendation")
    draft = values.get("draft")
    sops = values.get("sops")
    body, attachments = _texts(extraction.elements if extraction else [])
    reasons = analysis.reasons if analysis else []
    if extraction and extraction.reason:  # why a file needs a person
        reasons = [extraction.reason, *reasons]
    found = {
        "processing_failed": False,
        "body": body,
        "extracted_attachments": attachments,
        "image_refs": extraction.image_refs if extraction else [],
        "analysis": analysis.model_dump(mode="json") if analysis else None,
        "category": analysis.category.value if analysis else None,
        "dispute_type": analysis.dispute_type if analysis else None,
        "priority": analysis.priority.value if analysis else None,
        "act_by": analysis.act_by if analysis else None,
        "reasons": reasons,
        "recommendation": result.model_dump(mode="json") if result else None,
        "draft": draft.model_dump(mode="json") if draft else None,
        "sops": sops.model_dump(mode="json") if sops else None,
    }
    if holder := values.get("holder"):  # a person passed it on: their choice wins
        found["assigned_to"] = OFFICER if holder == OFFICER else None
    elif analysis is not None:
        found["assigned_to"] = OFFICER if _for_officer(analysis, result) else None
    if result:
        found["status"] = result.status.value
    return found
