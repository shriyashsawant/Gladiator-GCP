from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.errors.domain import not_built
from app.modules.cases.schemas import Case, HistoryEvent
from app.modules.cases.views import CaseDetail

router = APIRouter(prefix="/api/cases", tags=["cases"])


@router.get("", response_model=list[Case])
def list_cases(user: User = Depends(require(Role.AGENT, Role.OFFICER))) -> list[Case]:
    raise not_built("EDM-03")


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> CaseDetail:
    raise not_built("EDM-03")


@router.get("/{case_id}/history", response_model=list[HistoryEvent])
def case_history(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> list[HistoryEvent]:
    raise not_built("EDM-14")
