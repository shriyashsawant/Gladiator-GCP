from collections.abc import Iterator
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
