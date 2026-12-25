from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from app.errors.temporary import is_temporary
from app.modules.cases.schemas import CaseStatus
from app.modules.triage.schemas import Category, Priority
from app.modules.workflow import nodes
from app.modules.workflow.state import CaseState


def after_extract(state: CaseState) -> str:
    return "hold" if state["extraction"].needs_human else "analyze"


def after_analyze(state: CaseState) -> str:
    found = state["analysis"]
    noise = found.category is Category.NON_ACTIONABLE
    sure = not found.uncertain and found.priority is not Priority.HIGH  # a risk is never dropped
    return "suppress" if noise and sure else "retrieve"


def after_recommend(state: CaseState) -> str:
    result = state["recommendation"]
    ready = result.status is CaseStatus.READY_FOR_REVIEW and result.action_code
    disputed = state["analysis"].category is Category.DISPUTE
    unseen_images = disputed and bool(state["extraction"].image_refs)
    return "draft" if ready and not unseen_images else "review"


# Three tries in all, waiting about 1s and then 2s.
RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=is_temporary)
RETRIED = ("analyze", "draft", "review")


def after_review(state: CaseState) -> str:
    # An escalated case waits again, for the officer.
    return "review" if state.get("escalated") else END


def build_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(CaseState)
    steps = ("extract", "analyze", "retrieve", "recommend", "draft", "hold", "suppress", "review")
    for name in steps:
        retry = RETRY if name in RETRIED else None
        graph.add_node(name, getattr(nodes, name), retry_policy=retry)
    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", after_extract, ["analyze", "hold"])
    graph.add_conditional_edges("analyze", after_analyze, ["retrieve", "suppress"])
    graph.add_edge("retrieve", "recommend")
    graph.add_conditional_edges("recommend", after_recommend, ["draft", "review"])
    graph.add_edge("draft", "review")
    graph.add_edge("hold", "review")
    graph.add_edge("suppress", END)
    graph.add_conditional_edges("review", after_review, ["review", END])
    return graph.compile(checkpointer=checkpointer)
