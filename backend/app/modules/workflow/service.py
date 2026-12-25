from langchain_core.runnables import RunnableConfig

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import get_checkpointer
from app.modules.workflow.graph import build_graph


def process(case_id: str) -> Recommendation:
    """Run the graph for a case, continuing from the checkpoint if an earlier run failed."""
    saver = get_checkpointer()
    graph = build_graph(saver)
    thread: RunnableConfig = {"configurable": {"thread_id": case_id}}
    unfinished = graph.get_state(thread).next
    # Never run a finished case again: it would pay Gemini twice and could undo a decision.
    if not unfinished and cases.current_status(case_id) is not CaseStatus.RECEIVED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "This case is already processed.", 409)
    state = graph.invoke(None if unfinished else {"case_id": case_id}, thread, durability="sync")
    saver.delete_thread(case_id)
    result: Recommendation = state["recommendation"]
    return result


def forget(case_id: str) -> None:
    """Call after a file is added, so the next run reads everything again."""
    get_checkpointer().delete_thread(case_id)
