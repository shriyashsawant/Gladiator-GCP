"""The protections a public address needs."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.safety import MAX_REQUEST_BYTES
from app.core.settings import get_settings
from app.main import create_app


@pytest.fixture
def settings_for(monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    def use(env: str) -> TestClient:
        monkeypatch.setenv("APP_ENV", env)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield use
    get_settings.cache_clear()


@pytest.mark.parametrize(("env", "shown"), [("local", 200), ("staging", 404), ("prod", 404)])
def test_the_api_description_is_only_on_a_laptop(settings_for, env: str, shown: int) -> None:  # type: ignore[no-untyped-def]
    client = settings_for(env)
    for path in ("/docs", "/openapi.json"):
        assert client.get(path).status_code == shown


def test_replies_carry_the_browser_protections(settings_for) -> None:  # type: ignore[no-untyped-def]
    reply = settings_for("local").get("/api/health")
    assert reply.headers["X-Frame-Options"] == "DENY"
    assert reply.headers["X-Content-Type-Options"] == "nosniff"
    assert reply.headers["Cache-Control"] == "no-store"


def test_a_request_that_is_too_large_is_refused(settings_for) -> None:  # type: ignore[no-untyped-def]
    client = settings_for("local")
    big = client.post("/api/login", content=b"x" * (MAX_REQUEST_BYTES + 1))
    assert (big.status_code, big.json()["code"]) == (413, "FILE_TOO_LARGE")
    unsized = client.post("/api/login", content=iter([b"x"]))  # sent in pieces, no size given
    assert unsized.status_code == 413
