from app.core.identity import User
from app.errors.domain import not_built
from app.modules.cases.schemas import Case, CaseStatus, Review
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.extraction.schemas import Extraction
from app.modules.triage.schemas import Analysis


def current_status(case_id: str) -> CaseStatus:
    raise not_built("EDM-14")


def save_intake(case_id: str, extraction: Extraction) -> None:
    raise not_built("EDM-14")


def save_analysis(case_id: str, analysis: Analysis) -> None:
    raise not_built("EDM-14")


def check_review(case_id: str, review: Review, user: User) -> None:
    """Refuse the wrong role, an officer not assigned, or an old version of the case."""
    raise not_built("EDM-13")


def save_decision(
    case_id: str, review: Review, actor: str, recommended: Recommendation, draft: Draft | None
) -> None:
    raise not_built("EDM-14")


def get_case(case_id: str) -> Case:
    raise not_built("EDM-03")


def save_result(
    case_id: str, analysis: Analysis | None, result: Recommendation, draft: Draft | None
) -> None:
    raise not_built("EDM-14")
