from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow import service

router = APIRouter(prefix="/api/cases", tags=["workflow"])


@router.post("/{case_id}/process", response_model=Recommendation)
def process_case(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Recommendation:
    return service.process(case_id)
