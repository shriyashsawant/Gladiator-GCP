"""The case documents: one per case in Firestore `cases/{id}`."""

from functools import lru_cache
from typing import Any, Protocol

from app.core.settings import get_settings


class Documents(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def write(self, key: str, fields: dict[str, Any]) -> None:
        """Replace these fields and keep the others. Creates the document if missing."""


class MemoryDocuments:
    """For local runs and tests. Lost on restart."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        document = self.data.get(key)
        return None if document is None else dict(document)

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.data[key] = {**self.data.get(key, {}), **fields}


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.collection = firestore.Client().collection("cases")

    def get(self, key: str) -> dict[str, Any] | None:
        return self.collection.document(key).get().to_dict()

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.collection.document(key).set(fields, merge=list(fields))  # type: ignore[arg-type]


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
