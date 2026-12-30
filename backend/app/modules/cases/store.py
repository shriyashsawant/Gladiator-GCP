"""The case documents: one per case in Firestore `cases/{id}`."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import Lock
from typing import Any

from app.core.settings import get_settings
from app.modules.cases.schemas import DECIDED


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

    def record(
        self, key: str, fields: dict[str, Any], event_id: str, event: dict[str, Any]
    ) -> None:
        """Save the case and one history entry together. The same ID is never added twice."""
        with self._guard:
            self.data.setdefault(key, {}).update(fields)
            events = self.events.setdefault(key, [])
            if all(saved.get("id") != event_id for saved in events):
                events.append({**event, "id": event_id})

    def ids(self) -> list[str]:
        return list(self.data)

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        """Change the case and add to its history together, or do neither."""
        with self._guard:
            if not _can_decide(self.data.get(key), version):
                return False
            self.data[key].update(fields, version=version + 1)
            self.events.setdefault(key, []).append(event)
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

    def record(
        self, key: str, fields: dict[str, Any], event_id: str, event: dict[str, Any]
    ) -> None:
        ref = self.collection.document(key)
        batch = self.client.batch()
        batch.set(ref, fields, merge=list(fields))
        batch.set(ref.collection("history").document(event_id), event)
        batch.commit()

    def ids(self) -> list[str]:
        return [document.id for document in self.collection.select([]).stream()]

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        from google.cloud import firestore

        ref = self.collection.document(key)

        # A transaction: of two decisions on one version, only one succeeds.
        @firestore.transactional
        def save(transaction: Any) -> bool:
            if not _can_decide(ref.get(transaction=transaction).to_dict(), version):
                return False
            transaction.update(ref, {**fields, "version": version + 1})
            transaction.set(ref.collection("history").document(), event)
            return True

        result: bool = save(self.client.transaction())
        return result


Documents = MemoryDocuments | FirestoreDocuments


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
