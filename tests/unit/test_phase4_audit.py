"""Phase 4 retrieval, indexing, and administrator audit timeline."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.errors.domain import AppError
from app.main import app
from app.modules.cases import audit as case_audit
from app.modules.cases.schemas import AutomatedAuditEvent, HistoryEvent
from app.modules.cases.store import get_store
from app.modules.retrieval import audit as reindex_audit
from app.modules.retrieval import events as reindex_events
from app.modules.retrieval.schemas import MatchStatus, Reference, SopHit, SopSearchResult
from app.modules.workflow.checkpoint import _events
from app.sop_service import app as sop_app


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    get_settings.cache_clear()
    get_store.cache_clear()
    reindex_audit.get_audit.cache_clear()
    yield
    get_settings.cache_clear()
    get_store.cache_clear()
    reindex_audit.get_audit.cache_clear()


def headers(role: Role) -> dict[str, str]:
    token = issue_token(User(user_id=role.value, role=role), get_settings())
    return {"Authorization": f"Bearer {token}"}


def test_retrieval_details_are_audited_once_without_excerpts(local: None) -> None:
    found = SopSearchResult(
        status=MatchStatus.MATCHED,
        hits=[SopHit(sop_id="SOP-1", version="1.0", section="Procedure",
                     excerpt="Customer email a@example.test", score=0.82)],
        policies=[Reference(doc_id="POL-1", excerpt="secret", score=0.71)],
        history=[Reference(doc_id="DSP-1", excerpt="secret", score=0.68)],
    )
    events = _events(["review"], {"sops": found, "retrieval_duration_ms": 42}, {}, {})
    retrieval = next(event for event in events if event.action == "retrieval_completed")
    assert retrieval.retrieval_status == "matched" and retrieval.duration_ms == 42
    assert retrieval.sop_matches[0].model_dump() == {
        "doc_id": "SOP-1", "score": 0.82, "version": "1.0", "section": "Procedure",
    }
    assert retrieval.policy_matches[0].doc_id == "POL-1"
    assert retrieval.historical_matches[0].doc_id == "DSP-1"
    assert "secret" not in str(retrieval.model_dump())
    store = get_store()
    store.write("c1", {"version": 1, "status": "RECEIVED"})
    assert store.record_audit("c1", 1, {}, events, marker="checkpoint:1")
    assert not store.record_audit("c1", 1, {}, events, marker="checkpoint:1")
    assert len(store.history("c1")) == len(events)


def test_reindex_events_are_separate_idempotent_and_record_failure(
    local: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(reindex_audit.store, "reindex", lambda: calls.append(1))
    reindex_audit.reindex(actor_id="admin", automatic=False)
    reindex_audit.reindex(actor_id="system", automatic=True, event_id="delivery-1")
    reindex_audit.reindex(actor_id="system", automatic=True, event_id="delivery-1")
    assert len(calls) == 2
    assert {event["action"] for event in reindex_audit.get_audit().events()} == {
        "reindex_manual", "reindex_automatic",
    }
    assert get_store().history("c1") == []

    def fails() -> None:
        raise RuntimeError("customer@example.test confidential")

    monkeypatch.setattr(reindex_audit.store, "reindex", fails)
    with pytest.raises(RuntimeError):
        reindex_audit.reindex(actor_id="system", automatic=True, event_id="delivery-2")
    failed = next(event for event in reindex_audit.get_audit().events()
                  if event["status"] == "failed")
    assert failed["failure"] == "reindex_failed"
    assert "confidential" not in str(failed)
    monkeypatch.setattr(reindex_audit.store, "reindex", lambda: calls.append(1))
    reindex_audit.reindex(actor_id="system", automatic=True, event_id="delivery-2")
    assert len(reindex_audit.get_audit().events()) == 3
    assert all(event["status"] == "completed" for event in reindex_audit.get_audit().events())
    assert next(event for event in reindex_audit.get_audit().events()
                if event["failure"])["failure"] == "reindex_failed"


def test_automatic_reindex_requires_event_id(
    local: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(reindex_events, "verify_caller", lambda _: None)
    calls: list[int] = []
    monkeypatch.setattr(reindex_audit.store, "reindex", lambda: calls.append(1))
    client = TestClient(sop_app)
    payload = {"bucket": get_settings().bucket, "name": "sops/rule.md"}
    assert client.post("/api/events/sops", json=payload).status_code == 400
    for _ in range(2):
        assert client.post("/api/events/sops", json=payload,
                           headers={"ce-id": "event-1"}).status_code == 202
    assert len(calls) == 1


def test_incomplete_reindex_is_retried_after_lease(local: None) -> None:
    audit = reindex_audit.get_audit()
    started = {"status": "started", "at": datetime.now(UTC),
               "started_at": datetime.now(UTC)}
    assert audit.begin("delivery", started)
    with pytest.raises(AppError) as busy:
        audit.begin("delivery", started)
    assert busy.value.http_status == 503
    audit.local["delivery"]["started_at"] = datetime.now(UTC) - timedelta(minutes=6)
    assert audit.begin("delivery", started)


def test_admin_timeline_filters_roles_and_redacts(local: None) -> None:
    store = get_store()
    store.write("c1", {"version": 1, "status": "RECEIVED"})
    store.append_audit("c1", AutomatedAuditEvent(
        action="retrieval_completed", reason="account 12345678",
        retrieval_status="no_match", duration_ms=2,
    ))
    store.decide("c1", 1, {"status": "APPROVED"}, HistoryEvent(
        actor_id="agent", actor_role=Role.AGENT, action="approve",
        reason="a@example.test", at=datetime.now(UTC), final_text="private reply",
    ).model_dump())
    client = TestClient(app)
    url = "/api/admin/audit-events"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=headers(Role.AGENT)).status_code == 403
    result = client.get(url, headers=headers(Role.ADMIN))
    assert result.status_code == 200
    assert {event["action"] for event in result.json()["items"]} == {
        "approve", "retrieval_completed",
    }
    assert [event["at"] for event in result.json()["items"]] == sorted(
        [event["at"] for event in result.json()["items"]], reverse=True,
    )
    assert "private reply" not in result.text and "a@example.test" not in result.text
    assert "12345678" not in result.text
    old_url = "/api/admin/cases/c1/history"
    assert client.get(old_url, headers=headers(Role.AGENT)).status_code == 403
    old_result = client.get(old_url, headers=headers(Role.ADMIN))
    assert old_result.status_code == 200
    assert "private reply" not in old_result.text and "a@example.test" not in old_result.text
    filtered = client.get(url + "?case_id=c1&event_type=automated&status=no_match",
                          headers=headers(Role.ADMIN)).json()["items"]
    assert [event["action"] for event in filtered] == ["retrieval_completed"]
    assert case_audit.timeline(date_from=datetime.now(UTC).date())["items"][0]["case_id"] == "c1"


def test_admin_timeline_paginates_every_event_family(
    local: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = get_store()
    store.write("c1", {"version": 1, "status": "RECEIVED"})
    store.append_audit("c1", AutomatedAuditEvent(
        action="case_received", reason="Received.",
    ))
    store.append_audit("c1", AutomatedAuditEvent(
        action="retrieval_completed", reason="Retrieved.", retrieval_status="weak",
    ))
    store.decide("c1", 1, {"status": "APPROVED"}, HistoryEvent(
        actor_id="agent", actor_role=Role.AGENT, action="approve",
        reason="Reviewed.", at=datetime.now(UTC),
    ).model_dump())
    monkeypatch.setattr(reindex_audit.store, "reindex", lambda: None)
    reindex_audit.reindex(actor_id="admin", automatic=False)
    reindex_audit.reindex(actor_id="system", automatic=True, event_id="change-1")
    client = TestClient(app)
    path = "/api/admin/audit-events?limit=2"
    found: list[dict[str, object]] = []
    cursor = None
    while True:
        response = client.get(path + (f"&cursor={cursor}" if cursor else ""),
                              headers=headers(Role.ADMIN))
        assert response.status_code == 200
        page = response.json()
        found.extend(page["items"])
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(found) == 5
    assert {entry["action"] for entry in found} == {
        "case_received", "retrieval_completed", "approve", "reindex_manual", "reindex_automatic",
    }
    assert client.get(path + f"&status=weak&cursor={cursor or 'bad'}",
                      headers=headers(Role.ADMIN)).status_code == 400
    assert [entry["action"] for entry in case_audit.timeline(
        case_id="c1", status="weak",
    )["items"]] == ["retrieval_completed"]
