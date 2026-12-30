"""The case documents: one per case in Firestore `cases/{id}`."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import Lock
from typing import Any

from app.core.settings import get_settings
from app.modules.cases.schemas import DECIDED, AutomatedAuditEvent


class Busy(Exception):
    """Someone else holds the lock on this document."""


ANY = "*"  # as a holder: every case, whoever has it


def _can_decide(document: dict[str, Any] | None, version: int) -> bool:
    """Nobody else has decided or changed the case since `version`."""
    if document is None or document["version"] != version:
        return False
    return document["status"] not in DECIDED


def _claimed(document: dict[str, Any], seconds: int) -> dict[str, Any]:
    now = datetime.now(UTC)
    until = document.get("locked_until")
    if until and until > now:
        raise Busy
    return {"locked_until": now + timedelta(seconds=seconds)}


AuditEvents = AutomatedAuditEvent | Sequence[AutomatedAuditEvent]


def _audit_fields(events: AuditEvents) -> list[dict[str, Any]]:
    """Revalidate copied events too, so they cannot bypass redaction."""
    selected = [events] if isinstance(events, AutomatedAuditEvent) else list(events)
    if not selected:
        raise ValueError("At least one audit event is required.")
    checked = [AutomatedAuditEvent.model_validate(event.model_dump()) for event in selected]
    return [{**event.model_dump(), "actor_role": event.actor_role.value} for event in checked]


def _can_record(document: dict[str, Any] | None, version: int, marker: str | None) -> bool:
    if not _can_decide(document, version):
        return False
    return marker is None or (document is not None and document.get("audit_marker") != marker)


# ---- In memory: for local runs and tests ----


class MemoryDocuments:
    """Lost on restart."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self._guard = Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        document = self.data.get(key)
        return None if document is None else dict(document)

    def write(self, key: str, fields: dict[str, Any]) -> None:
        """Replace these fields and keep the others. Creates the document if missing."""
        self.data[key] = {**self.data.get(key, {}), **fields}

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        """Write a new document. False, and nothing changes, if it already exists."""
        with self._guard:
            if key in self.data:
                return False
            self.data[key] = dict(fields)
            return True

    def create_audited(
        self, key: str, fields: dict[str, Any], events: AuditEvents
    ) -> bool:
        saved = _audit_fields(events)
        with self._guard:
            if key in self.data:
                return False
            self.data[key] = dict(fields)
            self.events[key] = saved
            return True

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        """Read and lock in one step. None if missing, Busy if already locked."""
        with self._guard:
            if key not in self.data:
                return None
            self.data[key].update(_claimed(self.data[key], seconds))
            return dict(self.data[key])

    def cases(
        self, fields: list[str], holder: str | None, statuses: list[str], skip: int, limit: int
    ) -> list[dict[str, Any]]:
        """One page of the holder's cases (None: the agent's), nearest deadline first."""
        found = sorted(
            self._matching(holder, statuses),
            key=lambda d: (d.get("act_by") is not None, d.get("act_by") or 0, d.get("case_id", "")),
        )
        return [{k: v for k, v in d.items() if k in fields} for d in found[skip : skip + limit]]

    def count(self, holder: str | None, statuses: list[str]) -> int:
        return len(self._matching(holder, statuses))

    def _matching(self, holder: str | None, statuses: list[str]) -> list[dict[str, Any]]:
        return [
            document
            for document in self.data.values()
            if document.get("status") in statuses
            and (holder == ANY or document.get("assigned_to") == holder)
        ]

    def history(self, key: str) -> list[dict[str, Any]]:
        return list(self.events.get(key, []))

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        """Change the case and add to its history together, or do neither."""
        return self._record(key, version, fields, [event], True, None)

    def _record(
        self, key: str, version: int, fields: dict[str, Any], events: list[dict[str, Any]],
        bump_version: bool, marker: str | None,
    ) -> bool:
        with self._guard:
            if not _can_record(self.data.get(key), version, marker):
                return False
            updated = {**fields, "version": version + int(bump_version)}
            if marker is not None:
                updated["audit_marker"] = marker
            self.data[key].update(updated)
            self.events.setdefault(key, []).extend(events)
            return True

    def record_audit(
        self, key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        *, bump_version: bool = True, marker: str | None = None,
    ) -> bool:
        return self._record(key, version, fields, _audit_fields(events), bump_version, marker)

    def append_audit(self, key: str, event: AutomatedAuditEvent) -> bool:
        saved = _audit_fields(event)[0]
        with self._guard:
            if key not in self.data:
                return False
            self.events.setdefault(key, []).append(saved)
            return True


# ---- Firestore: the same methods ----


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.client = firestore.Client()
        self.collection = self.client.collection("cases")

    def get(self, key: str) -> dict[str, Any] | None:
        return self.collection.document(key).get().to_dict()

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.collection.document(key).set(fields, merge=list(fields))  # type: ignore[arg-type]

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        from google.api_core.exceptions import AlreadyExists

        try:
            self.collection.document(key).create(fields)
        except AlreadyExists:
            return False
        return True

    def create_audited(
        self, key: str, fields: dict[str, Any], events: AuditEvents
    ) -> bool:
        from google.api_core.exceptions import AlreadyExists
        from google.cloud import firestore

        ref = self.collection.document(key)
        saved = _audit_fields(events)

        @firestore.transactional
        def save(transaction: Any) -> None:
            transaction.create(ref, fields)
            for event in saved:
                transaction.set(ref.collection("history").document(), event)

        try:
            save(self.client.transaction())
        except AlreadyExists:
            return False
        return True

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        from google.cloud import firestore

        ref = self.collection.document(key)

        # A transaction: two requests cannot both take the lock.
        @firestore.transactional
        def lock(transaction: Any) -> dict[str, Any] | None:
            document: dict[str, Any] | None = ref.get(transaction=transaction).to_dict()
            if document is None:
                return None
            claimed = _claimed(document, seconds)
            transaction.update(ref, claimed)
            return {**document, **claimed}

        result: dict[str, Any] | None = lock(self.client.transaction())
        return result

    def cases(
        self, fields: list[str], holder: str | None, statuses: list[str], skip: int, limit: int
    ) -> list[dict[str, Any]]:
        # Reads only this page (and, for later pages, the cases skipped over).
        query = self._matching(holder, statuses).order_by("act_by")
        page = query.select(fields).offset(skip).limit(limit)  # leaves out the large checkpoint
        return [document.to_dict() or {} for document in page.stream()]

    def count(self, holder: str | None, statuses: list[str]) -> int:
        # Firestore counts from its index: one read for up to 1,000 cases.
        return int(self._matching(holder, statuses).count().get()[0][0].value)

    def _matching(self, holder: str | None, statuses: list[str]) -> Any:
        from google.cloud import firestore

        query = self.collection.where(filter=firestore.FieldFilter("status", "in", statuses))
        if holder != ANY:  # == None matches a case assigned to nobody
            query = query.where(filter=firestore.FieldFilter("assigned_to", "==", holder))
        return query

    def history(self, key: str) -> list[dict[str, Any]]:
        events = self.collection.document(key).collection("history").order_by("at")
        return [event.to_dict() for event in events.stream()]

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        return self._record(key, version, fields, [event], True, None)

    def _record(
        self, key: str, version: int, fields: dict[str, Any], events: list[dict[str, Any]],
        bump_version: bool, marker: str | None,
    ) -> bool:
        from google.cloud import firestore

        ref = self.collection.document(key)

        # A transaction: of two decisions on one version, only one succeeds.
        @firestore.transactional
        def save(transaction: Any) -> bool:
            if not _can_record(ref.get(transaction=transaction).to_dict(), version, marker):
                return False
            updated = {**fields, "version": version + int(bump_version)}
            if marker is not None:
                updated["audit_marker"] = marker
            transaction.update(ref, updated)
            for event in events:
                transaction.set(ref.collection("history").document(), event)
            return True

        result: bool = save(self.client.transaction())
        return result

    def record_audit(
        self, key: str, version: int, fields: dict[str, Any], events: AuditEvents,
        *, bump_version: bool = True, marker: str | None = None,
    ) -> bool:
        return self._record(key, version, fields, _audit_fields(events), bump_version, marker)

    def append_audit(self, key: str, event: AutomatedAuditEvent) -> bool:
        from google.cloud import firestore

        ref = self.collection.document(key)
        saved = _audit_fields(event)[0]

        @firestore.transactional
        def save(transaction: Any) -> bool:
            if not ref.get(transaction=transaction).exists:
                return False
            transaction.set(ref.collection("history").document(), saved)
            return True

        result: bool = save(self.client.transaction())
        return result


Documents = MemoryDocuments | FirestoreDocuments


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
