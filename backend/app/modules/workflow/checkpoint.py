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

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.errors.temporary import is_temporary
from app.modules.cases import schemas as cases
from app.modules.cases.schemas import AutomatedAuditEvent, CaseStatus
from app.modules.cases.store import Documents, get_store
from app.modules.decisions import schemas as decisions
from app.modules.drafts import schemas as drafts
from app.modules.extraction import schemas as extraction
from app.modules.retrieval import schemas as retrieval
from app.modules.triage import schemas as triage
from app.modules.workflow import record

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


def _outcome_events(next_steps: list[str], state: dict[str, Any]) -> list[AutomatedAuditEvent]:
    events: list[AutomatedAuditEvent] = []
    result = state.get("recommendation")
    if "review" in next_steps and not state.get("escalated"):
        if result and state.get("sops") is not None:
            events.append(AutomatedAuditEvent(
                action="recommendation_ready", reason="Action recommended.",
                action_code=result.action_code,
            ))
        if state.get("draft"):
            events.append(AutomatedAuditEvent(
                action="draft_ready", reason="Draft prepared for review."
            ))
        if result and result.status in (CaseStatus.NEEDS_INFORMATION, CaseStatus.ESCALATE):
            events.append(AutomatedAuditEvent(
                action="automated_hold", reason="Case requires human attention.",
                new_status=result.status,
            ))
        events.append(AutomatedAuditEvent(
            action="processing_completed", reason="Automated processing reached review."
        ))
    if not next_steps and result and result.status is CaseStatus.SUPPRESSED:
        events.extend([
            AutomatedAuditEvent(
                action="automated_suppression", reason="No reply required.",
                new_status=CaseStatus.SUPPRESSED,
            ),
            AutomatedAuditEvent(
                action="processing_completed", reason="Automated processing ended."
            ),
        ])
    return events


def _events(
    next_steps: list[str], state: dict[str, Any], before: dict[str, Any], fields: dict[str, Any],
) -> list[AutomatedAuditEvent]:
    """Only durable graph milestones become audit events; never include email or draft text."""
    events = _outcome_events(next_steps, state)
    if "sops" in state and ("review" in next_steps or not next_steps):
        result = state["sops"]
        events.append(AutomatedAuditEvent(
            action="retrieval_completed", reason="References retrieved.",
            retrieval_status=result.status, duration_ms=state.get("retrieval_duration_ms"),
            sop_matches=[{
                "doc_id": hit.sop_id, "version": hit.version, "section": hit.section,
                "score": hit.score,
            } for hit in result.hits],
            policy_matches=[{"doc_id": ref.doc_id, "score": ref.score} for ref in result.policies],
            historical_matches=[
                {"doc_id": ref.doc_id, "score": ref.score} for ref in result.history
            ],
        ))
    if "analyze" in next_steps:
        events.append(AutomatedAuditEvent(action="extraction_ready", reason="Email extracted."))
    if "retrieve" in next_steps:
        events.append(AutomatedAuditEvent(
            action="classification_ready", reason="Email classified.",
            category=fields.get("category"),
        ))
    if "status" in fields and before.get("status") != fields["status"]:
        events.append(AutomatedAuditEvent(
            action="status_changed", reason="Case status changed automatically.",
            previous_status=before.get("status"), new_status=fields["status"],
        ))
    if "assigned_to" in fields and before.get("assigned_to") != fields["assigned_to"]:
        events.append(AutomatedAuditEvent(
            action="assignment_changed", reason="Case assignment changed automatically.",
            assigned_to=fields["assigned_to"],
        ))
    return events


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

    def write(self, case_id: str, fields: dict[str, Any]) -> None:
        """Write, trying again if the failure is temporary."""
        for attempt in range(1, TRIES + 1):
            try:
                self.documents.write(case_id, fields)
                break
            except Exception as error:
                if attempt == TRIES or not is_temporary(error):
                    raise
                time.sleep(attempt)
        self.case = {**(self.case or {}), **fields}

    def write_audited(
        self, case_id: str, fields: dict[str, Any], events: list[AutomatedAuditEvent],
        *, bump_version: bool = False, marker: str | None = None,
    ) -> None:
        """Save state and history together; a replayed checkpoint is a no-op."""
        for attempt in range(1, TRIES + 1):
            current = self.load(case_id)
            if current is None:
                raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
            if marker and current.get("audit_marker") == marker:
                return
            try:
                saved = self.documents.record_audit(
                    case_id, current["version"], fields, events,
                    bump_version=bump_version, marker=marker,
                )
                if saved:
                    self.case = {
                        **current, **fields, "version": current["version"] + int(bump_version),
                        **({"audit_marker": marker} if marker else {}),
                    }
                    return
                self.case = self.documents.get(case_id)
                if marker and self.case and self.case.get("audit_marker") == marker:
                    return
                raise AppError(ErrorCode.BUSY, "Case changed while processing.", 409, True)
            except Exception as error:
                if attempt == TRIES or not is_temporary(error):
                    raise
                self.case = self.documents.get(case_id)
                time.sleep(attempt)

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
            if "review" in next_steps and state.get("escalated"):
                self.write(case_id, fields)  # the human handover already has its own history
            else:
                self.write_audited(
                    case_id, fields, _events(next_steps, state, self.load(case_id) or {}, fields),
                    marker=f"checkpoint:{checkpoint['id']}",
                )

        elif not next_steps and result and result.status is CaseStatus.SUPPRESSED:
            # Finished with nothing to answer, so there is nothing to continue.
            done = {"checkpoint": None, "locked_until": None}
            fields = {**record.fields(state), **done}
            self.write_audited(
                case_id, fields, _events(next_steps, state, self.load(case_id) or {}, fields),
                marker=f"checkpoint:{checkpoint['id']}",
            )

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
