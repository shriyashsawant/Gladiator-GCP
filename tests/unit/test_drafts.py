from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.settings import get_settings
from app.modules.cases.schemas import CaseStatus
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service
from app.modules.triage.schemas import Analysis, Category, Entity, Priority


@pytest.fixture(autouse=True)
def dataset(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "dataset"))
    get_settings.cache_clear()
    service._templates.cache_clear()
    yield
    get_settings.cache_clear()
    service._templates.cache_clear()


def draft(source_text: str, sop_id: str = "SOP-PAY-04") -> tuple[str, list[str]]:
    analysis = Analysis(
        category=Category.DISPUTE, dispute_type=None, priority=Priority.MEDIUM,
        entities=[Entity(name="order_id", value="ORD-123", source_id="email", quote="ORD-123")],
        missing_facts=[], summary="Duplicate charge", confidence=0.95, uncertain=False,
    )
    recommendation = Recommendation(
        status=CaseStatus.READY_FOR_REVIEW, action_code="request_reversal",
        reason="r", source_ids=[sop_id],
    )
    reply = service.write_draft(recommendation, analysis, "DSP-1", source_text)
    return reply.draft_text, reply.source_ids


def test_the_approved_template_is_filled() -> None:
    text, sources = draft("Charged twice for order ORD-123")
    assert "order ORD-123 against our payment records" in text
    assert sources == ["TPL-PAY-04", "SOP-PAY-04"]


def test_a_detail_the_customer_never_wrote_is_not_used() -> None:
    assert draft("Charged twice") == (service.NEUTRAL_REPLY, ["SOP-PAY-04"])


def test_a_sop_without_a_template_gets_the_neutral_line() -> None:
    assert draft("order ORD-123", "SOP-NONE") == (service.NEUTRAL_REPLY, ["SOP-NONE"])
