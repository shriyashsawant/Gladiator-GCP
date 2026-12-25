import time
from typing import Any

import pytest

from app.errors.domain import AppError, not_built
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus, Decision, Review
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
from app.modules.workflow import service
from app.modules.workflow.checkpoint import LatestCheckpoint, MemoryDocuments
from app.modules.workflow.graph import build_graph, is_temporary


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
    monkeypatch.setattr(cases, "current_status", lambda _: CaseStatus.RECEIVED)
    monkeypatch.setattr(cases, "save_intake", lambda *_: None)
    monkeypatch.setattr(cases, "save_result", lambda *_: None)
    monkeypatch.setattr(cases, "save_decision", lambda *_: None)
    monkeypatch.setattr(cases, "save_analysis", lambda *_: None)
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


class Counting(MemoryDocuments):
    def __init__(self) -> None:
        super().__init__()
        self.reads = self.writes = self.deletes = 0

    def get(self, key: str) -> dict[str, Any] | None:
        self.reads += 1
        return super().get(key)

    def set(self, key: str, value: dict[str, Any]) -> None:
        self.writes += 1
        super().set(key, value)

    def delete(self, key: str) -> None:
        self.deletes += 1
        super().delete(key)


def use(monkeypatch: pytest.MonkeyPatch) -> Counting:
    documents = Counting()
    saver = LatestCheckpoint(documents)
    monkeypatch.setattr(service, "get_checkpointer", lambda: saver)
    return documents


def test_a_successful_run_is_cheap_and_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    documents = use(monkeypatch)
    service.process("c1")
    assert (documents.writes, documents.deletes, documents.reads) == (4, 0, 2)
    assert "c1" in documents.data  # paused, waiting for a person


@pytest.mark.parametrize("failing", ["write_draft", "save_result"])
def test_a_failed_run_resumes_without_repeating_gemini(
    monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    documents = use(monkeypatch)
    module = drafts if failing == "write_draft" else cases
    working = getattr(module, failing)

    def broken(*_: object) -> None:
        raise ValueError("down")

    monkeypatch.setattr(module, failing, broken)
    with pytest.raises(ValueError):
        service.process("c1")
    assert "c1" in documents.data

    monkeypatch.setattr(module, failing, working)
    monkeypatch.setattr(triage, "analyze", lambda _: pytest.fail("called Gemini again"))
    monkeypatch.setattr(extraction, "extract", lambda _: pytest.fail("read the email again"))
    if failing == "save_result":
        monkeypatch.setattr(drafts, "write_draft", lambda *_: pytest.fail("drafted again"))
    assert service.process("c1").status == CaseStatus.READY_FOR_REVIEW
    assert "c1" in documents.data


@pytest.mark.parametrize(("error", "tries"), [(ConnectionError, 3), (TimeoutError, 3)])
def test_temporary_errors_are_tried_three_times(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception], tries: int
) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    calls: list[int] = []

    def broken(_: object) -> None:
        calls.append(1)
        raise error("busy")

    monkeypatch.setattr(triage, "analyze", broken)
    with pytest.raises(error):
        build_graph().invoke({"case_id": "c1"})
    assert len(calls) == tries


def test_our_own_errors_are_not_retried() -> None:
    assert not is_temporary(not_built("EDM-05"))


def test_a_processed_case_is_not_run_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    use(monkeypatch)
    monkeypatch.setattr(cases, "current_status", lambda _: CaseStatus.APPROVED)
    monkeypatch.setattr(triage, "analyze", lambda _: pytest.fail("called Gemini again"))
    with pytest.raises(AppError) as refused:
        service.process("c1")
    assert refused.value.http_status == 409


def test_after_a_new_file_the_email_is_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    documents = use(monkeypatch)
    working = drafts.write_draft

    def broken(*_: object) -> None:
        raise ValueError("down")

    monkeypatch.setattr(drafts, "write_draft", broken)
    with pytest.raises(ValueError):
        service.process("c1")
    service.forget("c1")
    assert documents.data == {}
    read: list[str] = []
    found = Extraction(elements=[], needs_human=False)
    monkeypatch.setattr(extraction, "extract", lambda case: read.append(case) or found)
    monkeypatch.setattr(drafts, "write_draft", working)
    service.process("c1")
    assert read == ["c1"]


APPROVE = Review(decision="approve", reason="checked", expected_version=1)


def test_noise_is_not_sent_for_review(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.NON_ACTIONABLE, CaseStatus.ESCALATE, False)
    documents = use(monkeypatch)
    service.process("c1")
    assert documents.data == {}


def test_the_decision_resumes_the_graph_and_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    documents = use(monkeypatch)
    saved: list[tuple[object, ...]] = []
    monkeypatch.setattr(cases, "save_decision", lambda *args: saved.append(args))
    service.process("c1")
    monkeypatch.setattr(drafts, "write_draft", lambda *_: pytest.fail("drafted again"))
    service.decide("c1", APPROVE, "officer")
    assert documents.data == {}
    ((case_id, review, actor, recommended, draft),) = saved
    assert (case_id, review, actor) == ("c1", APPROVE, "officer")
    assert recommended is not None and draft is not None
    with pytest.raises(AppError):
        service.decide("c1", APPROVE, "officer")


def test_a_decision_that_fails_to_save_can_be_sent_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    use(monkeypatch)
    service.process("c1")

    def broken(*_: object) -> None:
        raise ValueError("down")

    monkeypatch.setattr(cases, "save_decision", broken)
    with pytest.raises(ValueError):
        service.decide("c1", APPROVE, "officer")
    saved: list[str] = []

    def record(case: str, review: Review, *_: object) -> None:
        saved.append(review.decision)

    monkeypatch.setattr(cases, "save_decision", record)
    service.decide("c1", APPROVE.model_copy(update={"decision": Decision.REJECT}), "officer")
    assert saved == ["reject"]
