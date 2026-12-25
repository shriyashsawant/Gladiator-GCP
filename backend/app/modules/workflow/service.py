from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus, Review
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import LatestCheckpoint, get_checkpointer
from app.modules.workflow.graph import build_graph

Graph = CompiledStateGraph[Any, Any, Any, Any]


def _open(case_id: str) -> tuple[LatestCheckpoint, Graph, RunnableConfig]:
    saver = get_checkpointer()
    return saver, build_graph(saver), {"configurable": {"thread_id": case_id}}


def process(case_id: str) -> Recommendation:
    """Run the graph up to the human review, continuing from the checkpoint if a run failed."""
    saver, graph, thread = _open(case_id)
    unfinished = graph.get_state(thread).next
    # Never run a finished case again: it would pay Gemini twice and could undo a decision.
    if "review" in unfinished:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is waiting for review.", 409)
    if not unfinished and cases.current_status(case_id) is not CaseStatus.RECEIVED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
    state = graph.invoke(None if unfinished else {"case_id": case_id}, thread, durability="sync")
    if "__interrupt__" not in state:
        saver.delete_thread(case_id)
    result: Recommendation = state["recommendation"]
    return result


def decide(case_id: str, review: Review, actor: str) -> None:
    """Resume the paused graph with a person's decision. Check the person's rights first."""
    saver, graph, thread = _open(case_id)
    if graph.get_state(thread).next != ("review",):
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, "This case is not waiting for review.", 409)
    decision = {"review": review.model_dump(), "actor": actor}
    graph.invoke(Command(resume=decision), thread, durability="sync")
    saver.delete_thread(case_id)


def forget(case_id: str) -> None:
    """Call after a file is added, so the next run reads everything again."""
    get_checkpointer().delete_thread(case_id)
