from app.errors.domain import not_built
from app.modules.cases.schemas import CaseStatus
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


def save_result(
    case_id: str, analysis: Analysis | None, result: Recommendation, draft: Draft | None
) -> None:
    raise not_built("EDM-14")
