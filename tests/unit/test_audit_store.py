"""Automated audit events and the case/history write boundary."""

import sys
from datetime import UTC, datetime
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.identity import Role
from app.modules.cases.schemas import AutomatedAuditEvent, HistoryEvent
from app.modules.cases.store import FirestoreDocuments, MemoryDocuments


def event(**changes: Any) -> AutomatedAuditEvent:
    return AutomatedAuditEvent.model_validate(
        {"action": "case_processed", "reason": "Automated triage", **changes}
    )


def test_automated_event_validates_actor_and_redacts_reason() -> None:
    found = event(reason="Card 4111 1111 1111 1111; account 12345678")
    assert found.actor_id == found.actor_role == "system"
    assert found.event_type == "automated"
    assert "4111" not in found.reason and "12345678" not in found.reason
    assert found.at.tzinfo is not None
    assert HistoryEvent.model_validate(found.model_dump()).actor_role == "system"

    for bad in ({"actor_id": "person"}, {"action": ""}, {"recommended_text": "reply"},
                {"secret": "do not save"}):
        with pytest.raises(ValidationError):
            event(**bad)

    human = HistoryEvent(actor_id="agent", actor_role=Role.AGENT, action="approve",
                         reason="checked", at=datetime.now(UTC))
    assert HistoryEvent.model_validate(human.model_dump()).actor_role is Role.AGENT


def test_memory_create_and_update_are_atomic_and_versioned() -> None:
    store = MemoryDocuments()
    created = event(action="case_received", reason="Received")
    assert store.create_audited("c1", {"version": 1, "status": "RECEIVED"}, created)
    assert not store.create_audited("c1", {"version": 99}, created)
    assert store.get("c1") == {"version": 1, "status": "RECEIVED"}
    assert [entry["action"] for entry in store.history("c1")] == ["case_received"]

    processed = event(new_status="READY_FOR_REVIEW")
    assert store.record_audit("c1", 1, {"status": "READY_FOR_REVIEW"}, processed)
    assert not store.record_audit("c1", 1, {"status": "REJECTED"}, processed)
    assert store.get("c1") == {"version": 2, "status": "READY_FOR_REVIEW"}
    assert [entry["action"] for entry in store.history("c1")] == [
        "case_received", "case_processed"
    ]
    assert not store.record_audit("missing", 1, {"status": "READY_FOR_REVIEW"}, processed)
    assert store.history("missing") == []


def test_store_revalidates_copied_event_before_any_write() -> None:
    store = MemoryDocuments()
    store.create("c1", {"version": 1, "status": "RECEIVED"})
    unsafe = event().model_copy(update={"reason": "Bearer token-value", "actor_id": "person"})
    with pytest.raises(ValidationError):
        store.record_audit("c1", 1, {"status": "READY_FOR_REVIEW"}, unsafe)
    assert store.get("c1") == {"version": 1, "status": "RECEIVED"}
    assert store.history("c1") == []
    copied = event().model_copy(update={"reason": "Bearer token-value"})
    assert store.record_audit("c1", 1, {"status": "READY_FOR_REVIEW"}, copied)
    assert "token-value" not in store.history("c1")[0]["reason"]


def test_audited_batch_is_atomic_and_checkpoint_marker_is_idempotent() -> None:
    store = MemoryDocuments()
    unsafe = event().model_copy(update={"actor_id": "someone"})
    with pytest.raises(ValidationError):
        store.create_audited("c1", {"version": 1, "status": "RECEIVED"}, [event(), unsafe])
    assert store.get("c1") is None and store.history("c1") == []

    assert store.create_audited("c1", {"version": 1, "status": "RECEIVED"}, event())
    assert store.record_audit(
        "c1", 1, {"status": "READY_FOR_REVIEW"}, [event(), event(action="draft_ready")],
        bump_version=False, marker="checkpoint:1",
    )
    assert not store.record_audit(
        "c1", 1, {"status": "READY_FOR_REVIEW"}, event(),
        bump_version=False, marker="checkpoint:1",
    )
    assert store.get("c1")["version"] == 1  # type: ignore[index]
    assert len(store.history("c1")) == 3
    assert store.append_audit("c1", event(action="duplicate_intake"))
    assert not store.append_audit("missing", event())


class AlreadyExists(Exception):
    pass


class Reference:
    next_id = 0

    def __init__(self, path: str) -> None:
        self.path = path

    def collection(self, name: str) -> "Reference":
        return Reference(f"{self.path}/{name}")

    def document(self, name: str | None = None) -> "Reference":
        if name is None:
            Reference.next_id += 1
            name = f"event-{Reference.next_id}"
        return Reference(f"{self.path}/{name}")

    def get(self, transaction: "Transaction") -> SimpleNamespace:
        return SimpleNamespace(
            to_dict=lambda: transaction.data.get(self.path),
            exists=self.path in transaction.data,
        )


class Transaction:
    def __init__(self, data: dict[str, dict[str, Any]]) -> None:
        self.data = data
        self.pending: list[tuple[str, str, dict[str, Any]]] = []

    def create(self, ref: Reference, fields: dict[str, Any]) -> None:
        if ref.path in self.data:
            raise AlreadyExists
        self.pending.append(("create", ref.path, fields))

    def update(self, ref: Reference, fields: dict[str, Any]) -> None:
        self.pending.append(("update", ref.path, fields))

    def set(self, ref: Reference, fields: dict[str, Any]) -> None:
        self.pending.append(("set", ref.path, fields))

    def commit(self) -> None:
        for _, path, fields in self.pending:
            self.data[path] = {**self.data.get(path, {}), **fields}


def fake_firestore(monkeypatch: pytest.MonkeyPatch) -> None:
    def transactional(function: Any) -> Any:
        def run(tx: Transaction) -> Any:
            result = function(tx)
            tx.commit()
            return result
        return run

    firestore = ModuleType("google.cloud.firestore")
    firestore.transactional = transactional  # type: ignore[attr-defined]
    api_core = ModuleType("google.api_core")
    exceptions = ModuleType("google.api_core.exceptions")
    exceptions.AlreadyExists = AlreadyExists  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "google.cloud.firestore", firestore)
    monkeypatch.setitem(sys.modules, "google.api_core", api_core)
    monkeypatch.setitem(sys.modules, "google.api_core.exceptions", exceptions)


def test_firestore_audit_uses_one_transaction_for_case_and_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_firestore(monkeypatch)
    data: dict[str, dict[str, Any]] = {}
    transactions: list[Transaction] = []

    def transaction() -> Transaction:
        result = Transaction(data)
        transactions.append(result)
        return result

    store = FirestoreDocuments.__new__(FirestoreDocuments)
    store.collection = Reference("cases")
    store.client = SimpleNamespace(transaction=transaction)
    assert store.create_audited("c1", {"version": 1, "status": "RECEIVED"}, event())
    assert [item[0] for item in transactions[-1].pending] == ["create", "set"]
    assert len([path for path in data if path.startswith("cases/c1/history/")]) == 1

    assert store.record_audit("c1", 1, {"status": "READY_FOR_REVIEW"}, event())
    assert [item[0] for item in transactions[-1].pending] == ["update", "set"]
    assert data["cases/c1"]["version"] == 2
    assert not store.record_audit("c1", 1, {"status": "REJECTED"}, event())
    assert transactions[-1].pending == []
    assert not store.create_audited("c1", {"version": 99}, event())
    assert transactions[-1].pending == []
    assert store.append_audit("c1", event(action="duplicate_intake"))
    assert [item[0] for item in transactions[-1].pending] == ["set"]
    assert not store.append_audit("missing", event())
    assert transactions[-1].pending == []


def test_firestore_aborts_case_write_if_history_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_firestore(monkeypatch)
    data: dict[str, dict[str, Any]] = {}

    class BrokenHistory(Transaction):
        def set(self, ref: Reference, fields: dict[str, Any]) -> None:
            raise RuntimeError("history unavailable")

    store = FirestoreDocuments.__new__(FirestoreDocuments)
    store.collection = Reference("cases")
    store.client = SimpleNamespace(transaction=lambda: BrokenHistory(data))
    with pytest.raises(RuntimeError, match="history unavailable"):
        store.create_audited("c1", {"version": 1, "status": "RECEIVED"}, event())
    assert data == {}

    data["cases/c1"] = {"version": 1, "status": "RECEIVED"}
    with pytest.raises(RuntimeError, match="history unavailable"):
        store.record_audit("c1", 1, {"status": "READY_FOR_REVIEW"}, event())
    assert data["cases/c1"] == {"version": 1, "status": "RECEIVED"}
