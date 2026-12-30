"""Classify a case and apply the local review rules."""

from datetime import UTC, datetime

from app.core import gemini
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.extraction.schemas import Extraction
from app.modules.guardrails.service import screen
from app.modules.triage import request, rules, validation
from app.modules.triage.prompt import PROMPT
from app.modules.triage.schemas import Analysis, Answer


def analyze(extraction: Extraction, *, received_at: datetime | None = None) -> Analysis:
    if extraction.needs_human:
        raise AppError(ErrorCode.INVALID_INPUT, "A person must review the extraction.", 422)

    deadline_start = received_at or datetime.now(UTC)
    elements, signals = request.prepare(extraction)
    answer = gemini.generate(Answer, PROMPT, request.payload(elements))
    checked = validation.check_answer(answer, elements)
    return rules.apply(checked, deadline_start, signals=signals)


def held_priority(
    extraction: Extraction, received_at: datetime | None
) -> tuple[str | None, datetime | None, list[str]]:
    """Keep urgent cases visible when classification was blocked."""
    signals = screen(" ".join(item.text for item in extraction.elements))
    return rules.held_priority(signals, received_at)
