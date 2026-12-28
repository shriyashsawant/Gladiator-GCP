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


@pytest.mark.parametrize(
    ("subject", "body"),
    [("Automatic reply: away", "Away"), ("OUT OF OFFICE: Monday", "I am away until Monday.")],
)
def test_away_replies_need_no_answer(subject: str, body: str) -> None:
    case = service.create_case(NewCase(sender="a@b.test", subject=subject, body=body))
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


@pytest.mark.parametrize(
    ("sender", "subject", "body"),
    [
        ("postmaster@shop.test", "Undeliverable", "Please help me track my order."),
        ("mailer-daemon@shop.test", "Delivery failed", "550 5.1.1 User unknown."),
        ("a@b.test", "Automatic reply: refund", "I was charged twice."),
        ("a@b.test", "Out of office: away", "I am away. Where is my parcel?"),
        ("a@b.test", "Automatic reply: dispute", "I am out of office. Please refund me."),
        ("a@b.test", "Automatic reply: chargeback", "I am away."),
        ("a@b.test", "Automatic reply: away", "I am away. I did not authorize this."),
        ("a@b.test", "Automatic reply", "I am away. Please send the invoice."),
    ],
)
def test_notice_lookalikes_stay_visible(sender: str, subject: str, body: str) -> None:
    mail = NewCase(sender=sender, subject=subject, body=body)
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
    assert len(store.cases(["case_id"], None)) == 1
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
