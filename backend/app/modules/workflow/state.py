"""The data passed from one step to the next."""

from typing import TypedDict

from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.extraction.schemas import Extraction
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


class CaseState(TypedDict, total=False):
    case_id: str
    received_at: str  # when the email reached us; deadlines count from here
    restored: bool  # a person said this mail needs an answer
    extraction: Extraction
    analysis: Analysis
    sops: SopSearchResult
    retrieval_duration_ms: int
    recommendation: Recommendation
    draft: Draft
    escalated: bool  # passed to the other person, so it waits again
    holder: str  # who a person passed it to
