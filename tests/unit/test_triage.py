from datetime import UTC, datetime, timedelta

import pytest

from app.modules.extraction.schemas import Extraction
from app.modules.triage import rules
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority
from app.modules.workflow import nodes

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def analysis(kind: DisputeType | None, **flags: bool) -> Analysis:
    return Analysis(
        category=Category.DISPUTE if kind else Category.GENERAL_QUERY,
        dispute_type=kind, priority=Priority.LOW, entities=[], missing_facts=[],
        summary="", confidence=0.9, uncertain=False, **flags,
    )


def test_a_possible_fraud_is_urgent() -> None:
    result = rules.apply(analysis(DisputeType.UNAUTHORIZED_PAYMENT), NOW)
    assert (result.priority, result.act_by) == (Priority.HIGH, NOW + timedelta(hours=4))
    assert result.uncertain is False  # urgent is not the same as unclear


def test_writing_again_halves_the_time() -> None:
    result = rules.apply(analysis(DisputeType.ITEM_ISSUE, contacted_before=True), NOW)
    assert (result.priority, result.act_by) == (Priority.HIGH, NOW + timedelta(hours=12))


def test_a_plain_question_can_wait() -> None:
    assert rules.apply(analysis(None), NOW).priority is Priority.LOW


def test_the_deadline_counts_from_when_the_email_arrived(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[datetime | None] = []

    def fake(_: Extraction, *, received_at: datetime | None = None) -> None:
        seen.append(received_at)

    monkeypatch.setattr(triage, "analyze", fake)
    extraction = Extraction(elements=[], needs_human=False)
    nodes.analyze({"extraction": extraction, "received_at": NOW.isoformat()})
    assert seen == [NOW]
