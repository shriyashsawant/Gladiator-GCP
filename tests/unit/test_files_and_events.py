from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import models
from app.core.identity import Role, User, issue_token
from app.core.settings import Settings, get_settings
from app.errors.domain import AppError
from app.main import app
from app.modules.cases import files
from app.modules.cases.store import get_store
from app.modules.retrieval import index_file
from app.sop_service import app as sop_app


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    yield get_settings()
    get_settings.cache_clear()
    get_store.cache_clear()


def get(settings: Settings, user: str, role: Role, path: str) -> int:
    token = issue_token(User(user_id=user, role=role), settings)
    response = TestClient(app).get(path, headers={"Authorization": f"Bearer {token}"})
    return response.status_code


def test_only_the_right_people_download_a_file(settings: Settings) -> None:
    files.save("c1", "photo.jpg", b"jpg")
    get_store().write("c1", {"category": "DISPUTE", "assigned_to": "officer"})
    url = "/api/cases/c1/files/photo.jpg"
    assert get(settings, "officer", Role.OFFICER, url) == 200
    assert get(settings, "other", Role.OFFICER, url) == 403
    get_store().write("c1", {"category": "GENERAL_QUERY"})  # officers see assigned cases only
    assert get(settings, "other", Role.OFFICER, url) == 403
    assert get(settings, "admin", Role.ADMIN, url) == 403
    assert get(settings, "officer", Role.OFFICER, "/api/cases/c1/files/none.jpg") == 404


@pytest.mark.parametrize("name", ["../secret.txt", ".env", "page.html", "a/b.pdf"])
def test_unsafe_names_are_refused(name: str) -> None:
    with pytest.raises(AppError):
        files.path_of("c1", name)


def test_an_unsigned_sop_event_is_refused(settings: Settings) -> None:
    event = {"bucket": "b", "name": "sops/a.md"}
    assert TestClient(sop_app).post("/api/events/sops", json=event).status_code == 401
    assert TestClient(app).post("/api/events/sops", json=event).status_code in (404, 405)


def test_the_api_reads_what_the_sop_service_publishes(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Fake:
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[1.0] for _ in texts]

    monkeypatch.setattr(models, "embeddings", Fake)
    monkeypatch.setattr(index_file, "_cached", None)
    assert index_file.latest() is None
    index_file.publish(["SOP-1#1"], ["Refund in 5 days"], [{"sop_id": "SOP-1"}])
    found = index_file.latest()
    assert found and found[1]["vectors"] == [[1.0]]

    monkeypatch.setattr(index_file, "_cached", None)
    monkeypatch.setattr(index_file, "_model_name", lambda: "another-model")
    with pytest.raises(RuntimeError):
        index_file.latest()
