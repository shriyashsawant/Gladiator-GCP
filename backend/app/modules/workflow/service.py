"""Starts, resumes and resets the graph for one case."""

from typing import Any
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from app.core.identity import User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.review import check_review
from app.modules.cases.schemas import DECIDED, AutomatedAuditEvent, CaseStatus, Review
from app.modules.cases.service import require_viewer
from app.modules.cases.store import Busy
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import CaseCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph
from app.modules.workflow.nodes import RetrievalFailed

# Longer than Cloud Run's request timeout (set to 120s), so a run cannot outlive its lock.
LOCK_SECONDS = 300


def _thread(case_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": case_id}}


def _lock(saver: CaseCheckpoint, case_id: str) -> dict[str, Any]:
    """Lock the case and return it. The caller must release it."""
    try:
        case = saver.claim(case_id, LOCK_SECONDS)
    except Busy:
        message = "This case is already being processed."
        raise AppError(ErrorCode.BUSY, message, 409, True) from None
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return case


# ---- Run a case, or continue a failed run ----


def process(case_id: str, user: User) -> Recommendation:
    """Run the graph up to the human review."""
    saver = get_checkpointer()
    case = _lock(saver, case_id)  # a second click cannot pay Gemini twice
    try:
        require_viewer(case, user)
        graph = build_graph(saver)
        unfinished = graph.get_state(_thread(case_id)).next  # steps still to run

        # Never run a finished case again: it would pay Gemini twice and could undo a decision.
        if "review" in unfinished:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
        if not unfinished and case["status"] != CaseStatus.RECEIVED:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)

        retrying = bool(unfinished or case.get("processing_failed"))
        started = AutomatedAuditEvent(
            action="processing_retried" if retrying else "processing_started",
            reason="Automated processing requested.", initiated_by=user.user_id,
        )
        if not saver.documents.append_audit(case_id, started):
            raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
        attempt_id = uuid4().hex

        # No input means "continue from the checkpoint".
        new_run = {"case_id": case_id, "restored": bool(case.get("restored"))}
        if case.get("created_at"):
            new_run["received_at"] = str(case["created_at"])
        start = None if unfinished else new_run
        try:
            state = graph.invoke(start, _thread(case_id), durability="sync")
        except Exception as error:
            original = error.__cause__ if isinstance(error, RetrievalFailed) else error
            # Rejected requests and unfinished stories are not failed processing runs.
            failed = not isinstance(original, AppError) or (
                original.http_status >= 500 and original.http_status != 501
            )
            if failed:
                audit = [AutomatedAuditEvent(
                    action="retrieval_failed", reason="Retrieval stopped.",
                    duration_ms=error.duration_ms, failure="retrieval_failed",
                )] if isinstance(error, RetrievalFailed) else []
                saver.write_audited(
                    case_id, {"processing_failed": True},
                    [*audit, AutomatedAuditEvent(
                        action="processing_failed", reason="Automated processing stopped.",
                    )], marker=f"failure:{attempt_id}",
                )
            else:
                saver.write(case_id, {"processing_failed": False})
            if isinstance(error, RetrievalFailed) and original is not None:
                raise original from None
            raise
        result: Recommendation = state["recommendation"]
        return result
    finally:
        saver.release(case_id)


# ---- A person decides ----


def decide(case_id: str, review: Review, actor: User) -> None:
    """Check the person's rights, then resume the paused graph with the decision.

    No lock: save_decision is a transaction that refuses an old version.
    """
    saver = get_checkpointer()
    case = saver.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    check_review(case, review, actor)

    graph = build_graph(saver)
    if case["status"] in DECIDED or graph.get_state(_thread(case_id)).next != ("review",):
        message = "This case is not waiting for review."
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)

    decision = {"review": review.model_dump(), "actor": actor.model_dump(mode="json")}
    graph.invoke(Command(resume=decision), _thread(case_id), durability="sync")


# ---- A new file arrived ----


def forget(
    case_id: str, added: str | None = None, label: str | None = None,
    *, user: User | None = None,
) -> None:
    """Reset the case so the next run reads everything again."""
    saver = get_checkpointer()
    case = _lock(saver, case_id)  # never reset a case while a run is writing to it
    try:
        if case["status"] in DECIDED:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)
        status = CaseStatus.RECEIVED.value
        reset: dict[str, Any] = {
            "checkpoint": None, "status": status, "locked_until": None,
            "processing_failed": False,
        }
        if added:  # saved with the reset, under the same lock
            reset["files"] = list(dict.fromkeys([*case.get("files", []), added]))
            if label:
                stored = added.rsplit("/", 1)[-1]
                reset["file_names"] = {**case.get("file_names", {}), stored: label}
            if added.endswith(files.IMAGES):
                reset["image_refs"] = [*case.get("image_refs", []), added]
        events = [AutomatedAuditEvent(
            action="file_uploaded" if added else "case_reset",
            reason="New evidence received." if added else "Case queued for reprocessing.",
            initiated_by=user.user_id if user else None,
        )]
        if case["status"] != status:
            events.append(AutomatedAuditEvent(
                action="status_changed", reason="Case reset for reprocessing.",
                previous_status=case["status"], new_status=CaseStatus.RECEIVED,
            ))
        saver.write_audited(case_id, reset, events, bump_version=True)
    finally:
        saver.release(case_id)
