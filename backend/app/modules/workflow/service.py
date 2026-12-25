from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.core.identity import User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.schemas import CaseStatus, Review
from app.modules.cases.service import require_owner
from app.modules.cases.store import Busy
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import CaseCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph

Graph = CompiledStateGraph[Any, Any, Any, Any]


# Longer than Cloud Run's request timeout (set to 120s), so a run cannot outlive its lock.
LOCK_SECONDS = 300
DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)


def _open(case_id: str) -> tuple[CaseCheckpoint, Graph, RunnableConfig, dict[str, Any]]:
    saver = get_checkpointer()
    case = saver.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return saver, build_graph(saver), {"configurable": {"thread_id": case_id}}, case


def _lock(saver: CaseCheckpoint, case_id: str) -> dict[str, Any]:
    """Lock the case in Firestore and return it. The caller must release it."""
    try:
        case = saver.claim(case_id, LOCK_SECONDS)
    except Busy:
        message = "This case is already being processed."
        raise AppError(ErrorCode.BUSY, message, 409, True) from None
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return case


def process(case_id: str, user: User) -> Recommendation:
    """Run the graph up to the human review, continuing from the checkpoint if a run failed."""
    saver = get_checkpointer()
    # A second click or a second instance cannot pay Gemini twice.
    case = _lock(saver, case_id)
    try:
        require_owner(case, user)
        graph = build_graph(saver)
        thread: RunnableConfig = {"configurable": {"thread_id": case_id}}
        unfinished = graph.get_state(thread).next
        # Never run a finished case again: it would pay Gemini twice and could undo a decision.
        if "review" in unfinished:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
        if not unfinished and case["status"] != CaseStatus.RECEIVED:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
        start = None if unfinished else {"case_id": case_id}
        state = graph.invoke(start, thread, durability="sync")
        result: Recommendation = state["recommendation"]
        return result
    finally:
        saver.release(case_id)


def decide(case_id: str, review: Review, actor: User) -> None:
    """Resume the paused graph with a person's decision. Check the person's rights first.

    No lock: save_decision is a transaction that refuses an old version.
    """
    _, graph, thread, case = _open(case_id)
    if case["status"] in DECIDED or graph.get_state(thread).next != ("review",):
        message = "This case is not waiting for review."
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)
    decision = {"review": review.model_dump(), "actor": actor.model_dump(mode="json")}
    graph.invoke(Command(resume=decision), thread, durability="sync")


def forget(case_id: str, added: str | None = None) -> None:
    """Call after a file is added: the next run reads everything again."""
    saver = get_checkpointer()
    case = _lock(saver, case_id)  # never reset a case while a run is writing to it
    try:
        if case["status"] in DECIDED:
            raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)
        status = CaseStatus.RECEIVED.value
        reset: dict[str, Any] = {"checkpoint": None, "status": status, "locked_until": None}
        if added:  # saved with the reset, under the same lock
            reset["files"] = list(dict.fromkeys([*case.get("files", []), added]))
            if added.endswith(files.IMAGES):
                reset["image_refs"] = [*case.get("image_refs", []), added]
        saver.write(case_id, {**reset, "version": case["version"] + 1})
    finally:
        saver.release(case_id)
