"""A drafted reply."""

from pydantic import BaseModel


class Draft(BaseModel):
    action_code: str
    draft_text: str
    source_ids: list[str]
    missing_facts: list[str]
    written_by: str = "template"  # "template", "ai", or "fallback" for the neutral line
