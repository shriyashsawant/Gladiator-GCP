from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import CaseStatus, Review
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import CaseCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph

Graph = CompiledStateGraph[Any, Any, Any, Any]


DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)


def _open(case_id: str) -> tuple[CaseCheckpoint, Graph, RunnableConfig, dict[str, Any]]:
    saver = get_checkpointer()
    case = saver.load(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return saver, build_graph(saver), {"configurable": {"thread_id": case_id}}, case


def process(case_id: str) -> Recommendation:
    """Run the graph up to the human review, continuing from the checkpoint if a run failed."""
    _, graph, thread, case = _open(case_id)
    unfinished = graph.get_state(thread).next
    # Never run a finished case again: it would pay Gemini twice and could undo a decision.
    if "review" in unfinished:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
    if not unfinished and case["status"] != CaseStatus.RECEIVED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
    state = graph.invoke(None if unfinished else {"case_id": case_id}, thread, durability="sync")
    result: Recommendation = state["recommendation"]
    return result


def decide(case_id: str, review: Review, actor: str) -> None:
    """Resume the paused graph with a person's decision. Check the person's rights first."""
    _, graph, thread, case = _open(case_id)
    if case["status"] in DECIDED or graph.get_state(thread).next != ("review",):
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, "This case is not waiting for review.", 409)
    decision = {"review": review.model_dump(), "actor": actor}
    graph.invoke(Command(resume=decision), thread, durability="sync")


def forget(case_id: str) -> None:
    """Call after a file is added: the next run reads everything again."""
    saver, _, _, case = _open(case_id)
    if case["status"] in DECIDED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)
    reset = {"checkpoint": None, "status": CaseStatus.RECEIVED.value}
    saver.write(case_id, {**reset, "version": case["version"] + 1})
