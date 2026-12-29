from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.main import app
from app.modules.cases.schemas import CaseStatus
from app.modules.cases.store import get_store
from app.modules.decisions import service as decisions
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service as drafts
from app.modules.drafts.schemas import Draft
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction
from app.modules.retrieval import service as retrieval
from app.modules.retrieval.schemas import MatchStatus, SopSearchResult
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, Priority

USERS = {"agent": Role.AGENT, "officer": Role.OFFICER, "other": Role.OFFICER}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "edm.db"))
    monkeypatch.setenv("JWT_SECRET", "s" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()
    get_store.cache_clear()


def think(monkeypatch: pytest.MonkeyPatch, category: Category) -> None:
    """Stand in for the steps that are not built yet."""
    analysis = Analysis(
        category=category,
        dispute_type=None,
        priority=Priority.LOW,
        entities=[],
        missing_facts=[],
        summary="s",
        confidence=1,
        uncertain=False,
    )
    found = SopSearchResult(status=MatchStatus.MATCHED, hits=[])
    result = Recommendation(
        status=CaseStatus.READY_FOR_REVIEW, action_code="share", reason="r", source_ids=[]
    )
    reply = Draft(action_code="share", draft_text="Dear customer", source_ids=[], missing_facts=[])
    read = Extraction(elements=[], needs_human=False)
    monkeypatch.setattr(extraction, "extract", lambda _: read)
    monkeypatch.setattr(triage, "analyze", lambda *_, **__: analysis)
    monkeypatch.setattr(retrieval, "search", lambda _: found)
    monkeypatch.setattr(decisions, "recommend", lambda *_: result)
    monkeypatch.setattr(drafts, "write_draft", lambda *_: reply)


def by(name: str) -> dict[str, str]:
    token = issue_token(User(user_id=name, role=USERS[name]), get_settings())
    return {"Authorization": f"Bearer {token}"}


def waiting_case(client: TestClient) -> str:
    mail = {"sender": "a@b.test", "subject": "s", "body": "Where is my money?"}
    case_id: str = client.post("/api/cases", json=mail, headers=by("agent")).json()["case_id"]
    assert client.post(f"/api/cases/{case_id}/process", headers=by("agent")).status_code == 200
    return case_id


def review(client: TestClient, case_id: str, who: str, **fields: Any) -> Response:
    body = {"reason": "checked", "expected_version": 1, **fields}
    return client.post(f"/api/cases/{case_id}/reviews", json=body, headers=by(who))


def test_a_general_reply_is_approved_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    case_id = waiting_case(client)
    assert review(client, case_id, "officer", decision="approve").status_code == 403
    done = review(client, case_id, "agent", decision="approve")
    assert (done.status_code, done.json()["status"]) == (200, "APPROVED")
    assert review(client, case_id, "agent", decision="approve").status_code == 409
    assert len(get_store().history(case_id)) == 1


def test_an_agent_escalates_and_the_officer_decides(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    assert review(client, case_id, "agent", decision="approve").status_code == 403
    escalated = review(client, case_id, "agent", decision="escalate")
    assert (escalated.status_code, escalated.json()["status"]) == (200, "ESCALATE")
    assert review(client, case_id, "officer", decision="approve").status_code == 409  # old version

    second = {"expected_version": 2}
    assert review(client, case_id, "other", decision="approve", **second).status_code == 403
    done = review(
        client, case_id, "officer", decision="edit", edited_text="Refund started", **second
    )
    assert done.json()["status"] == "APPROVED"

    events = client.get(f"/api/cases/{case_id}/history", headers=by("officer")).json()
    assert [e["action"] for e in events] == ["escalate", "edit"]
    assert events[1]["recommended_text"] == "Dear customer"
    assert events[1]["final_text"] == "Refund started"
    assert get_store().get(case_id)["checkpoint"] is None  # type: ignore[index]
    other = client.get(f"/api/cases/{case_id}/history", headers=by("other"))
    assert other.status_code == 403


def test_a_rejection_records_the_other_action(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    done = review(client, case_id, "officer", decision="reject", chosen_action="open_trace")
    assert done.json()["status"] == "REJECTED"
    event = get_store().history(case_id)[0]
    assert (event["recommended_action"], event["chosen_action"]) == ("share", "open_trace")


def test_a_restored_case_is_not_suppressed_again(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.NON_ACTIONABLE)
    mail = {"sender": "a@b.test", "subject": "Automatic reply", "body": "Away"}
    case_id = client.post("/api/cases", json=mail, headers=by("agent")).json()["case_id"]
    restore = f"/api/cases/{case_id}/restore"
    get_store().write(case_id, {"processing_failed": True})
    assert client.post(restore, json={"reason": "x"}, headers=by("officer")).status_code == 403
    assert client.post(restore, json={"reason": "real"}, headers=by("agent")).status_code == 200
    replay = client.post("/api/cases", json=mail, headers=by("agent")).json()
    assert replay["case_id"] == case_id and replay["status"] == "RECEIVED"
    assert replay["reasons"] == [] and replay["version"] == 2
    assert get_store().get(case_id)["processing_failed"] is False  # type: ignore[index]
    assert client.post(restore, json={"reason": "real"}, headers=by("agent")).status_code == 409
    result = client.post(f"/api/cases/{case_id}/process", headers=by("agent"))
    assert result.json()["status"] == "READY_FOR_REVIEW"


def test_admin_reads_history_for_the_selected_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that admins can select a case and read only its history."""
    think(monkeypatch, Category.DISPUTE)
    token = issue_token(User(user_id="admin", role=Role.ADMIN), get_settings())
    admin = {"Authorization": f"Bearer {token}"}
    path = "/api/admin/cases"
    assert client.get(path, headers=admin).json() == []

    case_id = waiting_case(client)
    history = f"{path}/{case_id}/history"
    for endpoint in (path, history):
        assert client.get(endpoint, headers=by("agent")).status_code == 403
        assert client.get(endpoint, headers=by("officer")).status_code == 403
        assert client.get(endpoint).status_code == 401
    assert client.get(history, headers=admin).json() == []
    assert review(client, case_id, "agent", decision="escalate").status_code == 200
    approved = review(client, case_id, "officer", decision="approve", expected_version=2)
    assert approved.status_code == 200

    mail = {"sender": "a@b.test", "subject": "Automatic reply", "body": "Away"}
    other_case = client.post("/api/cases", json=mail, headers=by("agent")).json()["case_id"]
    assert client.get(path, headers=admin).json() == sorted([case_id, other_case])
    assert client.get(f"{path}/{other_case}/history", headers=admin).json() == []

    events = client.get(history, headers=admin).json()
    assert [event["action"] for event in events] == ["approve", "escalate"]
    assert events[1]["reason"] == "checked"
    assert events[1]["recommended_text"] == "Dear customer"
    assert client.get(f"{path}/missing/history", headers=admin).status_code == 404
    assert client.get(f"/api/cases/{case_id}", headers=admin).status_code == 403


def test_a_held_case_with_no_category_goes_to_the_officer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    unreadable = Extraction(elements=[], needs_human=True, reason="unreadable file")
    monkeypatch.setattr(extraction, "extract", lambda _: unreadable)
    case_id = waiting_case(client)

    assert review(client, case_id, "agent", decision="approve").status_code == 403
    handed = review(client, case_id, "agent", decision="escalate")
    assert handed.status_code == 200 and handed.json()["assigned_to"] == "officer"
    version = handed.json()["version"]
    done = review(client, case_id, "officer", decision="approve", expected_version=version)
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"
