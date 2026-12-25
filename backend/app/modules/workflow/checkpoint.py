"""LangGraph checkpoints kept inside the case document, so each save is one write.

At a save point the readable case fields and the checkpoint are written together. A saver
lives for one request and reads its case document once.
"""

import time
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.errors.temporary import is_temporary
from app.modules.cases import record
from app.modules.cases.schemas import CaseStatus
from app.modules.cases.store import Documents, get_store

# Save when the next step is one of these: after reading the email, after Gemini's analysis,
# and at the pause for review.
SAVE_BEFORE = ("analyze", "retrieve", "review")
TRIES = 3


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


def _config(thread: str, checkpoint: Checkpoint) -> RunnableConfig:
    return {
        "configurable": {
            "thread_id": thread,
            "checkpoint_ns": "",
            "checkpoint_id": checkpoint["id"],
        }
    }


class CaseCheckpoint(BaseCheckpointSaver[str]):
    def __init__(self, documents: Documents) -> None:
        super().__init__(serde=JsonPlusSerializer(allowed_msgpack_modules=_types()))
        self.documents = documents
        self._loaded: dict[str, dict[str, Any] | None] = {}

    def load(self, case_id: str) -> dict[str, Any] | None:
        if case_id not in self._loaded:
            self._loaded[case_id] = self.documents.get(case_id)
        return self._loaded[case_id]

    def claim(self, case_id: str, seconds: int) -> dict[str, Any] | None:
        """Lock the case for one run. This is also the run's only read."""
        self._loaded[case_id] = self.documents.claim(case_id, seconds)
        return self._loaded[case_id]

    def release(self, case_id: str) -> None:
        if (self._loaded.get(case_id) or {}).get("locked_until"):
            self.write(case_id, {"locked_until": None})

    def write(
        self, case_id: str, fields: dict[str, Any], *, expected: dict[str, Any] | None = None,
    ) -> None:
        for attempt in range(1, TRIES + 1):
            try:
                if expected is None:
                    self.documents.write(case_id, fields)
                elif not self.documents.write_if_unchanged(case_id, expected, fields):
                    message = "The case changed. Reload and retry."
                    raise AppError(ErrorCode.BUSY, message, 409, True)
                break
            except Exception as error:
                if attempt == TRIES or not is_temporary(error):
                    raise
                time.sleep(attempt)
        previous = expected if expected is not None else self._loaded.get(case_id)
        self._loaded[case_id] = {**(previous or {}), **fields}

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        case_id = config["configurable"]["thread_id"]
        values = checkpoint["channel_values"]
        coming = [key.removeprefix("branch:to:") for key in values if key.startswith("branch:to:")]
        result = values.get("recommendation")
        if any(step in SAVE_BEFORE for step in coming):
            kind, data = self.serde.dumps_typed((checkpoint, metadata))
            saved = {"kind": kind, "data": data}
            fields = {**record.fields(values), "checkpoint": saved}
            if "review" in coming:
                fields["locked_until"] = None  # the run is over: unlock in the same write
            self.write(case_id, fields)
        elif not coming and result and result.status is CaseStatus.SUPPRESSED:
            done = {"checkpoint": None, "locked_until": None}
            self.write(case_id, {**record.fields(values), **done})
        return _config(case_id, checkpoint)

    def put_writes(self, *args: Any, **kwargs: Any) -> None:
        """Only needed for parallel branches. This graph runs one step at a time."""

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        case_id = config["configurable"]["thread_id"]
        saved = (self.load(case_id) or {}).get("checkpoint")
        if not saved:
            return None
        checkpoint, metadata = self.serde.loads_typed((saved["kind"], saved["data"]))
        return CheckpointTuple(_config(case_id, checkpoint), checkpoint, metadata, None, [])


def get_checkpointer() -> CaseCheckpoint:
    return CaseCheckpoint(get_store())
