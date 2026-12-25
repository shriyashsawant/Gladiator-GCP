"""Case routes for listing, history, restore and attachments."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response

from app.core.identity import Role, User, require
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases import files
from app.modules.cases.schemas import Case, CaseStatus, HistoryEvent, Restore
from app.modules.cases.store import get_store
from app.modules.cases.views import CaseDetail

router = APIRouter(prefix="/api/cases", tags=["cases"])


def _case(case_id: str, user: User) -> dict[str, Any]:
    """Load a case and enforce officer assignment."""
    data = get_store().get(case_id)
    if data is None:
        raise AppError(ErrorCode.NOT_FOUND, "Case not found.", 404)
    if user.role is Role.OFFICER and data.get("assigned_to") != user.user_id:
        raise AppError(ErrorCode.FORBIDDEN, "Not assigned to you.", 403)
    return data


@router.get("", response_model=list[Case])
def list_cases(
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> list[Case]:
    raise not_built("EDM-03")


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: str,
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> CaseDetail:
    raise not_built("EDM-03")


@router.get("/{case_id}/history", response_model=list[HistoryEvent])
def case_history(
    case_id: str,
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> list[HistoryEvent]:
    _case(case_id, user)
    return [
        HistoryEvent.model_validate(event)
        for event in get_store().history(case_id)
    ]


@router.post("/{case_id}/restore", response_model=Case)
def restore_case(
    case_id: str,
    restore: Restore,
    user: User = Depends(require(Role.AGENT)),
) -> Case:
    """Restore a suppressed case and record the action."""
    case = _case(case_id, user)
    if case["status"] != CaseStatus.SUPPRESSED:
        raise AppError(ErrorCode.INVALID_INPUT, "Not suppressed.", 400)

    event = {
        "actor_id": user.user_id,
        "actor_role": user.role.value,
        "action": "restore",
        "reason": restore.reason,
        "at": datetime.now(UTC).isoformat(),
    }
    updates = {
        "status": CaseStatus.RECEIVED.value,
        "version": case["version"] + 1,
        "checkpoint": None,
    }
    get_store().commit_decision(case_id, case["version"], updates, event)
    return Case.model_validate(get_store().get(case_id))


@router.get("/{case_id}/files/{name}")
def download_file(
    case_id: str,
    name: str,
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> Response:
    _case(case_id, user)
    data = files.read(case_id, name)
    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
    }
    return Response(data, media_type=files.content_type(name), headers=headers)