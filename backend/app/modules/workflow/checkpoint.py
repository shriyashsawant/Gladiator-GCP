"""Keeps a failed run resumable, with as few reads and writes as possible.

One Firestore document per case holds the latest checkpoint. It is written only at the points
where the graph has something worth keeping. It stays while the case waits for a person, and is
deleted after the decision (or at once for noise).
"""

from functools import lru_cache
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.core.settings import get_settings

# Checkpoint when the next step is one of these: after save, after analyze, after draft, and at
# the pause for review.
KEEP_BEFORE = ("analyze", "record", "finish", "review")


class Documents(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def set(self, key: str, value: dict[str, Any]) -> None: ...
    def delete(self, key: str) -> None: ...


class MemoryDocuments:
    """For local runs and tests. Lost on restart."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        return self.data.get(key)

    def set(self, key: str, value: dict[str, Any]) -> None:
        self.data[key] = value

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.collection = firestore.Client().collection("checkpoints")

    def get(self, key: str) -> dict[str, Any] | None:
        return self.collection.document(key).get().to_dict()

    def set(self, key: str, value: dict[str, Any]) -> None:
        self.collection.document(key).set(value)

    def delete(self, key: str) -> None:
        self.collection.document(key).delete()


def _types() -> list[type]:
    """Our own classes that a saved state may contain."""
    from enum import Enum

    from pydantic import BaseModel

    from app.modules.cases import schemas as cases
    from app.modules.decisions import schemas as decisions
    from app.modules.drafts import schemas as drafts
    from app.modules.extraction import schemas as extraction
    from app.modules.retrieval import schemas as retrieval
    from app.modules.triage import schemas as triage

    modules = (cases, decisions, drafts, extraction, retrieval, triage)
    return [
        value
        for module in modules
        for value in vars(module).values()
        if isinstance(value, type) and issubclass(value, BaseModel | Enum)
    ]


class LatestCheckpoint(BaseCheckpointSaver[str]):
    def __init__(self, documents: Documents) -> None:
        super().__init__(serde=JsonPlusSerializer(allowed_msgpack_modules=_types()))
        self.documents = documents

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread = config["configurable"]["thread_id"]
        saved: RunnableConfig = {
            "configurable": {
                "thread_id": thread,
                "checkpoint_ns": "",
                "checkpoint_id": checkpoint["id"],
            }
        }
        if any(f"branch:to:{step}" in checkpoint["channel_values"] for step in KEEP_BEFORE):
            kind, data = self.serde.dumps_typed((checkpoint, metadata))
            self.documents.set(thread, {"kind": kind, "data": data})
        return saved

    def put_writes(self, *args: Any, **kwargs: Any) -> None:
        """Only needed for parallel branches. This graph runs one step at a time."""

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread = config["configurable"]["thread_id"]
        document = self.documents.get(thread)
        if document is None:
            return None
        checkpoint, metadata = self.serde.loads_typed((document["kind"], document["data"]))
        saved: RunnableConfig = {
            "configurable": {
                "thread_id": thread,
                "checkpoint_ns": "",
                "checkpoint_id": checkpoint["id"],
            }
        }
        return CheckpointTuple(saved, checkpoint, metadata, None, [])

    def delete_thread(self, thread_id: str) -> None:
        self.documents.delete(thread_id)


@lru_cache
def get_checkpointer() -> LatestCheckpoint:
    local = get_settings().app_env == "local"
    return LatestCheckpoint(MemoryDocuments() if local else FirestoreDocuments())
