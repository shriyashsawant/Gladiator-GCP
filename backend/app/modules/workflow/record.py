"""Turns the graph's state into the readable fields of a case document."""

from pathlib import Path
from typing import Any

from app.modules.extraction.schemas import TextElement
from app.modules.triage.schemas import Category

OFFICER = "officer"  # the demo has one officer


def _texts(
    elements: list[TextElement], existing: list[dict[str, str]],
) -> tuple[str, list[dict[str, str]]]:
    body = []
    attachment_text: dict[str, list[str]] = {}
    for element in elements:
        name = element.source_id
        if name == "message.txt" or Path(name).suffix.lower() == ".eml":
            body.append(element.text)
        elif name != "subject":
            attachment_text.setdefault(name, []).append(element.text)

    # Uploaded documents already have text and per-file warnings. Backfill older cases
    # without losing previews if the workflow had to cut its combined text short.
    previews = {item["name"]: item for item in existing}
    for name, parts in attachment_text.items():
        if name not in previews or not previews[name].get("text"):
            previews[name] = {"name": name, "text": "\n".join(parts)}
    return "\n".join(body), list(previews.values())


def fields(values: dict[str, Any], case: dict[str, Any] | None = None) -> dict[str, Any]:
    """Refresh results; keep the assigned reviewer until classification finishes."""
    extraction = values.get("extraction")
    analysis = values.get("analysis")
    result = values.get("recommendation")
    draft = values.get("draft")
    sops = values.get("sops")
    body, previews = _texts(
        extraction.elements if extraction else [], (case or {}).get("extracted_attachments", []),
    )
    disputed = analysis is not None and analysis.category is Category.DISPUTE
    reasons = analysis.reasons if analysis else []
    if extraction and extraction.needs_human and extraction.reason:
        reasons = [extraction.reason, *reasons]
    found = {
        "processing_failed": False,
        "body": body,
        "extracted_attachments": previews,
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
