import pytest

from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus
from app.modules.decisions import service as decisions
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service as drafts
from app.modules.drafts.schemas import Draft
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction
from app.modules.retrieval import service as retrieval
from app.modules.retrieval.schemas import MatchStatus, SopSearchResult
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, Priority
from app.modules.workflow.graph import build_graph


def fake(
    monkeypatch: pytest.MonkeyPatch, category: Category, status: CaseStatus, unreadable: bool
) -> None:
    analysis = Analysis(
        category=category, dispute_type=None, priority=Priority.LOW, entities=[],
        missing_facts=[], summary="s", confidence=1, uncertain=False,
    )
    found = Extraction(elements=[], needs_human=unreadable)
    result = Recommendation(status=status, action_code="share", reason="r", source_ids=[])
    reply = Draft(action_code="share", draft_text="t", source_ids=[], missing_facts=[])
    monkeypatch.setattr(cases, "save_intake", lambda *_: None)
    monkeypatch.setattr(cases, "save_result", lambda *_: None)
    monkeypatch.setattr(cases, "save_analysis", lambda *_: None)
    monkeypatch.setattr(cases, "load_analysis", lambda _: None)
    monkeypatch.setattr(extraction, "extract", lambda _: found)
    monkeypatch.setattr(triage, "analyze", lambda _: analysis)
    empty = SopSearchResult(status=MatchStatus.MATCHED, hits=[])
    monkeypatch.setattr(retrieval, "search", lambda _: empty)
    monkeypatch.setattr(decisions, "recommend", lambda *_: result)
    monkeypatch.setattr(drafts, "write_draft", lambda *_: reply)


@pytest.mark.parametrize(
    ("category", "status", "unreadable", "expected", "drafted"),
    [
        (Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False, "READY_FOR_REVIEW", True),
        (Category.DISPUTE, CaseStatus.NEEDS_INFORMATION, False, "NEEDS_INFORMATION", False),
        (Category.DISPUTE, CaseStatus.ESCALATE, False, "ESCALATE", False),
        (Category.NON_ACTIONABLE, CaseStatus.ESCALATE, False, "SUPPRESSED", False),
        (Category.DISPUTE, CaseStatus.ESCALATE, True, "NEEDS_INFORMATION", False),
    ],
)
def test_routes(
    monkeypatch: pytest.MonkeyPatch, category: Category, status: CaseStatus,
    unreadable: bool, expected: str, drafted: bool,
) -> None:
    fake(monkeypatch, category, status, unreadable)
    state = build_graph().invoke({"case_id": "c1"})
    assert state["recommendation"].status == expected
    assert ("draft" in state) is drafted


def test_dispute_with_an_image_gets_no_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.DISPUTE, CaseStatus.READY_FOR_REVIEW, False)
    found = Extraction(elements=[], needs_human=False, image_refs=["cases/c1/photo.jpg"])
    monkeypatch.setattr(extraction, "extract", lambda _: found)
    assert "draft" not in build_graph().invoke({"case_id": "c1"})


def test_the_draft_is_saved_with_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    saved: list[object] = []
    monkeypatch.setattr(cases, "save_result", lambda *args: saved.extend(args))
    state = build_graph().invoke({"case_id": "c1"})
    assert saved[-1] == state["draft"]


def test_a_saved_analysis_is_not_bought_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    saved = triage.analyze(Extraction(elements=[], needs_human=False))
    monkeypatch.setattr(cases, "load_analysis", lambda _: saved)
    monkeypatch.setattr(triage, "analyze", lambda _: pytest.fail("called Gemini again"))
    assert build_graph().invoke({"case_id": "c1"})["analysis"] == saved
