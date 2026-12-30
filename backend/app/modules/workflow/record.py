"""Turns the graph's state into the readable fields of a case document."""

from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.identity import Role
from app.modules.cases.schemas import OFFICER
from app.modules.extraction.schemas import TextElement
from app.modules.triage import service as triage
from app.modules.triage.schemas import Category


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


def _priority(values: dict[str, Any]) -> dict[str, Any]:
    extraction = values.get("extraction")
    analysis = values.get("analysis")
    priority = analysis.priority.value if analysis else None
    deadline = analysis.act_by if analysis else None
    reasons = analysis.reasons if analysis else []
    if extraction and extraction.needs_human and analysis is None:
        received = values.get("received_at")
        received_at = datetime.fromisoformat(received) if received else None
        priority, deadline, reasons = triage.held_priority(extraction, received_at)
    if extraction and extraction.reason:
        reasons = [extraction.reason, *reasons]
    return {"priority": priority, "act_by": deadline, "reasons": reasons}


def fields(values: dict[str, Any]) -> dict[str, Any]:
    """Refresh results; keep the assigned reviewer until classification finishes."""
    extraction = values.get("extraction")
    analysis = values.get("analysis")
    result = values.get("recommendation")
    body, attachments = _texts(extraction.elements if extraction else [])
    found = {
        "processing_failed": False,
        "body": body,
        "extracted_attachments": attachments,
        "image_refs": extraction.image_refs if extraction else [],
        "category": analysis.category.value if analysis else None,
        "dispute_type": analysis.dispute_type if analysis else None,
        **_priority(values),
    }
    for name in ("analysis", "recommendation", "draft", "sops"):
        model = values.get(name)
        found[name] = model.model_dump(mode="json") if model else None

    if holder := values.get("holder"):  # a person passed it on: their choice wins
        found["assigned_to"] = OFFICER if holder == OFFICER else None
    elif analysis is not None:
        disputed = analysis.category is Category.DISPUTE
        needs_officer = disputed or (result is not None and result.approver_role == Role.OFFICER)
        found["assigned_to"] = OFFICER if needs_officer else None
    if result:
        found["status"] = result.status.value
    return found
