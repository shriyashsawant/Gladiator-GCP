from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases.schemas import Review
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft


def can_access(case: dict[str, Any], user: User) -> bool:
    """Allow assigned staff and agents handling the unassigned queue."""
    owner = case.get("assigned_to")
    return user.role in (Role.AGENT, Role.OFFICER) and (
        owner == user.user_id or (owner is None and user.role is Role.AGENT)
    )


def require_case_access(case: dict[str, Any] | None, user: User) -> dict[str, Any]:
    if user.role not in (Role.AGENT, Role.OFFICER):
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot do this.", 403)
    if case is not None and can_access(case, user):
        return case
    raise AppError(ErrorCode.NOT_FOUND, "No accessible case.", 404)


def check_review(case_id: str, review: Review, user: User) -> None:
    """Refuse the wrong role, an officer not assigned, or an old version of the case."""
    raise not_built("EDM-13")


def save_decision(
    case_id: str, review: Review, actor: User, recommended: Recommendation, draft: Draft | None
) -> None:
    """In one transaction: check the version, set the status, add one history record and
    set the case's `checkpoint` field to None."""
    raise not_built("EDM-14")


def get_case(case_id: str) -> CaseDetail:
    raise not_built("EDM-03")
