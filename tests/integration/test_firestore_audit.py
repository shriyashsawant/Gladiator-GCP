"""Real Firestore query and cursor behavior; run against the Firestore emulator."""

import os
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.main import app
from app.modules.cases import audit
from app.modules.cases.schemas import AutomatedAuditEvent, HistoryEvent
from app.modules.cases.store import FirestoreDocuments, get_store
from app.modules.retrieval.audit import get_audit

pytestmark = pytest.mark.skipif(
    not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="Firestore emulator not configured",
)


def test_firestore_admin_timeline_merges_and_filters_real_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", f"demo-edm-audit-{uuid4().hex[:12]}")
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    get_audit.cache_clear()
    try:
        documents = get_store()
        assert isinstance(documents, FirestoreDocuments)
        case_id = f"case-{uuid4().hex}"
        same_time = datetime(2030, 1, 2, 12, tzinfo=UTC)
        assert documents.create_audited(case_id, {"version": 1, "status": "RECEIVED"},
                                        AutomatedAuditEvent(
                                            action="case_received", reason="Received.",
                                            at=same_time,
                                        ))
        assert documents.record_audit(case_id, 1, {}, AutomatedAuditEvent(
            action="retrieval_completed", reason="References retrieved.", at=same_time,
            retrieval_status="matched", duration_ms=12,
        ), bump_version=False)
        assert documents.decide(case_id, 1, {"status": "APPROVED"}, HistoryEvent(
            actor_id="agent@example.test", actor_role=Role.AGENT, action="approve",
            reason="account 12345678", at=same_time, final_text="private reply",
        ).model_dump())
        index_audit = get_audit()
        for action, role in (("reindex_manual", "administrator"),
                             ("reindex_automatic", "system")):
            assert index_audit.begin(uuid4().hex, {
                "case_id": None, "actor_id": "admin" if role == "administrator" else "system",
                "actor_role": role,
                "event_type": "human" if role == "administrator" else "automated",
                "action": action, "reason": "Search index rebuilt.", "at": same_time,
                "status": "completed", "duration_ms": 3, "failure": None,
            })
        documents.client.collection("other").document(uuid4().hex).collection(
            "history"
        ).document().set(AutomatedAuditEvent(
            action="unrelated_secret", reason="account 12345678", at=same_time,
        ).model_dump())

        cursor = None
        seen = []
        while True:
            page = audit.timeline(date_from=date(2030, 1, 2), date_to=date(2030, 1, 2),
                                  limit=2, cursor=cursor)
            seen.extend(page["items"])
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert len(seen) == 5
        assert len({(entry["case_id"], entry["action"]) for entry in seen}) == 5
        assert {entry["action"] for entry in seen} == {
            "case_received", "retrieval_completed", "approve", "reindex_manual",
            "reindex_automatic",
        }
        assert "private reply" not in str(seen)
        assert "12345678" not in str(seen) and "agent@example.test" not in str(seen)
        assert [entry["action"] for entry in audit.timeline(
            case_id=case_id, status="matched",
        )["items"]] == ["retrieval_completed"]
        assert {entry["action"] for entry in audit.timeline(
            event_type="human", date_from=date(2030, 1, 2), date_to=date(2030, 1, 2),
        )["items"]} == {"approve", "reindex_manual"}

        client = TestClient(app)
        url = "/api/admin/audit-events?date_from=2030-01-02&date_to=2030-01-02"
        assert client.get(url).status_code == 401
        agent = issue_token(User(user_id="agent", role=Role.AGENT), get_settings())
        assert client.get(url, headers={"Authorization": f"Bearer {agent}"}).status_code == 403
        admin = issue_token(User(user_id="admin", role=Role.ADMIN), get_settings())
        response = client.get(url, headers={"Authorization": f"Bearer {admin}"})
        assert response.status_code == 200 and len(response.json()["items"]) == 5
    finally:
        get_settings.cache_clear()
        get_store.cache_clear()
        get_audit.cache_clear()
