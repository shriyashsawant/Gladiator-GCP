import pytest

from app.modules.cases.schemas import CaseStatus, NewCase
from app.modules.cases.store import MemoryDocuments
from app.modules.intake import service


@pytest.mark.parametrize(("notice", "reason"), [
    (service.VerifiedNotice.BOUNCE, "Verified delivery failure."),
    (service.VerifiedNotice.AUTO_REPLY, "Verified automatic reply."),
])
def test_verified_notice_is_suppressed_and_replays(
    monkeypatch: pytest.MonkeyPatch, notice: service.VerifiedNotice, reason: str,
) -> None:
    store = MemoryDocuments()
    monkeypatch.setattr(service, "get_store", lambda: store)
    # The mail source already verified the notice before passing it to intake.
    new = NewCase(sender="notify@example.test", subject="Notice", body="Automatic notification.")
    case = service.create_case(new, verified_notice=notice)
    assert case.status == CaseStatus.SUPPRESSED
    assert case.reasons == [reason]
    assert store.get(case.case_id) == case.model_dump(mode="json")
    assert service.create_case(new) == case
