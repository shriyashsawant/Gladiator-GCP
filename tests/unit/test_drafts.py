from pathlib import Path

import pytest

from app.core.settings import get_settings
from app.modules.drafts import service
from app.modules.retrieval.schemas import MatchStatus, SopHit, SopSearchResult
from app.modules.triage.schemas import Analysis, Category, Entity, Priority


@pytest.fixture(autouse=True)
def rules_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "dataset"))
    get_settings.cache_clear()
    service._templates.cache_clear()
    yield
    service._templates.cache_clear()
    get_settings.cache_clear()


def analysis(category: Category = Category.DISPUTE, uncertain: bool = False) -> Analysis:
    return Analysis(
        category=category, dispute_type=None, priority=Priority.MEDIUM,
        entities=[Entity(
            name="order_id", value="ORD-123", source_id="email", quote="order ORD-123"
        )],
        missing_facts=[], summary="Duplicate charge", confidence=0.95, uncertain=uncertain,
    )


def search(sop_id: str, status: MatchStatus = MatchStatus.MATCHED) -> SopSearchResult:
    return SopSearchResult(status=status, hits=[SopHit(
        sop_id=sop_id, version="1.0", section="Review",
        excerpt="Check the payment records.", score=0.9,
    )])


def test_matching_template_uses_only_extracted_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        service, "structured", lambda _: pytest.fail("template should avoid Gemini")
    )
    draft = service.write_draft(
        "request_reversal", analysis(), search("SOP-PAY-04"), "DSP-1", ["SOP-PAY-04"]
    )
    assert draft.draft_text == (
        "We are reviewing the charges on order ORD-123 against our payment records. "
        "We will confirm the outcome after the review."
    )
    assert draft.source_ids == ["TPL-PAY-04", "SOP-PAY-04"]


def test_missing_template_fact_uses_structured_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    class Model:
        def invoke(self, prompt: str) -> object:
            return service.ReplyText(draft_text="Thank you for your message.")

    monkeypatch.setattr(service, "structured", lambda _: Model())
    found = analysis().model_copy(update={"entities": []})
    draft = service.write_draft(
        "request_reversal", found, search("SOP-PAY-04"), "DSP-1", ["SOP-PAY-04"]
    )
    assert draft.draft_text == "Thank you for your message."


def test_recommendation_source_wins_over_first_search_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "structured", lambda _: pytest.fail("template expected"))
    draft = service.write_draft(
        "explain_deduction", analysis(), search("SOP-REF-03"), "DSP-1", ["SOP-REF-05"]
    )
    assert draft.source_ids == ["TPL-REF-05", "SOP-REF-05"]
    assert "ORD-123" in draft.draft_text


def test_model_cannot_invent_a_refund(monkeypatch: pytest.MonkeyPatch) -> None:
    class Model:
        def invoke(self, prompt: str) -> service.ReplyText:
            return service.ReplyText(draft_text="Your refund of 500 will arrive tomorrow.")

    monkeypatch.setattr(service, "structured", lambda _: Model())
    found = analysis().model_copy(update={"entities": []})
    with pytest.raises(ValueError, match="unverified"):
        service.write_draft(
            "request_reversal", found, search("SOP-PAY-04"), "DSP-1", ["SOP-PAY-04"]
        )


@pytest.mark.parametrize("category,uncertain,action", [
    (Category.NON_ACTIONABLE, False, "reply"),
    (Category.DISPUTE, True, "reply"),
    (Category.DISPUTE, False, "route_fraud_queue"),
])
def test_unsafe_cases_are_refused(category: Category, uncertain: bool, action: str) -> None:
    with pytest.raises(ValueError):
        service.write_draft(action, analysis(category, uncertain), search("SOP-PAY-04"), "DSP-1")
