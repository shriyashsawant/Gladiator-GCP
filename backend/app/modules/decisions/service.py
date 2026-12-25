from app.errors.domain import not_built
from app.modules.decisions.schemas import Recommendation
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


def recommend(analysis: Analysis, sops: SopSearchResult) -> Recommendation:
    raise not_built("EDM-10")
