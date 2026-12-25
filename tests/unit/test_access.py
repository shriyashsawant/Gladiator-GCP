from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import Settings, get_settings
from app.main import app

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
def client(settings: Settings) -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def post_case(client: TestClient, token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    return client.post("/api/cases", json=NEW_CASE, headers=headers).status_code


def login(client: TestClient, username: str, password: str) -> tuple[int, str]:
    response = client.post("/api/login", json={"username": username, "password": password})
    return response.status_code, response.json().get("access_token", "")


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_officer_logs_in_and_reaches_the_unbuilt_story(client: TestClient) -> None:
    status, token = login(client, "officer", "pw")
    assert status == 200
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/cases", headers=headers).status_code == 501


@pytest.mark.parametrize(("username", "password"), [("officer", "no"), ("nobody", "pw")])
def test_bad_login_is_rejected(client: TestClient, username: str, password: str) -> None:
    assert login(client, username, password)[0] == 401


def test_admin_cannot_submit_cases(client: TestClient) -> None:
    assert post_case(client, login(client, "admin", "pw-x")[1]) == 403


def test_forged_token_is_rejected(client: TestClient) -> None:
    forged = issue_token(User(user_id="x", role=Role.OFFICER), Settings(jwt_secret="f" * 32))
    assert post_case(client, forged) == 401
    assert post_case(client, "") == 401


def test_one_role_password_does_not_open_another(client: TestClient) -> None:
    assert login(client, "admin", "pw")[0] == 401
    assert login(client, "agent", "pw")[0] == 401
