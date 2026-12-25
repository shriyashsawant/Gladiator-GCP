from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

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


def build_graph() -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(CaseState)
    steps = ("extract", "save", "analyze", "retrieve", "recommend", "draft", "hold", "suppress")
    for name in (*steps, "finish"):
        graph.add_node(name, getattr(nodes, name))
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "save")
    graph.add_conditional_edges("save", after_save, ["analyze", "hold"])
    graph.add_conditional_edges("analyze", after_analyze, ["retrieve", "suppress"])
    graph.add_edge("retrieve", "recommend")
    graph.add_conditional_edges("recommend", after_recommend, ["draft", "finish"])
    for name in ("draft", "hold", "suppress"):
        graph.add_edge(name, "finish")
    graph.add_edge("finish", END)
    return graph.compile()
