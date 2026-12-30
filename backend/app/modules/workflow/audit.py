"""One history entry saying what the AI did with a case, and which rules it used."""

from datetime import UTC, datetime
from typing import Any

from app.core.settings import get_settings
from app.modules.cases.schemas import HistoryEvent


def entry(values: dict[str, Any]) -> HistoryEvent:
    """Only labels, IDs and scores. No words from the email, so an admin may read it."""
    analysis, result = values.get("analysis"), values.get("recommendation")
    found, draft = values.get("sops"), values.get("draft")
    lines = ["The AI could not classify this email."]
    if analysis:
        kind = " / ".join(filter(None, [analysis.category.value, analysis.dispute_type]))
        sure = f"{analysis.confidence:.0%} sure"
        lines = [f"Read as {kind}, {analysis.priority.value} priority, {sure}."]
    if result:
        action = result.action_code or "no action"
        lines.append(f"Suggested: {action}. Status: {result.status.value}.")
    if found:
        rules = [f"{hit.sop_id} v{hit.version} ({hit.score})" for hit in found.hits]
        for title, used in (
            ("Rules", rules),
            ("Policies", [f"{ref.doc_id} ({ref.score})" for ref in found.policies]),
            ("Past cases", [f"{ref.doc_id} ({ref.score})" for ref in found.history]),
        ):
            lines.append(f"{title}: {', '.join(used) or 'none'}.")
    if draft:
        lines.append("A draft reply was prepared.")
    if get_settings().gcp_project_id:
        lines.append(f"Model: {get_settings().gemini_model}.")
    return HistoryEvent(
        actor_id="system", actor_role="system", action="processed",
        reason="\n".join(lines), at=datetime.now(UTC),
    )
