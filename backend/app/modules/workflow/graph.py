"""The order of the steps, as a LangGraph graph."""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from app.errors.temporary import is_temporary
from app.modules.cases.schemas import CaseStatus
from app.modules.triage.schemas import MIN_CONFIDENCE, Analysis, Category, Priority
from app.modules.workflow import nodes
from app.modules.workflow.state import CaseState

# ---- Routing: which step comes next ----


def after_extract(state: CaseState) -> str:
    return "hold" if state["extraction"].needs_human else "analyze"


def _flagged(found: Analysis) -> bool:
    """Did the analysis find something a person should look at?"""
    flags = (found.instructs_the_ai, found.evidence_disagrees, found.serious_risk)
    return any(flags) or bool(found.missing_facts)


def after_analyze(state: CaseState) -> str:
    if "analysis" not in state:
        return "hold"
    found = state["analysis"]
    noise = found.category is Category.NON_ACTIONABLE
    # A risk, or doubt, is never dropped.
    confident = not found.uncertain and found.confidence >= MIN_CONFIDENCE
    sure = confident and found.priority is not Priority.HIGH
    keep = state.get("restored") or _flagged(found)
    return "suppress" if noise and sure and not keep else "retrieve"


def after_recommend(state: CaseState) -> str:
    result = state["recommendation"]
    ready = (
        result.status is CaseStatus.READY_FOR_REVIEW
        and result.action_code is not None
        and result.reply_allowed
    )
    analysis = state["analysis"]
    # Check again here so a risky case cannot reach drafting if recommendation rules change.
    unsure = analysis.uncertain or analysis.confidence < MIN_CONFIDENCE
    risky = unsure or analysis.priority is Priority.HIGH or _flagged(analysis)
    disputed = analysis.category is Category.DISPUTE
    unseen_images = disputed and bool(state["extraction"].image_refs)
    return "draft" if ready and not unseen_images and not risky else "review"


def after_review(state: CaseState) -> str:
    # A case passed to the other person waits again.
    return "review" if state.get("escalated") else END


# ---- The graph ----

# Three tries in all, waiting about 1s and then 2s.
RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=is_temporary)


def build_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(CaseState)

    # The steps. Those that call Gemini or save a decision are retried.
    graph.add_node("extract", nodes.extract)
    graph.add_node("analyze", nodes.analyze, retry_policy=RETRY)
    graph.add_node("retrieve", nodes.retrieve)
    graph.add_node("recommend", nodes.recommend)
    graph.add_node("draft", nodes.draft, retry_policy=RETRY)
    graph.add_node("hold", nodes.hold)
    graph.add_node("suppress", nodes.suppress)
    graph.add_node("review", nodes.review, retry_policy=RETRY)

    # The order. The list after a routing function is where it may go.
    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", after_extract, ["analyze", "hold"])
    graph.add_conditional_edges("analyze", after_analyze, ["retrieve", "suppress", "hold"])
    graph.add_edge("retrieve", "recommend")
    graph.add_conditional_edges("recommend", after_recommend, ["draft", "review"])
    graph.add_edge("draft", "review")
    graph.add_edge("hold", "review")
    graph.add_edge("suppress", END)
    graph.add_conditional_edges("review", after_review, ["review", END])

    return graph.compile(checkpointer=checkpointer)
