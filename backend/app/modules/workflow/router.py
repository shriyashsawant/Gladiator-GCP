"""Addresses to process a case and to review it."""

from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.modules.cases import service as cases
from app.modules.cases.schemas import Review
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.workflow import service

router = APIRouter(prefix="/api/cases", tags=["workflow"])


@router.post("/{case_id}/process", response_model=Recommendation)
def process_case(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Recommendation:
    return service.process(case_id, user)


@router.post("/{case_id}/reviews", response_model=CaseDetail)
def review_case(
    case_id: str, review: Review, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> CaseDetail:
    service.decide(case_id, review, user)
    # Not open_case: an officer who sends a case back may no longer open it.
    return CaseDetail.model_validate(cases.find(case_id))
