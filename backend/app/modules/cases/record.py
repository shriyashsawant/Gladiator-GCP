"""Turns the graph's state into the readable fields of a case document."""

from typing import Any

from app.modules.triage.schemas import Category

OFFICER = "officer"  # the demo has one officer


def fields(values: dict[str, Any]) -> dict[str, Any]:
    """Refresh results; keep the assigned reviewer until classification finishes."""
    extraction = values.get("extraction")
    analysis = values.get("analysis")
    result = values.get("recommendation")
    draft = values.get("draft")
    sops = values.get("sops")
    disputed = analysis is not None and analysis.category is Category.DISPUTE
    found = {
        "processing_failed": False,
        "body": "\n".join(e.text for e in extraction.elements) if extraction else "",
        "image_refs": extraction.image_refs if extraction else [],
        "analysis": analysis.model_dump(mode="json") if analysis else None,
        "category": analysis.category.value if analysis else None,
        "priority": analysis.priority.value if analysis else None,
        "act_by": analysis.act_by if analysis else None,
        "reasons": analysis.reasons if analysis else [],
        "recommendation": result.model_dump(mode="json") if result else None,
        "draft": draft.model_dump(mode="json") if draft else None,
        "sops": sops.model_dump(mode="json") if sops else None,
    }
    if analysis is not None:
        found["assigned_to"] = OFFICER if disputed else None
    if result:
        found["status"] = result.status.value
    return found
