from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.main import app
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
