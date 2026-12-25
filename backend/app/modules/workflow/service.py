from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.core.identity import User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import CaseStatus, Review
from app.modules.cases.service import require_case_access
from app.modules.cases.store import Busy
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import CaseCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph

Graph = CompiledStateGraph[Any, Any, Any, Any]


LOCK_SECONDS = 300  # Cloud Run's default request timeout
DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)


def _open(
    case_id: str,
) -> tuple[CaseCheckpoint, Graph, RunnableConfig, dict[str, Any]]:
    saver = get_checkpointer()
    case = saver.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No accessible case.", 404)
    return saver, build_graph(saver), {"configurable": {"thread_id": case_id}}, case


def _lock(saver: CaseCheckpoint, case_id: str) -> dict[str, Any]:
    """Lock the case in Firestore and return it. The caller must release it."""
    try:
        case = saver.claim(case_id, LOCK_SECONDS)
    except Busy:
        message = "This case is already being processed."
        raise AppError(ErrorCode.BUSY, message, 409, True) from None
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No accessible case.", 404)
    return case


@contextmanager
def locked_case(case_id: str) -> Iterator[tuple[CaseCheckpoint, dict[str, Any]]]:
    """Serialize graph runs and file updates across API instances."""
    saver = get_checkpointer()
    case = _lock(saver, case_id)
    try:
        yield saver, case
    finally:
        saver.release(case_id)


def process(case_id: str, user: User | None = None) -> Recommendation:
    result, _ = process_locked(case_id, user)
    return result


def process_locked(case_id: str, user: User | None) -> tuple[Recommendation, dict[str, Any]]:
    """Claim the case once and return the saved snapshot alongside the recommendation."""
    with locked_case(case_id) as (saver, case):
        if user is not None:
            require_case_access(case, user)
        graph = build_graph(saver)
        thread: RunnableConfig = {"configurable": {"thread_id": case_id}}
        unfinished = graph.get_state(thread).next
        if "review" in unfinished:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
        if not unfinished and case["status"] != CaseStatus.RECEIVED:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
        start = None if unfinished else {
            "case_id": case_id, "uploaded_image_refs": case.get("uploaded_image_refs", []),
        }
        state = graph.invoke(start, thread, durability="sync")
        return state["recommendation"], saver.load(case_id) or case


def decide(case_id: str, review: Review, actor: User) -> None:
    """Resume the paused graph with a person's decision. Check the person's rights first.

    No lock: save_decision is a transaction that refuses an old version.
    """
    _, graph, thread, case = _open(case_id)
    if case["status"] in DECIDED or graph.get_state(thread).next != ("review",):
        message = "This case is not waiting for review."
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)
    if review.expected_version != case["version"]:
        raise AppError(ErrorCode.STALE_REVIEW, "Reload the case before reviewing.", 409)
    decision = {"review": review.model_dump(), "actor": actor.model_dump(mode="json")}
    graph.invoke(Command(resume=decision), thread, durability="sync")


def forget(
    case_id: str, *, file_refs: dict[str, list[str]] | None = None,
    claimed: CaseCheckpoint | None = None,
) -> None:
    """Reset the case with the same lock and snapshot used to authorize the upload."""
    if claimed is None:
        with locked_case(case_id) as (saver, _):
            forget(case_id, file_refs=file_refs, claimed=saver)
        return
    case = claimed.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No accessible case.", 404)
    if case["status"] in DECIDED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)
    reset = {
        **(file_refs or {}), "checkpoint": None, "status": CaseStatus.RECEIVED.value,
        "version": case["version"] + 1, "draft": None, "recommendation": None,
        "analysis": None, "category": None, "priority": None, "reasons": [],
        "sops": None, "act_by": None, "locked_until": None,
    }
    claimed.write(case_id, reset, expected=case)
