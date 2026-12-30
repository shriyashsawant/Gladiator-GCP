import time
from typing import Any

import pytest

from app.core.identity import Role, User
from app.errors.domain import AppError, not_built
from app.modules.cases import review as cases
from app.modules.cases.schemas import AutomatedAuditEvent, CaseStatus, Decision, Review
from app.modules.cases.store import AuditEvents, MemoryDocuments
from app.modules.cases.views import CaseDetail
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
from app.modules.workflow.checkpoint import CaseCheckpoint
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
    monkeypatch.setattr(cases, "save_decision", lambda *_: None)
    monkeypatch.setattr(extraction, "extract", lambda _: found)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: analysis)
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


OFFICER = User(user_id="officer", role=Role.OFFICER)
AGENT = User(user_id="agent", role=Role.AGENT)
APPROVE = Review(decision=Decision.APPROVE, reason="checked", expected_version=1)


class Counting(MemoryDocuments):
    def __init__(self) -> None:
        super().__init__()
        self.reads = self.writes = 0
        self.data["c1"] = {"status": "RECEIVED", "version": 1}

    def get(self, key: str) -> dict[str, Any] | None:
        self.reads += 1
        return super().get(key)

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.writes += 1
        super().write(key, fields)

    def record_audit(
        self, key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        *, bump_version: bool = True, marker: str | None = None,
    ) -> bool:
        self.writes += 1
        return super().record_audit(
            key, version, fields, events, bump_version=bump_version, marker=marker,
        )

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        self.reads += 1  # a lock is one read and one write
        self.writes += 1
        return super().claim(key, seconds)


def use(monkeypatch: pytest.MonkeyPatch) -> Counting:
    """A new saver for every request, as after a restart. Only the documents survive."""
    documents = Counting()
    monkeypatch.setattr(service, "get_checkpointer", lambda: CaseCheckpoint(documents))
    monkeypatch.setattr(time, "sleep", lambda _: None)

    def decided(case_id: str, review: Review, *_: object) -> None:
        documents.write(case_id, {"status": "APPROVED", "checkpoint": None})

    monkeypatch.setattr(cases, "save_decision", decided)
    return documents


def general(monkeypatch: pytest.MonkeyPatch) -> Counting:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    return use(monkeypatch)


def fail(*_: object, **__: object) -> None:
    raise ValueError("down")


def test_a_run_reads_once_and_writes_four_times(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    service.process("c1", AGENT)
    case = documents.data["c1"]
    assert (documents.reads, documents.writes) == (1, 4)  # the lock, then three saves
    assert case["status"] == "READY_FOR_REVIEW" and case["category"] == "GENERAL_QUERY"
    assert case["draft"]["draft_text"] == "t" and case["checkpoint"]


def test_processing_milestones_are_audited_once(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    service.process("c1", AGENT)
    events = documents.history("c1")
    actions = [event["action"] for event in events]
    assert actions == [
        "processing_started", "extraction_ready", "classification_ready",
        "recommendation_ready", "draft_ready", "processing_completed",
        "retrieval_completed", "status_changed",
    ]
    assert events[2]["category"] == "GENERAL_QUERY"
    assert events[3]["action_code"] == "share"
    assert events[-1]["new_status"] == "READY_FOR_REVIEW"
    assert documents.data["c1"]["version"] == 1  # review's expected version is unchanged
    with pytest.raises(AppError):
        service.process("c1", AGENT)
    assert documents.history("c1") == events


def test_retrieval_failure_records_duration_without_error_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    documents = general(monkeypatch)

    def fail_search(_: Analysis) -> SopSearchResult:
        raise ValueError("customer@example.test secret")

    monkeypatch.setattr(retrieval, "search", fail_search)
    with pytest.raises(ValueError):
        service.process("c1", AGENT)
    event = next(entry for entry in documents.history("c1")
                 if entry["action"] == "retrieval_failed")
    assert event["duration_ms"] >= 0
    assert event["failure"] == "retrieval_failed"
    assert "secret" not in str(documents.history("c1"))


def test_dispute_assignment_and_automated_hold_are_audited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake(monkeypatch, Category.DISPUTE, CaseStatus.ESCALATE, False)
    documents = use(monkeypatch)
    service.process("c1", AGENT)
    actions = [event["action"] for event in documents.history("c1")]
    assert "assignment_changed" in actions and "automated_hold" in actions
    assigned = next(e for e in documents.history("c1") if e["action"] == "assignment_changed")
    assert assigned["assigned_to"] == "officer"
    assert documents.data["c1"]["status"] == "ESCALATE"


def test_noise_is_not_sent_for_review(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.NON_ACTIONABLE, CaseStatus.ESCALATE, False)
    documents = use(monkeypatch)
    service.process("c1", AGENT)
    assert documents.writes == 3
    assert documents.data["c1"]["status"] == "SUPPRESSED"
    assert documents.data["c1"]["checkpoint"] is None
    actions = [event["action"] for event in documents.history("c1")]
    assert actions.count("automated_suppression") == 1
    assert actions.count("processing_completed") == 1


def test_an_unreadable_email_waits_for_a_person(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.DISPUTE, CaseStatus.ESCALATE, True)
    documents = use(monkeypatch)
    service.process("c1", AGENT)
    assert documents.data["c1"]["status"] == "NEEDS_INFORMATION"
    assert documents.data["c1"]["checkpoint"]


def test_the_decision_resumes_the_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    monkeypatch.setattr(service, "check_review", lambda *_: None)
    service.process("c1", AGENT)
    saved: list[tuple[object, ...]] = []

    def record(*args: object) -> None:
        saved.append(args)
        documents.write("c1", {"status": "APPROVED", "checkpoint": None})

    monkeypatch.setattr(cases, "save_decision", record)
    monkeypatch.setattr(drafts, "write_draft", lambda *_: pytest.fail("drafted again"))
    documents.reads = documents.writes = 0
    service.decide("c1", APPROVE, OFFICER)
    assert (documents.reads, documents.writes) == (1, 1)
    ((case_id, review, actor, recommended, draft),) = saved
    assert (case_id, review, actor) == ("c1", APPROVE, OFFICER)
    assert recommended is not None and draft is not None
    with pytest.raises(AppError):
        service.decide("c1", APPROVE, OFFICER)


def test_a_decision_that_fails_to_save_can_be_sent_again(monkeypatch: pytest.MonkeyPatch) -> None:
    general(monkeypatch)
    monkeypatch.setattr(service, "check_review", lambda *_: None)
    service.process("c1", AGENT)
    working = cases.save_decision
    monkeypatch.setattr(cases, "save_decision", fail)
    with pytest.raises(ValueError):
        service.decide("c1", APPROVE, OFFICER)
    monkeypatch.setattr(cases, "save_decision", working)
    service.decide("c1", APPROVE, OFFICER)


def test_a_failed_draft_resumes_without_repeating_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    working = drafts.write_draft
    monkeypatch.setattr(drafts, "write_draft", fail)
    with pytest.raises(ValueError):
        service.process("c1", AGENT)
    assert documents.data["c1"]["processing_failed"] is True
    monkeypatch.setattr(drafts, "write_draft", working)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: pytest.fail("called Gemini again"))
    monkeypatch.setattr(extraction, "extract", lambda _: pytest.fail("read the email again"))
    assert service.process("c1", AGENT).status == CaseStatus.READY_FOR_REVIEW
    assert documents.data["c1"]["processing_failed"] is False


def test_a_failed_last_save_keeps_the_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    real = documents.record_audit

    def third_write_fails(
        key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        **options: Any,
    ) -> bool:
        if fields.get("draft"):
            raise ValueError("down")
        return real(key, version, fields, events, **options)

    monkeypatch.setattr(documents, "record_audit", third_write_fails)
    with pytest.raises(ValueError):
        service.process("c1", AGENT)
    monkeypatch.setattr(documents, "record_audit", real)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: pytest.fail("called Gemini again"))
    service.process("c1", AGENT)
    assert documents.data["c1"]["status"] == "READY_FOR_REVIEW"


def test_failed_processing_then_retry_has_no_duplicate_milestones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    documents = general(monkeypatch)
    original = drafts.write_draft
    monkeypatch.setattr(drafts, "write_draft", fail)
    with pytest.raises(ValueError):
        service.process("c1", AGENT)
    assert documents.data["c1"]["processing_failed"] is True
    monkeypatch.setattr(drafts, "write_draft", original)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: pytest.fail("reclassified"))
    service.process("c1", AGENT)
    actions = [e["action"] for e in documents.history("c1")]
    for action in ("processing_started", "processing_failed", "processing_retried",
                   "classification_ready", "recommendation_ready", "processing_completed"):
        assert actions.count(action) == 1
    assert documents.data["c1"]["processing_failed"] is False


def test_checkpoint_and_audit_fail_together(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    real = documents.record_audit

    def refuse_classification(
        key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        **options: Any,
    ) -> bool:
        if fields.get("category"):
            raise ValueError("history unavailable")
        return real(key, version, fields, events, **options)

    monkeypatch.setattr(documents, "record_audit", refuse_classification)
    with pytest.raises(ValueError, match="history unavailable"):
        service.process("c1", AGENT)
    assert documents.data["c1"].get("category") is None
    assert "classification_ready" not in [e["action"] for e in documents.history("c1")]
    assert documents.data["c1"]["processing_failed"] is True


def test_repeated_checkpoint_after_lost_ack_does_not_duplicate_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    documents = use(monkeypatch)
    saver = CaseCheckpoint(documents)
    real = documents.record_audit
    called = False

    def commit_then_disconnect(
        key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        **options: Any,
    ) -> bool:
        nonlocal called
        saved = real(key, version, fields, events, **options)
        if not called:
            called = True
            raise ConnectionError("ack lost")
        return saved

    monkeypatch.setattr(documents, "record_audit", commit_then_disconnect)
    milestone = [AutomatedAuditEvent(action="classification_ready", reason="Classified.")]
    saver.write_audited("c1", {"category": "DISPUTE"}, milestone, marker="checkpoint:one")
    saver.write_audited("c1", {"category": "DISPUTE"}, milestone, marker="checkpoint:one")
    assert [e["action"] for e in documents.history("c1")] == ["classification_ready"]
    assert documents.data["c1"]["category"] == "DISPUTE"


def test_a_dropped_connection_while_saving_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    real = documents.record_audit
    dropped: list[int] = []

    def drop_once(
        key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        **options: Any,
    ) -> bool:
        if not dropped:
            dropped.append(1)
            raise ConnectionError("dropped")
        return real(key, version, fields, events, **options)

    monkeypatch.setattr(documents, "record_audit", drop_once)
    service.process("c1", AGENT)
    assert documents.data["c1"]["status"] == "READY_FOR_REVIEW"
    assert dropped == [1]


def test_a_processed_or_unknown_case_is_not_run(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    documents.data["c1"]["status"] = "APPROVED"
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: pytest.fail("called Gemini"))
    for case_id, status in (("c1", 409), ("missing", 404)):
        with pytest.raises(AppError) as refused:
            service.process(case_id, AGENT)
        assert refused.value.http_status == status


def test_a_new_file_restarts_the_run_as_a_new_version(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    service.process("c1", AGENT)
    service.forget("c1")
    case = documents.data["c1"]
    assert (case["status"], case["version"], case["checkpoint"]) == ("RECEIVED", 2, None)
    service.process("c1", AGENT)
    documents.data["c1"]["status"] = "APPROVED"
    with pytest.raises(AppError):
        service.forget("c1")


@pytest.mark.parametrize("error", [ConnectionError, TimeoutError])
def test_temporary_errors_are_tried_three_times(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    fake(monkeypatch, Category.GENERAL_QUERY, CaseStatus.READY_FOR_REVIEW, False)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    calls: list[int] = []

    def broken(*_: object, **__: object) -> None:
        calls.append(1)
        raise error("busy")

    monkeypatch.setattr(triage, "analyze", broken)
    with pytest.raises(error):
        build_graph().invoke({"case_id": "c1"})
    assert len(calls) == 3


def test_our_own_errors_are_not_retried() -> None:
    assert not is_temporary(not_built("EDM-05"))


def test_a_second_run_of_the_same_case_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    analyze = triage.analyze
    refused: list[int] = []

    def click_again(found: Extraction, **_: object) -> Analysis:
        with pytest.raises(AppError) as busy:
            service.process("c1", AGENT)
        refused.append(busy.value.http_status)
        return analyze(found)

    monkeypatch.setattr(triage, "analyze", click_again)
    service.process("c1", AGENT)
    assert refused == [409]
    assert documents.data["c1"]["locked_until"] is None  # unlocked by the last save


def test_the_saved_case_has_everything_the_case_page_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    documents = general(monkeypatch)
    documents.data["c1"].update(
        case_id="c1", sender="a@example.test", subject="s", created_at="2026-02-02T10:00:00Z"
    )
    service.process("c1", AGENT)
    page = CaseDetail.model_validate(documents.data["c1"])
    assert page.analysis and page.sops and page.recommendation and page.draft


def test_a_failed_run_unlocks_the_case(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    monkeypatch.setattr(drafts, "write_draft", fail)
    with pytest.raises(ValueError):
        service.process("c1", AGENT)
    assert documents.data["c1"]["locked_until"] is None


def test_an_escalated_case_waits_for_the_officer(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    monkeypatch.setattr(service, "check_review", lambda *_: None)
    service.process("c1", AGENT)
    seen: list[Decision] = []

    def record(case_id: str, review: Review, *_: object) -> None:
        seen.append(review.decision)

    monkeypatch.setattr(cases, "save_decision", record)
    service.decide("c1", APPROVE.model_copy(update={"decision": Decision.ESCALATE}), AGENT)
    assert documents.data["c1"]["status"] == "ESCALATE" and documents.data["c1"]["checkpoint"]
    service.decide("c1", APPROVE, OFFICER)
    assert seen == [Decision.ESCALATE, Decision.APPROVE]
    with pytest.raises(AppError):
        documents.data["c1"]["status"] = "APPROVED"
        service.decide("c1", APPROVE, OFFICER)


def test_a_file_added_during_a_run_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    documents.claim("c1", 60)
    with pytest.raises(AppError):
        service.forget("c1")
    assert documents.data["c1"]["locked_until"]  # still the other run's lock


@pytest.mark.parametrize("signal", [
    {"priority": Priority.HIGH}, {"confidence": 0.4}, {"uncertain": True},
    {"instructs_the_ai": True},
])
def test_a_risky_mail_is_never_suppressed(
    monkeypatch: pytest.MonkeyPatch, signal: dict[str, object],
) -> None:
    fake(monkeypatch, Category.NON_ACTIONABLE, CaseStatus.ESCALATE, False)
    risky = triage.analyze(Extraction(elements=[], needs_human=False)).model_copy(update=signal)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: risky)
    state = build_graph().invoke({"case_id": "c1"})
    assert state["recommendation"].status == CaseStatus.ESCALATE


def test_an_officer_cannot_process_another_officers_case(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    documents.data["c1"]["assigned_to"] = "someone-else"
    with pytest.raises(AppError):
        service.process("c1", OFFICER)
    assert documents.data["c1"]["locked_until"] is None
    service.process("c1", AGENT)


def test_an_officer_cannot_process_an_unassigned_case(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    with pytest.raises(AppError) as error:
        service.process("c1", OFFICER)
    assert error.value.http_status == 403
    assert not documents.data["c1"].get("processing_failed")
    assert documents.data["c1"]["locked_until"] is None


def test_an_assigned_officer_can_process_their_dispute(monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, Category.DISPUTE, CaseStatus.READY_FOR_REVIEW, False)
    documents = use(monkeypatch)
    documents.data["c1"]["assigned_to"] = "officer"
    assert service.process("c1", OFFICER).status == CaseStatus.READY_FOR_REVIEW
    assert documents.data["c1"]["assigned_to"] == "officer"


def test_an_unfinished_story_is_not_a_processing_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)

    def not_ready(*_: object, **__: object) -> None:
        raise not_built("EDM-05")

    monkeypatch.setattr(triage, "analyze", not_ready)
    with pytest.raises(AppError) as error:
        service.process("c1", AGENT)
    assert error.value.http_status == 501
    assert documents.data["c1"]["processing_failed"] is False


def test_new_evidence_clears_the_failed_run_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    documents.data["c1"]["processing_failed"] = True
    service.forget("c1")
    assert documents.data["c1"]["processing_failed"] is False


def test_failed_classification_keeps_the_assigned_officer(monkeypatch: pytest.MonkeyPatch) -> None:
    documents = general(monkeypatch)
    documents.data["c1"]["assigned_to"] = "officer"
    monkeypatch.setattr(triage, "analyze", fail)
    with pytest.raises(ValueError):
        service.process("c1", OFFICER)
    assert documents.data["c1"]["assigned_to"] == "officer"
    assert documents.data["c1"]["processing_failed"] is True
