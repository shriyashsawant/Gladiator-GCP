"""Saving progress: LangGraph's checkpoint is kept inside the case document.

One document per case, so a save point is one write. It holds the fields people read,
plus `checkpoint`, which LangGraph uses to continue where it stopped.
"""

import time
from enum import Enum
from inspect import isclass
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
from pydantic import BaseModel

from app.errors.temporary import is_temporary
from app.modules.cases import schemas as cases
from app.modules.cases.schemas import CaseStatus
from app.modules.cases.store import Documents, get_store
from app.modules.decisions import schemas as decisions
from app.modules.drafts import schemas as drafts
from app.modules.extraction import schemas as extraction
from app.modules.retrieval import schemas as retrieval
from app.modules.triage import schemas as triage
from app.modules.workflow import audit, record

# ---- Settings ----

# Save only when the next step is one of these, not after every step.
SAVE_BEFORE = ("analyze", "retrieve", "review")
TRIES = 3

# LangGraph only rebuilds our classes from a checkpoint if they are listed.
SAVED_TYPES = [
    value
    for module in (cases, decisions, drafts, extraction, retrieval, triage)
    for value in vars(module).values()
    if isclass(value) and issubclass(value, BaseModel | Enum)
]


def _config(case_id: str, checkpoint: Checkpoint) -> RunnableConfig:
    """How LangGraph names a checkpoint. Our thread id is the case id."""
    ids = {"thread_id": case_id, "checkpoint_ns": "", "checkpoint_id": checkpoint["id"]}
    return {"configurable": ids}


def _done(state: dict[str, Any]) -> dict[str, Any]:
    """The history entry for a finished run, ready to save."""
    return {**audit.entry(state).model_dump(), "actor_role": "system"}


class CaseCheckpoint(BaseCheckpointSaver[str]):
    """Made new for each request, and used for one case only."""

    def __init__(self, documents: Documents) -> None:
        super().__init__(serde=JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES))
        self.documents = documents
        self.case: dict[str, Any] | None = None  # read once, then kept here

    # ---- The case document ----

    def load(self, case_id: str) -> dict[str, Any] | None:
        if self.case is None:
            self.case = self.documents.get(case_id)
        return self.case

    def claim(self, case_id: str, seconds: int) -> dict[str, Any] | None:
        """Read the case and lock it for one run."""
        self.case = self.documents.claim(case_id, seconds)
        return self.case

    def release(self, case_id: str) -> None:
        if self.case and self.case.get("locked_until"):
            self.write(case_id, {"locked_until": None})

    def write(self, case_id: str, fields: dict[str, Any], done: dict[str, Any] | None = None,
              done_id: str = "") -> None:
        """Write, trying again if the failure is temporary."""
        for attempt in range(1, TRIES + 1):
            try:
                if done is None:
                    self.documents.write(case_id, fields)
                else:
                    self.documents.record(case_id, fields, done_id, done)
                break
            except Exception as error:
                if attempt == TRIES or not is_temporary(error):
                    raise
                time.sleep(attempt)
        self.case = {**(self.case or {}), **fields}

    # ---- The two methods LangGraph calls ----

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Save. LangGraph calls this after every step."""
        case_id = config["configurable"]["thread_id"]
        state = checkpoint["channel_values"]
        # A "branch:to:<step>" key means that step runs next.
        next_steps = [k.removeprefix("branch:to:") for k in state if k.startswith("branch:to:")]
        result = state.get("recommendation")

        if any(step in SAVE_BEFORE for step in next_steps):
            kind, data = self.serde.dumps_typed((checkpoint, metadata))
            fields = {**record.fields(state), "checkpoint": {"kind": kind, "data": data}}
            if "review" in next_steps:
                fields["locked_until"] = None  # the run is over: unlock in the same write
            if "review" in next_steps and not state.get("escalated"):
                self.write(case_id, fields, _done(state), checkpoint["id"])
            else:
                self.write(case_id, fields)

        elif not next_steps and result and result.status is CaseStatus.SUPPRESSED:
            # Finished with nothing to answer, so there is nothing to continue.
            done = {"checkpoint": None, "locked_until": None}
            self.write(case_id, {**record.fields(state), **done}, _done(state), checkpoint["id"])

        return _config(case_id, checkpoint)

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        """Load. LangGraph calls this before it starts or continues."""
        case_id = config["configurable"]["thread_id"]
        saved = (self.load(case_id) or {}).get("checkpoint")
        if not saved:
            return None
        checkpoint, metadata = self.serde.loads_typed((saved["kind"], saved["data"]))
        return CheckpointTuple(_config(case_id, checkpoint), checkpoint, metadata, None, [])

    def put_writes(self, *args: Any, **kwargs: Any) -> None:
        """Only needed for parallel steps. Our graph runs one step at a time."""


def get_checkpointer() -> CaseCheckpoint:
    return CaseCheckpoint(get_store())
