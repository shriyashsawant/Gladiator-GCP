from langchain_core.runnables import RunnableConfig

from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.checkpoint import get_checkpointer
from app.modules.workflow.graph import build_graph


def process(case_id: str) -> Recommendation:
    """Run the graph for a case, continuing from the checkpoint if an earlier run failed."""
    saver = get_checkpointer()
    graph = build_graph(saver)
    thread: RunnableConfig = {"configurable": {"thread_id": case_id}}
    unfinished = graph.get_state(thread).next
    state = graph.invoke(None if unfinished else {"case_id": case_id}, thread, durability="sync")
    saver.delete_thread(case_id)
    result: Recommendation = state["recommendation"]
    return result
