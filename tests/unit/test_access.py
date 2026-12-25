from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.core.identity import Role, User, issue_token
from app.core.settings import Settings, get_settings
from app.errors.domain import not_built
from app.main import app
from app.modules.cases.store import MemoryDocuments
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction
from app.modules.intake import service as intake
from app.modules.intake.storage import LocalArchive
from app.modules.workflow import checkpoint

NEW_CASE = {"sender": "a@example.test", "subject": "Charged twice", "body": "Two debits."}
@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        jwt_secret="t" * 32,
        agent_password="pw-a",
        officer_password="pw",
        admin_password="pw-x",
        sqlite_path=str(tmp_path / "db"),
    )


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    documents = MemoryDocuments()
    monkeypatch.setattr(intake, "get_archive", lambda: LocalArchive(str(tmp_path)))
    monkeypatch.setattr(intake, "get_store", lambda: documents)
    monkeypatch.setattr(checkpoint, "get_store", lambda: documents)
    monkeypatch.setattr(extraction, "extract", Mock(side_effect=not_built("EDM-04")))
    return documents


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def post_case(client: TestClient, token: str, email: dict[str, object] | None = None) -> Response:
    headers = {"Authorization": f"Bearer {token}"}
    return client.post("/api/cases", json=NEW_CASE if email is None else email, headers=headers)


def login(client: TestClient, username: str, password: str) -> tuple[int, str]:
    response = client.post("/api/login", json={"username": username, "password": password})
    return response.status_code, response.json().get("access_token", "")


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("username", ["agent", "officer"])
def test_authorized_staff_create_a_case(
    client: TestClient, store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch, username: str,
) -> None:
    monkeypatch.setattr(extraction, "extract", lambda _: Extraction(elements=[], needs_human=True))
    status, token = login(client, username, "pw-a" if username == "agent" else "pw")
    assert status == 200
    response = post_case(client, token)
    assert response.status_code == 201
    case = response.json()
    saved = store.data[case["case_id"]]
    assert case["status"] == saved["status"] == "NEEDS_INFORMATION"
    assert saved["checkpoint"]
    assert case["assigned_to"] == (username if username == "officer" else None)


def test_replay_returns_existing_case(client: TestClient, store: MemoryDocuments) -> None:
    _, token = login(client, "officer", "pw")
    first = post_case(client, token).json()
    case_id = first["case_id"]
    store.write(case_id, {"status": "READY_FOR_REVIEW", "version": 2, "body": "Document text"})
    replay = post_case(client, token).json()
    assert replay == {**first, "status": "READY_FOR_REVIEW", "version": 2, "reasons": []}
    assert post_case(client, login(client, "agent", "pw-a")[1]).status_code == 404
    assert len(store.data) == 1


def test_concurrent_replays_create_one_case(client: TestClient, store: MemoryDocuments) -> None:
    _, token = login(client, "agent", "pw-a")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(post_case, client, token) for _ in range(2)]
        responses = [result.result() for result in results]
    replay = post_case(client, token).json()
    assert sorted(r.status_code for r in responses) in ([201, 201], [201, 409])
    assert all(r.json() == replay for r in responses if r.status_code == 201)
    assert len(store.data) == 1


def test_different_email_gets_a_different_case(client: TestClient, store: MemoryDocuments) -> None:
    _, token = login(client, "agent", "pw-a")
    first = post_case(client, token).json()
    other = post_case(client, token, {**NEW_CASE, "body": "Another debit."}).json()
    assert first["case_id"] != other["case_id"]
    assert len(store.data) == 2


def test_extra_headers_alone_cannot_suppress_a_request(
    client: TestClient, store: MemoryDocuments,
) -> None:
    _, token = login(client, "agent", "pw-a")
    response = client.post(
        "/api/cases", json={**NEW_CASE, "verified_notice": "BOUNCE"},
        headers={"Authorization": f"Bearer {token}", "Auto-Submitted": "auto-replied"},
    )
    assert response.status_code == 201 and response.json()["status"] == "RECEIVED"


@pytest.mark.parametrize(("field", "value"), [
    ("sender", "private-invalid-sender"),
    ("sender", "a@example..test"),
    ("subject", " \t "),
    ("subject", "private-long-subject" * 20),
    ("body", " \r\n "),
    ("body", ["private-malformed-body"]),
])
def test_invalid_email_is_rejected_without_exposing_content(
    client: TestClient, store: MemoryDocuments, caplog: pytest.LogCaptureFixture,
    field: str, value: object,
) -> None:
    _, token = login(client, "agent", "pw-a")
    response = post_case(client, token, {**NEW_CASE, field: value})
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"
    assert "private-" not in response.text + caplog.text
    assert not store.data


@pytest.mark.parametrize(("card", "account"), [
    ("1234 5678 9012 3456", " 987654321"),
    ("1234  \t5678 - 9012 / 3456", " 9876–54321"),
    ("1234\r\n5678.9012\n3456", "\r\n9876.54\n321"),
    ("1234\u00a05678\u00a09012\u00a03456", " 9876  \t54321"),
])
def test_card_and_account_numbers_are_masked_before_saving(
    client: TestClient, store: MemoryDocuments, caplog: pytest.LogCaptureFixture,
    card: str, account: str,
) -> None:
    _, token = login(client, "agent", "pw-a")
    email = {
        **NEW_CASE, "subject": "Card 1234  5678-9012 / 3456",
        "body": f"Card {card}. Please check account number:{account} for order ORD-900001.",
    }
    case = post_case(client, token, email).json()
    assert case["subject"] == "Card ****"
    assert case["body"].startswith("Card ****. Please check account number:")
    assert case["body"].endswith("**** for order ORD-900001.")
    assert card not in case["body"]
    assert account.lstrip() not in case["body"]
    saved = store.data[case["case_id"]]
    assert saved["subject"] == case["subject"]
    assert saved["body"] == case["body"]
    assert all(value not in caplog.text for value in email.values())


@pytest.mark.parametrize(("username", "password"), [("officer", "no"), ("nobody", "pw")])
def test_bad_login_is_rejected(client: TestClient, username: str, password: str) -> None:
    assert login(client, username, password)[0] == 401


def test_admin_cannot_submit_cases(client: TestClient, store: MemoryDocuments) -> None:
    assert post_case(client, login(client, "admin", "pw-x")[1]).status_code == 403
    assert not store.data


def test_forged_token_is_rejected(client: TestClient, store: MemoryDocuments) -> None:
    forged = issue_token(User(user_id="x", role=Role.OFFICER), Settings(jwt_secret="f" * 32))
    assert post_case(client, forged).status_code == 401
    assert client.post("/api/cases", json=NEW_CASE).status_code == 401
    assert not store.data


def test_officer_logs_in_and_reaches_the_unbuilt_story(client: TestClient) -> None:
    status, token = login(client, "officer", "pw")
    assert status == 200
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/cases", headers=headers).status_code == 501


def test_one_role_password_does_not_open_another(client: TestClient) -> None:
    assert login(client, "admin", "pw")[0] == 401
    assert login(client, "agent", "pw")[0] == 401
