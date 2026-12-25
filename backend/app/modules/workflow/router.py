from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow.graph import build_graph

router = APIRouter(prefix="/api/cases", tags=["workflow"])


@router.post("/{case_id}/process", response_model=Recommendation)
def process_case(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Recommendation:
    result: Recommendation = build_graph().invoke({"case_id": case_id})["recommendation"]
    return result
