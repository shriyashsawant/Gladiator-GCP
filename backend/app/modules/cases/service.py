from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases.schemas import Review
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft


def require_owner(case: dict[str, Any], user: User) -> None:
    """An officer may not work on a case assigned to another officer."""
    owner = case.get("assigned_to")
    if user.role is Role.OFFICER and owner and owner != user.user_id:
        message = "This case is assigned to another officer."
        raise AppError(ErrorCode.FORBIDDEN, message, 403)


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
