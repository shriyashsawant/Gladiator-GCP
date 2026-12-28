from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.main import app
from app.modules.cases import files
from app.modules.cases.store import get_store


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("JWT_SECRET", "s" * 32)
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_store.cache_clear()
    case = {"sender": "a@b.test", "subject": "s", "status": "RECEIVED", "version": 1,
            "created_at": datetime.now(UTC), "checkpoint": {"data": b"large"}}
    soon = datetime(2026, 1, 1, tzinfo=UTC)
    get_store().write("no-deadline", {**case, "case_id": "no-deadline"})
    get_store().write("urgent", {**case, "case_id": "urgent", "act_by": soon,
                                 "assigned_to": "officer"})
    yield TestClient(app)
    get_settings.cache_clear()
    get_store.cache_clear()


def by(name: str, role: Role) -> dict[str, str]:
    token = issue_token(User(user_id=name, role=role), get_settings())
    return {"Authorization": f"Bearer {token}"}


def test_the_list_is_urgent_first_and_without_checkpoints(client: TestClient) -> None:
    found = client.get("/api/cases", headers=by("agent", Role.AGENT)).json()
    assert [case["case_id"] for case in found] == ["urgent", "no-deadline"]
    assert all("checkpoint" not in case for case in found)


def test_an_officer_sees_only_assigned_cases(client: TestClient) -> None:
    officer = by("officer", Role.OFFICER)
    assert [c["case_id"] for c in client.get("/api/cases", headers=officer).json()] == ["urgent"]
    assert client.get("/api/cases/urgent", headers=officer).status_code == 200
    assert client.get("/api/cases/no-deadline", headers=officer).status_code == 403
    assert client.get("/api/cases/none", headers=officer).status_code == 404


def test_failed_processing_is_visible_after_reopening_the_case(client: TestClient) -> None:
    get_store().write("urgent", {"processing_failed": True})
    officer = by("officer", Role.OFFICER)
    for _ in range(2):
        case = client.get("/api/cases/urgent", headers=officer).json()
        assert case["processing_failed"] is True
        assert "checkpoint" not in case
    assert client.get("/api/cases", headers=officer).json()[0]["processing_failed"] is True


def test_officer_access_is_consistent_for_history_files_and_processing(client: TestClient) -> None:
    files.save("no-deadline", "photo.jpg", b"sample")
    officer = by("officer", Role.OFFICER)
    for suffix in ("", "/history", "/files/photo.jpg"):
        assert client.get(f"/api/cases/no-deadline{suffix}", headers=officer).status_code == 403
    assert client.post("/api/cases/no-deadline/process", headers=officer).status_code == 403
    assert not get_store().get("no-deadline").get("processing_failed")  # type: ignore[union-attr]


def test_original_image_requires_a_signed_in_authorized_reviewer(client: TestClient) -> None:
    files.save("urgent", "photo.jpg", b"sample-image")
    url = "/api/cases/urgent/files/photo.jpg"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=by("admin", Role.ADMIN)).status_code == 403
    assert client.get(url, headers=by("other", Role.OFFICER)).status_code == 403
    result = client.get(url, headers=by("officer", Role.OFFICER))
    assert result.status_code == 200 and result.content == b"sample-image"
