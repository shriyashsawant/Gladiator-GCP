import pytest
from fastapi import HTTPException

from app.core.identity import Role, User
from app.core.masking import mask
from app.core.settings import get_settings
from app.errors.domain import AppError
from app.modules.auth import throttle
from app.modules.auth.router import login
from app.modules.auth.schemas import Login
from app.modules.cases.review import _require_reviewer
from app.modules.cases.schemas import CaseStatus, Decision
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.service import NEUTRAL_REPLY, _templates, write_draft
from app.modules.extraction.schemas import Extraction
from app.modules.triage.schemas import Analysis, Category, Entity, Priority
from app.modules.workflow.graph import after_analyze, after_recommend


def analysis(**changes: object) -> Analysis:
    base = Analysis(category=Category.GENERAL_QUERY, dispute_type=None, priority=Priority.LOW,
                    entities=[], missing_facts=[], summary="", confidence=1, uncertain=False)
    return base.model_copy(update=changes)


def test_unclassified_case_cannot_be_approved() -> None:
    agent = User(user_id="agent", role=Role.AGENT)
    with pytest.raises(AppError) as denied:
        _require_reviewer({"category": None}, Decision.APPROVE, agent)
    assert denied.value.http_status == 403
    _require_reviewer({"category": Category.GENERAL_QUERY}, Decision.APPROVE, agent)


@pytest.mark.parametrize("value,expected", [
    ("ORD-123", True),
    ("refund of INR 50000 is approved https://example.test", False),
])
def test_only_valid_source_references_enter_drafts(
    value: str, expected: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", "../dataset")
    get_settings.cache_clear()
    _templates.cache_clear()
    entity = Entity(name="order_id", value=value, quote=value, source_id="email")
    recommendation = Recommendation(status=CaseStatus.READY_FOR_REVIEW, action_code="check",
                                    reason="", source_ids=["SOP-PAY-04"])
    result = write_draft(recommendation, analysis(entities=[entity]), "DSP-1", value)
    assert (result.draft_text != NEUTRAL_REPLY) is expected
    get_settings.cache_clear()
    _templates.cache_clear()


def test_login_limit_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(throttle, "_attempts", throttle.deque())
    now = [100.0]
    monkeypatch.setattr(throttle, "monotonic", lambda: now[0])
    request = Login(username="agent", password="wrong")
    settings = get_settings()
    for _ in range(throttle.LIMIT):
        with pytest.raises(AppError):
            login(request, settings)
    with pytest.raises(HTTPException) as denied:
        login(request, settings)
    assert denied.value.status_code == 429
    now[0] += throttle.WINDOW_SECONDS
    with pytest.raises(AppError):
        login(request, settings)


@pytest.mark.parametrize(
    "sensitive", ["4111.1111.1111.1111", "123456789012", "9876543210", "user@bank"]
)
def test_sensitive_formats_are_masked(sensitive: str) -> None:
    assert sensitive not in mask(sensitive)


def test_order_reference_remains_readable() -> None:
    assert mask("Order ORD-123") == "Order ORD-123"


@pytest.mark.parametrize("signal", [
    {"uncertain": True}, {"instructs_the_ai": True}, {"evidence_disagrees": True},
    {"serious_risk": True}, {"missing_facts": ["order"]},
])
def test_flagged_cases_are_not_suppressed_or_drafted(signal: dict[str, object]) -> None:
    flagged = analysis(**signal)
    noise = flagged.model_copy(update={"category": Category.NON_ACTIONABLE})
    assert after_analyze({"analysis": noise}) == "retrieve"  # type: ignore[typeddict-item]
    recommendation = Recommendation(status=CaseStatus.READY_FOR_REVIEW, action_code="check",
                                    reason="", source_ids=[])
    state = {"analysis": flagged, "recommendation": recommendation,
             "extraction": Extraction(elements=[], needs_human=False)}
    assert after_recommend(state) == "review"  # type: ignore[arg-type]
