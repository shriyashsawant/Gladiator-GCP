"""One small function for each step of the graph."""

from datetime import datetime
from time import perf_counter

from langgraph.types import interrupt

from app.core.identity import User
from app.errors.domain import ReviewRequired
from app.modules.cases import review as reviews
from app.modules.cases.schemas import CaseStatus, Decision, Review
from app.modules.decisions import service as decisions
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service as drafts
from app.modules.extraction import service as extraction
from app.modules.retrieval import service as retrieval
from app.modules.triage import service as triage
from app.modules.workflow.state import CaseState


def extract(state: CaseState) -> CaseState:
    return {"extraction": extraction.extract(state["case_id"])}


def analyze(state: CaseState) -> CaseState:
    received = state.get("received_at")
    received_at = datetime.fromisoformat(received) if received else None
    try:
        return {"analysis": triage.analyze(state["extraction"], received_at=received_at)}
    except ReviewRequired:
        reason = "The AI safety checks could not verify this case. Review the original evidence."
        held = state["extraction"].model_copy(update={"needs_human": True, "reason": reason})
        return {"extraction": held}


def retrieve(state: CaseState) -> CaseState:
    started = perf_counter()
    try:
        result = retrieval.search(state["analysis"])
    except Exception as error:
        raise RetrievalFailed(round((perf_counter() - started) * 1000)) from error
    return {"sops": result, "retrieval_duration_ms": round((perf_counter() - started) * 1000)}


class RetrievalFailed(Exception):
    def __init__(self, duration_ms: int) -> None:
        super().__init__("Retrieval failed.")
        self.duration_ms = duration_ms


def recommend(state: CaseState) -> CaseState:
    return {"recommendation": decisions.recommend(state["analysis"], state["sops"])}


def draft(state: CaseState) -> CaseState:
    text = "\n".join(element.text for element in state["extraction"].elements)
    reply = drafts.write_draft(state["recommendation"], state["analysis"], state["case_id"], text)
    return {"draft": reply}


def _stop(status: CaseStatus, reason: str) -> CaseState:
    result = Recommendation(status=status, action_code=None, reason=reason, source_ids=[])
    return {"recommendation": result}


def hold(state: CaseState) -> CaseState:
    reason = state["extraction"].reason or "A person must read the source."
    return _stop(CaseStatus.NEEDS_INFORMATION, reason)


def suppress(state: CaseState) -> CaseState:
    return _stop(CaseStatus.SUPPRESSED, "Nothing to answer.")


def review(state: CaseState) -> CaseState:
    """Pauses here until a person decides, then records the decision."""
    decision = interrupt({"case_id": state["case_id"]})
    reviews.save_decision(
        state["case_id"],
        Review.model_validate(decision["review"]),
        User.model_validate(decision["actor"]),
        state["recommendation"],
        state.get("draft"),
    )
    chosen = Decision(decision["review"]["decision"])
    if chosen not in reviews.HANDOVER:
        return {"escalated": False}
    holder, status = reviews.HANDOVER[chosen]
    held = state["recommendation"].model_copy(update={"status": status})
    return {"escalated": True, "holder": holder or "agent", "recommendation": held}
