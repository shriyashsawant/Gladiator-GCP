"""Prepare the exact masked evidence that Gemini may see."""

import json

from app.core.masking import mask_for_model
from app.errors.domain import ReviewRequired
from app.modules.extraction.schemas import Extraction, TextElement
from app.modules.guardrails.service import Signals, screen

MAX_REQUEST_BYTES = 250_000


def prepare(extraction: Extraction) -> tuple[list[TextElement], Signals]:
    # Check across files and pages, including extractions from older checkpoints.
    signals = screen(" ".join(item.text for item in extraction.elements))
    if signals.instructs_ai:
        raise ReviewRequired

    elements = [
        item.model_copy(update={"text": mask_for_model(item.text)})
        for item in extraction.elements
    ]
    # A private number can span two PDF pages or separate email paragraphs.
    joined = "\n".join(item.text for item in elements)
    if not joined.strip() or mask_for_model(joined) != joined:
        raise ReviewRequired
    return elements, signals


def payload(elements: list[TextElement]) -> str:
    data = json.dumps([item.model_dump() for item in elements], ensure_ascii=False)
    if len(data.encode()) > MAX_REQUEST_BYTES:
        raise ReviewRequired
    return data
