from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.main import app
from app.modules.cases import files
from app.modules.cases.store import MemoryDocuments, get_store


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


def test_the_agent_list_has_no_officer_cases_and_no_checkpoints(client: TestClient) -> None:
    found = client.get("/api/cases", headers=by("agent", Role.AGENT)).json()
    assert [case["case_id"] for case in found["items"]] == ["no-deadline"]
    assert all("checkpoint" not in case for case in found["items"])


def test_a_page_holds_10_cases_and_each_tab_has_a_count(client: TestClient) -> None:
    case = get_store().get("urgent") or {}
    for i in range(23):
        get_store().write(f"c{i:02}", {**case, "case_id": f"c{i:02}", "assigned_to": None})
    get_store().write("done", {**case, "case_id": "done", "status": "APPROVED"})

    def page(number: int, tab: str = "act_now") -> dict:  # type: ignore[type-arg]
        url = f"/api/cases?tab={tab}&page={number}"
        return client.get(url, headers=by("agent", Role.AGENT)).json()  # type: ignore[no-any-return]

    pages = [page(n)["items"] for n in (1, 2, 3)]
    assert [len(items) for items in pages] == [10, 10, 4]
    assert len({c["case_id"] for items in pages for c in items}) == 24
    assert page(9)["page"] == 3  # past the end shows the last page
    assert page(1, "closed")["counts"] == {
        "act_now": 24, "needs_information": 0, "no_reply": 0, "with_officer": 1, "closed": 1,
    }
    assert [c["case_id"] for c in page(1, "with_officer")["items"]] == ["urgent"]


def test_an_officer_sees_only_assigned_cases(client: TestClient) -> None:
    officer = by("officer", Role.OFFICER)
    found = client.get("/api/cases", headers=officer).json()
    assert [c["case_id"] for c in found["items"]] == ["urgent"]
    assert found["counts"]["act_now"] == 1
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
    assert client.get("/api/cases", headers=officer).json()["items"][0]["processing_failed"] is True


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


def test_record_removes_backfill_history_once_processed() -> None:
    store = MemoryDocuments()
    store.create("DSP-1", {"status": "RECEIVED"})
    store.events["DSP-1"] = [{"id": "backfill", "action": "backfill"}]

    store.record("DSP-1", {"status": "READY_FOR_REVIEW"}, "chk-1", {"action": "processed"})

    assert [e["id"] for e in store.history("DSP-1")] == ["chk-1"]
