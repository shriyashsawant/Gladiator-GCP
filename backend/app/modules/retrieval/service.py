from app.errors.domain import not_built
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


def reindex() -> None:
    """Build the collections from the bucket's `sops/` folder, or the repository files."""
    raise not_built("EDM-07")


def search(analysis: Analysis) -> SopSearchResult:
    raise not_built("EDM-08")
