import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings, get_settings
from app.main import app

NEW_CASE = {"sender": "a@example.test", "subject": "Charged twice", "body": "Two debits."}


@pytest.fixture
def client() -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(app_env="local", auth_mode="dev")
    yield TestClient(app)
    app.dependency_overrides.clear()


def post_case(client: TestClient, token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    return client.post("/api/cases", json=NEW_CASE, headers=headers).status_code


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_missing_token_is_rejected(client: TestClient) -> None:
    assert post_case(client, "") == 401


def test_admin_cannot_submit_cases(client: TestClient) -> None:
    assert post_case(client, "dev-admin") == 403


def test_officer_reaches_the_unbuilt_story(client: TestClient) -> None:
    assert post_case(client, "dev-officer") == 501


@pytest.mark.parametrize("env", ["staging", "prod"])
def test_dev_tokens_fail_when_deployed(client: TestClient, env: str) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(app_env=env, auth_mode="dev")
    assert post_case(client, "dev-officer") == 401
