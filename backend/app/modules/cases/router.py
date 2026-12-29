"""Addresses to list, open, restore and download cases."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.identity import Role, User, require
from app.modules.cases import files, review, service
from app.modules.cases.schemas import Case, HistoryEvent, Restore
from app.modules.cases.store import get_store
from app.modules.cases.views import CaseDetail

router = APIRouter(prefix="/api/cases", tags=["cases"])
admin_router = APIRouter(prefix="/api/admin", tags=["cases"])


@admin_router.get("/cases")
def admin_case_ids(_: Annotated[User, Depends(require(Role.ADMIN))]) -> list[str]:
    """List case IDs for the admin history selector."""
    return sorted(case["case_id"] for case in get_store().cases(["case_id"], None))


@admin_router.get("/cases/{case_id}/history")
def admin_history(
    case_id: str, user: Annotated[User, Depends(require(Role.ADMIN))]
) -> list[HistoryEvent]:
    """Show the selected case's history newest first."""
    return sorted(service.history(case_id, user), key=lambda event: event.at, reverse=True)


@router.get("", response_model=list[Case])
def list_cases(user: User = Depends(require(Role.AGENT, Role.OFFICER))) -> list[Case]:
    return service.list_cases(user)


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> CaseDetail:
    return service.open_case(case_id, user)


@router.get("/{case_id}/history", response_model=list[HistoryEvent])
def case_history(
    case_id: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> list[HistoryEvent]:
    return service.history(case_id, user)


@router.post("/{case_id}/restore", response_model=Case)
def restore_case(
    case_id: str, restore: Restore, user: User = Depends(require(Role.AGENT))
) -> Case:
    """Bring back an email wrongly marked as needing no reply."""
    return review.restore(case_id, restore, user)


@router.get("/{case_id}/files/{name}")
def download_file(
    case_id: str, name: str, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Response:
    service.require_viewer(service.find(case_id), user)
    data = files.read(case_id, name)
    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
    }
    return Response(data, media_type=files.content_type(name), headers=headers)
