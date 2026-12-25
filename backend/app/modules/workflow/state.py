from typing import TypedDict

from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.extraction.schemas import Extraction
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


class CaseState(TypedDict, total=False):
    case_id: str
    uploaded_image_refs: list[str]
    extraction: Extraction
    analysis: Analysis
    sops: SopSearchResult
    recommendation: Recommendation
    draft: Draft
    escalated: bool
