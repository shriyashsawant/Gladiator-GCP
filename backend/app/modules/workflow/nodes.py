from langgraph.types import interrupt

from app.core.identity import User
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus, Decision, Review
from app.modules.decisions import service as decisions
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service as drafts
from app.modules.extraction import service as extraction
from app.modules.retrieval import service as retrieval
from app.modules.triage import service as triage
from app.modules.workflow.state import CaseState


def extract(state: CaseState) -> CaseState:
    result = extraction.extract(state["case_id"])
    refs = [*state.get("uploaded_image_refs", []), *result.image_refs]
    return {"extraction": result.model_copy(update={"image_refs": list(dict.fromkeys(refs))})}


def analyze(state: CaseState) -> CaseState:
    return {"analysis": triage.analyze(state["extraction"])}


def retrieve(state: CaseState) -> CaseState:
    return {"sops": retrieval.search(state["analysis"])}


def recommend(state: CaseState) -> CaseState:
    return {"recommendation": decisions.recommend(state["analysis"], state["sops"])}


def draft(state: CaseState) -> CaseState:
    action = state["recommendation"].action_code
    assert action is not None
    return {"draft": drafts.write_draft(action, state["analysis"], state["sops"])}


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
    cases.save_decision(
        state["case_id"],
        Review.model_validate(decision["review"]),
        User.model_validate(decision["actor"]),
        state["recommendation"],
        state.get("draft"),
    )
    if decision["review"]["decision"] != Decision.ESCALATE:
        return {"escalated": False}
    held = state["recommendation"].model_copy(update={"status": CaseStatus.ESCALATE})
    return {"escalated": True, "recommendation": held}
