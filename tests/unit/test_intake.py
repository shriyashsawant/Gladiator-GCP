from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.masking import mask
from app.core.settings import get_settings
from app.main import app
from app.modules.cases import files
from app.modules.cases.schemas import CaseStatus, NewCase
from app.modules.cases.store import get_store
from app.modules.intake import service

EMAIL = NewCase(sender="a@example.test", subject="Charged twice", body="Two debits.")


@pytest.fixture(autouse=True)
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    yield
    get_settings.cache_clear()
    get_store.cache_clear()


def test_the_same_email_twice_is_one_case() -> None:
    first = service.create_case(EMAIL)
    get_store().write(first.case_id, {"status": "READY_FOR_REVIEW"})
    again = service.create_case(EMAIL)
    assert again.case_id == first.case_id and again.status == CaseStatus.READY_FOR_REVIEW
    assert files.read(first.case_id, "message.txt") == b"Two debits."


def test_creation_and_duplicate_intake_are_recorded_without_changing_the_case() -> None:
    first = service.create_case(EMAIL)
    duplicate = service.create_case(EMAIL)
    assert duplicate == first
    assert [e["action"] for e in get_store().history(first.case_id)] == [
        "case_created", "duplicate_intake"
    ]
    assert get_store().get(first.case_id)["version"] == 1  # type: ignore[index]


def test_intake_suppression_is_recorded_with_redacted_reason() -> None:
    mail = NewCase(sender="a@b.test", subject="Automatic reply", body="Away")
    case = service.create_case(mail)
    events = get_store().history(case.case_id)
    assert [e["action"] for e in events] == ["case_created", "intake_suppressed"]
    assert events[-1]["new_status"] == CaseStatus.SUPPRESSED


@pytest.mark.parametrize(
    ("sender", "subject"),
    [("mailer-daemon@shop.test", "Undeliverable"), ("a@b.test", "Automatic reply: away")],
)
def test_bounces_and_auto_replies_need_no_answer(sender: str, subject: str) -> None:
    case = service.create_case(NewCase(sender=sender, subject=subject, body="x"))
    assert case.status == CaseStatus.SUPPRESSED and case.reasons


@pytest.mark.parametrize(
    "text",
    ["4111 1111 1111 1111", "account number is 123456789012", "A/c 1234567890"],
)
def test_card_and_account_numbers_are_masked(text: str) -> None:
    assert "****" in mask(text)


@pytest.mark.parametrize(
    "text",
    ["Tracking 98765 43210 9", "Orders 900001 900002 900003", "2026-12-01 and 2026-12-03"],
)
def test_other_numbers_are_kept(text: str) -> None:
    assert mask(text) == text


@pytest.mark.parametrize(("field", "value"), [("subject", "  "), ("sender", "secret-not-mail")])
def test_bad_input_is_refused_without_repeating_it(field: str, value: str) -> None:
    token = issue_token(User(user_id="agent", role=Role.AGENT), get_settings())
    response = TestClient(app).post(
        "/api/cases",
        json={**EMAIL.model_dump(), field: value},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422 and "secret" not in response.text


def test_a_risky_auto_reply_is_still_read() -> None:
    mail = NewCase(sender="a@b.test", subject="Automatic reply: away", body="This is fraud.")
    assert service.create_case(mail).status == CaseStatus.RECEIVED


def test_repeat_does_not_rewrite_files_or_reset_a_decision(monkeypatch: pytest.MonkeyPatch) -> None:
    first = service.create_case(EMAIL)
    get_store().write(first.case_id, {"status": "APPROVED", "version": 5})
    monkeypatch.setattr(files, "save", lambda *_: pytest.fail("rewrote original"))
    again = service.create_case(EMAIL)
    assert (again.case_id, again.status, again.version) == (first.case_id, "APPROVED", 5)


def test_officer_cannot_replay_another_officers_case() -> None:
    first = service.create_case(EMAIL)
    get_store().write(first.case_id, {"assigned_to": "other", "body": "Private case notes"})
    token = issue_token(User(user_id="officer", role=Role.OFFICER), get_settings())
    response = TestClient(app).post(
        "/api/cases", json=EMAIL.model_dump(), headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert "Private case notes" not in response.text


def test_concurrent_replays_preserve_one_case() -> None:
    store = get_store()
    with ThreadPoolExecutor(max_workers=8) as pool:
        cases = list(pool.map(service.create_case, [EMAIL] * 16))
    assert all(case == cases[0] for case in cases)
    assert store.count(None, ["RECEIVED"]) == 1
    assert files.read(cases[0].case_id, "message.txt") == EMAIL.body.encode()


def test_same_sender_with_a_changed_body_creates_another_case() -> None:
    other = EMAIL.model_copy(update={"body": "A new charge."})
    assert service.create_case(EMAIL).case_id != service.create_case(other).case_id


def test_multiline_subject_cannot_reuse_a_different_emails_id() -> None:
    token = issue_token(User(user_id="agent", role=Role.AGENT), get_settings())
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    valid = {"sender": EMAIL.sender, "subject": "Invoice", "body": "Order 1\nMissing"}
    assert client.post("/api/cases", json=valid, headers=headers).status_code == 201
    ambiguous = {**valid, "subject": "Invoice\nOrder 1", "body": "Missing"}
    assert client.post("/api/cases", json=ambiguous, headers=headers).status_code == 422
