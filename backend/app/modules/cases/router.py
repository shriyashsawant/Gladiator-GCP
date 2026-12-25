from fastapi import APIRouter, Depends, Response

from app.core.identity import Role, User, require
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases import files
from app.modules.cases.schemas import Case, HistoryEvent, Restore
from app.modules.cases.store import get_store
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


@router.post("/{case_id}/restore", response_model=Case)
def restore_case(
    case_id: str, restore: Restore, user: User = Depends(require(Role.AGENT))
) -> Case:
    """Bring back an email wrongly marked as needing no reply."""
    raise not_built("EDM-14")


@router.get("/{case_id}/files/{name}")
def download_file(
    case_id: str, name: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Response:
    case = get_store().get(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    theirs = case.get("assigned_to") == user.user_id
    if user.role is Role.OFFICER and case.get("category") == "DISPUTE" and not theirs:
        raise AppError(ErrorCode.FORBIDDEN, "This dispute is not assigned to you.", 403)
    data = files.read(case_id, name)
    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
    }
    return Response(data, media_type=files.content_type(name), headers=headers)
