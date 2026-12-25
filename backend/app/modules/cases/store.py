"""The case documents: one per case in Firestore `cases/{id}`."""

from functools import lru_cache
from threading import RLock
from typing import Any, Protocol

from google.api_core.exceptions import Conflict, FailedPrecondition, NotFound, PreconditionFailed
from google.cloud.firestore_v1 import LastUpdateOption

from app.core.settings import get_settings


class Documents(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def write(self, key: str, fields: dict[str, Any]) -> None:
        """Replace these fields and keep the others. Creates the document if missing."""

    def write_if_unchanged(
        self, key: str, expected: dict[str, Any] | None, fields: dict[str, Any],
    ) -> bool:
        """Publish against a previously authorized snapshot. None requires an absent case."""
        ...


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


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.collection = firestore.Client().collection("cases")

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


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
