from app.core.identity import User
from app.errors.domain import not_built
from app.modules.cases.schemas import Review
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft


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
