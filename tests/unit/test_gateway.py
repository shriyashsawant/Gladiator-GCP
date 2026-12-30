"""The public gateway passes the screen's requests to the backend, and nothing else."""

from collections.abc import Iterator

import httpx
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.core.settings import get_settings
from app.gateway import allowed, create_gateway
from app.main import create_app
from app.modules.auth import throttle


@pytest.fixture
def seen() -> list[httpx.Request]:
    return []


@pytest.fixture
def gateway(seen: list[httpx.Request]) -> Iterator[TestClient]:
    def backend(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True}, headers={"server": "hidden"})

    yield TestClient(create_gateway("http://backend", httpx.MockTransport(backend)))


def test_every_backend_address_the_screen_uses_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    get_settings.cache_clear()
    for path, methods in create_app().openapi()["paths"].items():
        example = path.replace("{case_id}", "DSP-1").replace("{name}", "a b.pdf")
        for method in methods:
            assert path == "/api/health" or allowed(method.upper(), example), (method, path)
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/health"),
        ("GET", "/api/docs"),
        ("DELETE", "/api/cases/DSP-1"),
        ("POST", "/api/events/sops"),
        ("GET", "/api/cases/DSP-1/files/%2e%2e"),
        ("GET", "/api/cases/a%2Fb/history"),
    ],
)
def test_anything_else_never_reaches_the_backend(
    gateway: TestClient, seen: list[httpx.Request], method: str, path: str
) -> None:
    assert gateway.request(method, path).status_code == 404
    assert not seen


def test_only_the_sign_in_and_the_body_are_passed_on(
    gateway: TestClient, seen: list[httpx.Request]
) -> None:
    sent = {
        "Authorization": "Bearer person",
        "X-Visitor-Address": "forged",
        "X-Forwarded-For": "forged, 203.0.113.9",
        "Cookie": "a=1",
    }
    reply = gateway.get("/api/cases?tab=closed&page=2", headers=sent)
    assert reply.json() == {"ok": True} and "server" not in reply.headers
    assert reply.headers["X-Frame-Options"] == "DENY"
    (request,) = seen
    assert str(request.url) == "http://backend/api/cases?tab=closed&page=2"
    assert request.headers["authorization"] == "Bearer person"
    assert request.headers["x-visitor-address"] == "203.0.113.9"
    assert "cookie" not in request.headers


@pytest.mark.parametrize("name", ["a%23b.pdf", "a%3Fb.pdf", "a%20b.pdf"])
def test_a_file_name_arrives_whole(
    gateway: TestClient, seen: list[httpx.Request], name: str
) -> None:
    assert gateway.get(f"/api/cases/DSP-1/files/{name}").status_code == 200
    assert seen[0].url.raw_path.decode() == f"/api/cases/DSP-1/files/{name}"


def test_a_backend_that_is_down_gives_a_clear_error() -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    client = TestClient(create_gateway("http://backend", httpx.MockTransport(down)))
    reply = client.get("/api/cases")
    assert (reply.status_code, reply.json()["retryable"]) == (503, True)


@pytest.mark.parametrize(("behind", "who"), [("true", "203.0.113.9"), ("false", "testclient")])
def test_the_visitor_address_is_trusted_only_behind_the_gateway(
    monkeypatch: pytest.MonkeyPatch, behind: str, who: str
) -> None:
    monkeypatch.setenv("BEHIND_GATEWAY", behind)
    get_settings.cache_clear()
    request = Request({"type": "http", "client": ("testclient", 1),
                       "headers": [(b"x-visitor-address", b"203.0.113.9")]})
    assert throttle.address(request) == who
    get_settings.cache_clear()
