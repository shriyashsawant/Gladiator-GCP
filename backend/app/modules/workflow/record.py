"""Turns the graph's state into the readable fields of a case document."""

from pathlib import Path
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
    email_sources = {"message.txt"}
    if extraction:
        email_sources.update(
            element.source_id
            for element in extraction.elements
            if Path(element.source_id).suffix.lower() == ".eml"
        )
    attachment_text: dict[str, list[str]] = {}
    if extraction:
        for element in extraction.elements:
            if element.source_id not in email_sources and element.source_id != "subject":
                attachment_text.setdefault(element.source_id, []).append(element.text)
    disputed = analysis is not None and analysis.category is Category.DISPUTE
    reasons = analysis.reasons if analysis else []
    if extraction and extraction.reason:  # why a file needs a person
        reasons = [extraction.reason, *reasons]
    found = {
        "processing_failed": False,
        "body": "\n".join(
            element.text
            for element in extraction.elements
            if element.source_id in email_sources
        ) if extraction else "",
        "extracted_attachments": [
            {"name": name, "text": "\n".join(parts)}
            for name, parts in attachment_text.items()
        ],
        "image_refs": extraction.image_refs if extraction else [],
        "analysis": analysis.model_dump(mode="json") if analysis else None,
        "category": analysis.category.value if analysis else None,
        "priority": analysis.priority.value if analysis else None,
        "act_by": analysis.act_by if analysis else None,
        "reasons": reasons,
        "recommendation": result.model_dump(mode="json") if result else None,
        "draft": draft.model_dump(mode="json") if draft else None,
        "sops": sops.model_dump(mode="json") if sops else None,
    }
    if analysis is not None:
        found["assigned_to"] = OFFICER if disputed else None
    if result:
        found["status"] = result.status.value
    return found
