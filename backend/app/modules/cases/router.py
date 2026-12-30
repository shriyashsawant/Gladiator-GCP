"""Addresses to list, open, restore and download cases."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Response

from app.core.identity import Role, User, require
from app.modules.cases import audit, files, review, service
from app.modules.cases.schemas import Case, CasePage, HistoryEvent, Restore, Tab
from app.modules.cases.views import CaseDetail

router = APIRouter(prefix="/api/cases", tags=["cases"])
admin_router = APIRouter(prefix="/api/admin", tags=["cases"])


@admin_router.get("/audit-events")
def admin_audit_events(
    case_id: str | None = None,
    event_type: str | None = Query(default=None, pattern="^(human|automated)$"),
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=2048),
    user: User = Depends(require(Role.ADMIN)),
) -> dict[str, Any]:
    return audit.timeline(
        case_id=case_id, event_type=event_type, status=status,
        date_from=date_from, date_to=date_to, limit=limit, cursor=cursor,
    )


@admin_router.get("/cases/{case_id}/history", response_model=list[HistoryEvent])
def admin_history(case_id: str, user: User = Depends(require(Role.ADMIN))) -> list[HistoryEvent]:
    """Who did what and why, newest first. An admin does not read emails, so no reply text."""
    events = sorted(service.history(case_id, user), key=lambda event: event.at, reverse=True)
    return [HistoryEvent.model_validate(audit.safe_event(event.model_dump())) for event in events]


@router.get("", response_model=CasePage)
def list_cases(
    tab: Tab = Tab.ACT_NOW,
    page: int = Query(1, ge=1),
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> CasePage:
    return service.list_cases(user, tab, page)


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
