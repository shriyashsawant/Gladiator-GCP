"""Every API request leaves one log line, without what was sent."""

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.settings import get_settings
from app.gateway import create_gateway
from app.main import create_app

PASSWORD = "p" * 32


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "local")  # the in-memory store, not Firestore
    monkeypatch.setenv("AGENT_PASSWORD", PASSWORD)
    monkeypatch.setenv("JWT_SECRET", "s" * 32)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line[:1] == "{"]


def test_a_sign_in_names_the_user_but_never_the_password(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    reply = client.post("/api/login", json={"username": "agent", "password": PASSWORD})
    token = reply.json()["access_token"]
    client.get("/api/cases/DSP-missing", headers={"Authorization": f"Bearer {token}"})
    out = capsys.readouterr().out
    assert PASSWORD not in out and token not in out
    signed_in, opened = [json.loads(line) for line in out.splitlines() if line[:1] == "{"]
    assert (signed_in["user"], signed_in["status"]) == ("agent", 200)
    assert (opened["user"], opened["case_id"], opened["status"]) == ("agent", "DSP-missing", 404)
    assert opened["error"] == "NOT_FOUND"


def test_the_error_shown_has_the_id_that_is_logged(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    reply = client.get("/api/cases", headers={"X-Request-ID": "f" * 32})
    (line,) = lines(capsys)
    assert reply.json()["request_id"] == line["request_id"] == reply.headers["X-Request-ID"]
    assert line["request_id"] != "f" * 32  # not behind a gateway, so the visitor's is ignored
    assert "user" not in line


def test_the_gateway_and_backend_share_one_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BEHIND_GATEWAY", "true")
    get_settings.cache_clear()
    backend = httpx.ASGITransport(app=create_app())
    reply = TestClient(create_gateway("http://backend", backend)).get(
        "/api/cases", headers={"X-Request-ID": "f" * 32}
    )
    behind, front = lines(capsys)
    assert behind["request_id"] == front["request_id"] == reply.json()["request_id"]
    assert front["request_id"] != "f" * 32
