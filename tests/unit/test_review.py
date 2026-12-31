from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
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


def by_people(case_id: str) -> list[dict[str, Any]]:
    """The history without the AI's own entry."""
    return [event for event in get_store().history(case_id) if event["actor_id"] != "system"]


def waiting_case(client: TestClient) -> str:
    return waiting_case_with(client, "s")


def waiting_case_with(client: TestClient, subject: str) -> str:
    mail = {"sender": "a@b.test", "subject": subject, "body": "Where is my money?"}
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
    assert len(by_people(case_id)) == 1


def test_a_dispute_goes_straight_to_the_officer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    assert get_store().get(case_id)["assigned_to"] == "officer"  # type: ignore[index]
    for decision in ("approve", "escalate", "send_back"):  # the agent can only look
        assert review(client, case_id, "agent", decision=decision).status_code == 403
    assert review(client, case_id, "other", decision="approve").status_code == 403

    done = review(client, case_id, "officer", decision="edit", edited_text="Refund started")
    assert done.json()["status"] == "APPROVED"
    event = by_people(case_id)[0]
    assert (event["recommended_text"], event["final_text"]) == ("Dear customer", "Refund started")
    assert get_store().get(case_id)["checkpoint"] is None  # type: ignore[index]
    other = client.get(f"/api/cases/{case_id}/history", headers=by("other"))
    assert other.status_code == 403


def test_the_officer_sends_a_case_back_and_the_agent_decides(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    back = review(client, case_id, "officer", decision="send_back", reason="Only a question")
    assert (back.status_code, back.json()["status"]) == (200, "READY_FOR_REVIEW")
    assert back.json()["assigned_to"] is None
    assert client.get(f"/api/cases/{case_id}", headers=by("officer")).status_code == 403

    done = review(client, case_id, "agent", decision="approve", expected_version=2)
    assert done.json()["status"] == "APPROVED"
    events = by_people(case_id)
    assert [e["action"] for e in events] == ["send_back", "approve"]
    assert events[0]["reason"] == "Only a question"


def test_the_agent_can_pass_their_case_to_the_officer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    case_id = waiting_case(client)
    assert get_store().get(case_id)["assigned_to"] is None  # type: ignore[index]
    passed = review(client, case_id, "agent", decision="escalate")
    assert (passed.json()["status"], passed.json()["assigned_to"]) == ("ESCALATE", "officer")
    done = review(client, case_id, "officer", decision="approve", expected_version=2)
    assert done.json()["status"] == "APPROVED"


def test_a_rejection_records_the_other_action(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    done = review(client, case_id, "officer", decision="reject", chosen_action="open_trace")
    assert done.json()["status"] == "REJECTED"
    event = by_people(case_id)[0]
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


def test_admin_reads_the_history_of_one_case(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    token = issue_token(User(user_id="admin", role=Role.ADMIN), get_settings())
    admin = {"Authorization": f"Bearer {token}"}
    case_id = waiting_case(client)
    history = f"/api/admin/cases/{case_id}/history"
    for who in ("agent", "officer"):
        assert client.get(history, headers=by(who)).status_code == 403
    assert client.get(history).status_code == 401
    [ai] = client.get(history, headers=admin).json()
    assert ai["action"] == "processed"

    assert review(client, case_id, "officer", decision="send_back").status_code == 200
    done = review(client, case_id, "agent", decision="approve", expected_version=2)
    assert done.status_code == 200

    events = client.get(history, headers=admin).json()
    assert [event["action"] for event in events] == ["approve", "send_back", "processed"]
    assert events[1]["reason"] == "checked"
    assert all(e["recommended_text"] is None and e["final_text"] is None for e in events)
    assert by_people(case_id)[0]["recommended_text"] == "Dear customer"
    assert client.get("/api/admin/cases/missing/history", headers=admin).status_code == 404
    assert client.get("/api/admin/cases", headers=admin).status_code == 404
    assert client.get(f"/api/cases/{case_id}", headers=admin).status_code == 403


def test_an_unreadable_case_stays_with_the_agent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    unreadable = Extraction(elements=[], needs_human=True, reason="unreadable file")
    monkeypatch.setattr(extraction, "extract", lambda _: unreadable)
    case_id = waiting_case(client)

    assert review(client, case_id, "officer", decision="approve").status_code == 403
    assert review(client, case_id, "agent", decision="approve").status_code == 403
    handed = review(client, case_id, "agent", decision="escalate")
    assert handed.status_code == 200 and handed.json()["assigned_to"] == "officer"
    version = handed.json()["version"]
    done = review(client, case_id, "officer", decision="approve", expected_version=version)
    assert done.status_code == 200 and done.json()["status"] == "APPROVED"

    # Sent back, the agent may close it.
    other = waiting_case_with(client, "Second")
    review(client, other, "agent", decision="escalate")
    review(client, other, "officer", decision="send_back", expected_version=2)
    closed = review(client, other, "agent", decision="approve", expected_version=3)
    assert closed.json()["status"] == "APPROVED"


@pytest.mark.parametrize("fields", [
    {"decision": "edit", "edited_text": "x" * 20_001},
    {"decision": "reject", "chosen_action": "x" * 201},
])
def test_a_decision_that_is_too_long_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, fields: dict[str, str]
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    case_id = waiting_case(client)
    assert review(client, case_id, "agent", **fields).status_code == 422
    assert by_people(case_id) == []


def test_only_whoever_holds_a_case_adds_files_to_it(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)  # a dispute, so the officer holds it
    url, note = f"/api/cases/{case_id}/documents", {"file": ("n.txt", b"note", "text/plain")}
    before = get_store().get(case_id)
    assert client.post(url, headers=by("agent"), files=note).status_code == 403
    assert get_store().get(case_id) == before
    assert client.post(url, headers=by("officer"), files=note).status_code == 201


def test_history_says_what_the_ai_did(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    think(monkeypatch, Category.DISPUTE)
    case_id = waiting_case(client)
    [entry] = client.get(f"/api/cases/{case_id}/history", headers=by("officer")).json()
    assert (entry["actor_id"], entry["action"]) == ("system", "processed")
    assert "Read as DISPUTE" in entry["reason"] and "Suggested: " in entry["reason"]
    assert "Rules: " in entry["reason"]


def test_a_case_is_found_by_the_end_of_its_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    think(monkeypatch, Category.GENERAL_QUERY)
    case_id = waiting_case(client)  # not a dispute, so the officer may not see it

    def find(ending: str, who: str) -> list[str]:
        response = client.get(f"/api/cases/search?ending={ending}", headers=by(who))
        return [case["case_id"] for case in response.json()]

    assert find(case_id[-3:].upper(), "agent") == [case_id]
    assert find(case_id[-3:], "officer") == []
    assert client.get("/api/cases/search?ending=ab", headers=by("agent")).status_code == 422


def test_a_case_is_found_by_the_end_of_an_order_number(client: TestClient) -> None:
    email = {"sender": "a@example.com", "subject": "Charged twice", "body": "Order ORD-900123."}
    created = client.post("/api/cases", headers=by("agent"), json=email)
    case_id = created.json()["case_id"]
    for typed in ("123", "ORD-900123", "ord-900123"):
        found = client.get(f"/api/cases/search?ending={typed}", headers=by("agent")).json()
        assert [case["case_id"] for case in found] == [case_id]
    assert client.get("/api/cases/search?ending=999", headers=by("agent")).json() == []


def test_the_inbox_is_sorted_and_lists_every_unread_email(client: TestClient) -> None:
    ids = []
    for number in range(12):
        email = {"sender": "a@example.com", "subject": f"Email {number}", "body": "Please help."}
        ids.append(client.post("/api/cases", headers=by("agent"), json=email).json()["case_id"])
    soon = datetime.now(UTC) + timedelta(hours=1)
    get_store().write(ids[0], {"act_by": soon})  # the oldest email, but the only deadline

    def inbox(query: str = "") -> dict[str, Any]:
        response = client.get(f"/api/cases?tab=act_now{query}", headers=by("agent"))
        return dict(response.json())

    def first_page(query: str = "") -> list[str]:
        return [case["case_id"] for case in inbox(query)["items"]]

    assert first_page()[:2] == [ids[0], ids[11]]  # deadline first, then the newest
    assert first_page("&sort=newest")[:2] == [ids[11], ids[10]]
    assert first_page("&sort=oldest")[:2] == [ids[0], ids[1]]
    assert sorted(inbox()["new_ids"]) == sorted(ids)  # all 12, not only the 10 shown
    assert len(inbox()["items"]) == 10 and len(inbox("&page=2")["items"]) == 2
