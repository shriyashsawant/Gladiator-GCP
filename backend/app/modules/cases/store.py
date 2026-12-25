"""The case documents: one per case in Firestore `cases/{id}`."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from threading import RLock
from typing import Any, Protocol

from google.api_core.exceptions import Conflict, FailedPrecondition, NotFound, PreconditionFailed
from google.cloud.firestore_v1 import LastUpdateOption

from app.core.settings import get_settings


class Busy(Exception):
    """Someone else holds the lock on this document."""


def _claimed(document: dict[str, Any], seconds: int) -> dict[str, Any]:
    now = datetime.now(UTC)
    until = document.get("locked_until")
    if until and until > now:
        raise Busy
    return {"locked_until": now + timedelta(seconds=seconds)}


class Documents(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def write(self, key: str, fields: dict[str, Any]) -> None:
        """Replace these fields and keep the others. Creates the document if missing."""

    def write_if_unchanged(
        self, key: str, expected: dict[str, Any] | None, fields: dict[str, Any],
    ) -> bool:
        """Publish against a previously authorized snapshot. None requires an absent case."""
        ...

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        """Write a new document. False, and nothing changes, if it already exists."""

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        """Read the document and lock it, in one step. None if missing, Busy if locked."""


class MemoryDocuments:
    """For local runs and tests. Lost on restart."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}
        self._lock = RLock()

    def get(self, key: str) -> dict[str, Any] | None:
        document = self.data.get(key)
        return None if document is None else dict(document)

    def write(self, key: str, fields: dict[str, Any]) -> None:
        with self._lock:
            self.data[key] = {**self.data.get(key, {}), **fields}

    def write_if_unchanged(
        self, key: str, expected: dict[str, Any] | None, fields: dict[str, Any],
    ) -> bool:
        with self._lock:
            if self.data.get(key) != expected:
                return False
            self.write(key, fields)
            return True

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        return self.write_if_unchanged(key, None, fields)

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        with self._lock:
            if key not in self.data:
                return None
            self.data[key] = {**self.data[key], **_claimed(self.data[key], seconds)}
            return dict(self.data[key])


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.client = firestore.Client()
        self.collection = self.client.collection("cases")

    def get(self, key: str) -> dict[str, Any] | None:
        return self.collection.document(key).get().to_dict()

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.collection.document(key).set(fields, merge=list(fields))  # type: ignore[arg-type]

    def write_if_unchanged(
        self, key: str, expected: dict[str, Any] | None, fields: dict[str, Any],
    ) -> bool:
        document = self.collection.document(key)
        try:
            if expected is None:
                document.create(fields)
            else:
                current = document.get()
                if current.to_dict() != expected or current.update_time is None:
                    return False
                document.update(fields, option=LastUpdateOption(current.update_time))
        except (Conflict, FailedPrecondition, NotFound, PreconditionFailed):
            return False
        return True

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        return self.write_if_unchanged(key, None, fields)

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        from google.cloud import firestore

        ref = self.collection.document(key)

        def lock(transaction: Any) -> dict[str, Any] | None:
            document = ref.get(transaction=transaction).to_dict()
            if document is None:
                return None
            claimed = _claimed(document, seconds)
            transaction.update(ref, claimed)
            return {**document, **claimed}

        result: dict[str, Any] | None = firestore.transactional(lock)(self.client.transaction())
        return result


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
