from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from app.errors.domain import AppError
from app.modules.cases.schemas import CaseStatus
from app.modules.triage.schemas import Category
from app.modules.workflow import nodes
from app.modules.workflow.state import CaseState


def after_save(state: CaseState) -> str:
    return "hold" if state["extraction"].needs_human else "analyze"


def after_analyze(state: CaseState) -> str:
    noise = state["analysis"].category is Category.NON_ACTIONABLE
    return "suppress" if noise and not state["analysis"].uncertain else "retrieve"


def after_recommend(state: CaseState) -> str:
    result = state["recommendation"]
    ready = result.status is CaseStatus.READY_FOR_REVIEW and result.action_code
    disputed = state["analysis"].category is Category.DISPUTE
    unseen_images = disputed and bool(state["extraction"].image_refs)
    return "draft" if ready and not unseen_images else "finish"


def after_finish(state: CaseState) -> str:
    noise = state["recommendation"].status is CaseStatus.SUPPRESSED
    return END if noise else "review"


def is_temporary(error: Exception) -> bool:
    """Worth trying again: timeouts, dropped connections, server errors. Not our own errors."""
    if isinstance(error, TimeoutError):
        return True
    default = RetryPolicy().retry_on
    assert callable(default)
    return not isinstance(error, AppError) and bool(default(error))


# Three tries in all, waiting about 1s and then 2s.
RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=is_temporary)
RETRIED = ("save", "analyze", "record", "draft", "finish", "review")


def build_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(CaseState)
    steps = [
        "extract", "save", "analyze", "record", "retrieve",
        "recommend", "draft", "hold", "suppress",
    ]
    for name in (*steps, "finish", "review"):
        retry = RETRY if name in RETRIED else None
        graph.add_node(name, getattr(nodes, name), retry_policy=retry)
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "save")
    graph.add_conditional_edges("save", after_save, ["analyze", "hold"])
    graph.add_edge("analyze", "record")
    graph.add_conditional_edges("record", after_analyze, ["retrieve", "suppress"])
    graph.add_edge("retrieve", "recommend")
    graph.add_conditional_edges("recommend", after_recommend, ["draft", "finish"])
    for name in ("draft", "hold", "suppress"):
        graph.add_edge(name, "finish")
    graph.add_conditional_edges("finish", after_finish, ["review", END])
    graph.add_edge("review", END)
    return graph.compile(checkpointer=checkpointer)
