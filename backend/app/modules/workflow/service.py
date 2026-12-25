from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.core.identity import User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import CaseStatus, Review
from app.modules.cases.service import require_case_access
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import CaseCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph

Graph = CompiledStateGraph[Any, Any, Any, Any]


_running: set[str] = set()
_guard = Lock()


@contextmanager
def only_one(case_id: str) -> Iterator[None]:
    """One run per case at a time, so a double click cannot pay Gemini twice.

    The lock is in this process, so Cloud Run must be limited to one instance.
    """
    with _guard:
        if case_id in _running:
            raise AppError(ErrorCode.BUSY, "This case is already being processed.", 409, True)
        _running.add(case_id)
    try:
        yield
    finally:
        with _guard:
            _running.discard(case_id)


DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)


def _open(
    case_id: str, user: User | None = None,
) -> tuple[CaseCheckpoint, Graph, RunnableConfig, dict[str, Any]]:
    saver = get_checkpointer()
    case = saver.load(case_id)
    if user is not None:
        case = require_case_access(case, user)
    elif case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return saver, build_graph(saver), {"configurable": {"thread_id": case_id}}, case


def process(case_id: str, user: User | None = None) -> Recommendation:
    """Resume from the last checkpoint. HTTP callers must supply the authenticated user."""
    with only_one(case_id):
        result, _ = process_locked(case_id, user)
        return result


def process_locked(case_id: str, user: User | None) -> tuple[Recommendation, dict[str, Any]]:
    """Caller holds only_one across publication and execution. Return the last saved snapshot."""
    saver, graph, thread, case = _open(case_id, user)
    unfinished = graph.get_state(thread).next
    # Never run a finished case again: it would pay Gemini twice and could undo a decision.
    if "review" in unfinished:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
    if not unfinished and case["status"] != CaseStatus.RECEIVED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
    start = None if unfinished else {
        "case_id": case_id, "uploaded_image_refs": case.get("uploaded_image_refs", []),
    }
    state = graph.invoke(start, thread, durability="sync")
    return state["recommendation"], saver.load(case_id) or case


def decide(case_id: str, review: Review, actor: str) -> None:
    """Resume the paused graph with a person's decision. Check the person's rights first."""
    with only_one(case_id):
        _, graph, thread, case = _open(case_id)
        if case["status"] in DECIDED or graph.get_state(thread).next != ("review",):
            message = "This case is not waiting for review."
            raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)
        if review.expected_version != case["version"]:
            raise AppError(ErrorCode.STALE_REVIEW, "Reload the case before reviewing.", 409)
        decision = {"review": review.model_dump(), "actor": actor}
        graph.invoke(Command(resume=decision), thread, durability="sync")


def forget(
    case_id: str, *, file_refs: dict[str, list[str]] | None = None,
    expected: dict[str, Any] | None = None,
) -> None:
    """Call after a file is added: the next run reads everything again."""
    saver = get_checkpointer()
    case = expected if expected is not None else saver.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    if case["status"] in DECIDED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)
    reset = {
        **(file_refs or {}), "checkpoint": None, "status": CaseStatus.RECEIVED.value,
        "version": case["version"] + 1, "draft": None, "recommendation": None,
        "analysis": None, "category": None, "priority": None, "reasons": [],
    }
    saver.write(case_id, reset, expected=case)
