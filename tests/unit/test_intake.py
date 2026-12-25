import pytest

from app.core.identity import Role, User
from app.errors.domain import AppError
from app.modules.cases.schemas import CaseStatus, NewCase
from app.modules.cases.store import MemoryDocuments
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction, TextElement
from app.modules.intake import service
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, Priority
from app.modules.workflow import checkpoint
from app.modules.workflow import service as workflow

OFFICER = User(user_id="officer", role=Role.OFFICER)
EMAIL = NewCase(sender="person@example.test", subject="Order", body="Card 1234 5678 9012 3456")


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    documents = MemoryDocuments()
    monkeypatch.setattr(service, "get_store", lambda: documents)
    monkeypatch.setattr(checkpoint, "get_store", lambda: documents)
    return documents


@pytest.mark.parametrize(("notice", "reason"), [
    (service.VerifiedNotice.BOUNCE, "Verified delivery failure."),
    (service.VerifiedNotice.AUTO_REPLY, "Verified automatic reply."),
])
def test_verified_notice_is_suppressed_and_replays(
    store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch,
    notice: service.VerifiedNotice, reason: str,
) -> None:
    monkeypatch.setattr(workflow, "process_locked", lambda *_: pytest.fail("ran a verified notice"))
    # The mail source already verified the notice before passing it to intake.
    new = NewCase(sender="notify@example.test", subject="Notice", body="Automatic notification.")
    case = service.create_case(new, verified_notice=notice)
    assert case.status == CaseStatus.SUPPRESSED
    assert case.reasons == [reason]
    assert store.get(case.case_id) == {**case.model_dump(mode="json"), "submitted_body": case.body}
    assert service.create_case(new) == case


def test_failed_manual_workflow_can_resume(
    store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def extract(case_id: str) -> Extraction:
        saved = store.data[case_id]
        assert saved["body"] == saved["submitted_body"] == "Card ****"
        with pytest.raises(AppError) as running:
            service.create_case(EMAIL, user=OFFICER)
        assert running.value.http_status == 409
        text = TextElement(source_id="evidence", page=None, text="Extracted document text")
        return Extraction(elements=[text], needs_human=False)

    def fail(_: Extraction) -> Analysis:
        raise ValueError("private processing error")

    monkeypatch.setattr(extraction, "extract", extract)
    monkeypatch.setattr(triage, "analyze", fail)
    case = service.create_case(EMAIL, user=OFFICER)
    assert case.status == CaseStatus.RECEIVED and case.case_id in case.reasons[0]
    assert case.body == "Card ****"
    saved = store.data[case.case_id]
    assert saved["checkpoint"] and saved["submitted_body"] == case.body
    assert service.create_case(EMAIL, user=OFFICER) == case

    monkeypatch.setattr(extraction, "extract", lambda _: pytest.fail("repeated extraction"))
    noise = Analysis(
        category=Category.NON_ACTIONABLE, dispute_type=None, priority=Priority.LOW,
        entities=[], missing_facts=[], summary="Synthetic noise", confidence=1, uncertain=False,
    )
    monkeypatch.setattr(triage, "analyze", lambda _: noise)
    assert workflow.process(case.case_id, OFFICER).status == CaseStatus.SUPPRESSED


def test_manual_submission_must_save_before_processing(
    store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(store, "write_if_unchanged", lambda *_: False)
    monkeypatch.setattr(workflow, "process_locked", lambda *_: pytest.fail("ran before save"))
    with pytest.raises(AppError) as refused:
        service.create_case(EMAIL, user=OFFICER)
    assert refused.value.http_status == 409 and not store.data
