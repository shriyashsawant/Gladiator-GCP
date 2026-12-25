from app.errors.domain import not_built
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


def reindex() -> None:
    """Read the bucket's `sops/` folder (or the repository files), then index_file.publish()."""
    raise not_built("EDM-07")


def search(analysis: Analysis) -> SopSearchResult:
    raise not_built("EDM-08")
