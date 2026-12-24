from app.errors.domain import not_built
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


def search(analysis: Analysis) -> SopSearchResult:
    raise not_built("EDM-08")
