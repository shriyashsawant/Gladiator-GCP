"""The case documents: one per case in Firestore `cases/{id}`."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import Lock
from typing import Any

from app.core.settings import get_settings
from app.modules.cases.schemas import DECIDED


class Busy(Exception):
    """Someone else holds the lock on this document."""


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

    def cases(self, fields: list[str], assigned_to: str | None) -> list[dict[str, Any]]:
        """Every case, or one officer's, with only the named fields."""
        return [
            {name: value for name, value in document.items() if name in fields}
            for document in self.data.values()
            if assigned_to is None or document.get("assigned_to") == assigned_to
        ]

    def history(self, key: str) -> list[dict[str, Any]]:
        return list(self.events.get(key, []))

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

    def cases(self, fields: list[str], assigned_to: str | None) -> list[dict[str, Any]]:
        from google.cloud import firestore

        query = self.collection.select(fields)  # leaves out the large checkpoint
        if assigned_to:
            query = query.where(filter=firestore.FieldFilter("assigned_to", "==", assigned_to))
        return [document.to_dict() or {} for document in query.stream()]

    def history(self, key: str) -> list[dict[str, Any]]:
        events = self.collection.document(key).collection("history").order_by("at")
        return [event.to_dict() for event in events.stream()]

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
