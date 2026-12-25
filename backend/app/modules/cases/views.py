"""What the case page receives: the case plus what the graph found."""

from app.modules.cases.schemas import Case
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


class CaseDetail(Case):
    analysis: Analysis | None = None
    sops: SopSearchResult | None = None
    recommendation: Recommendation | None = None
    draft: Draft | None = None
