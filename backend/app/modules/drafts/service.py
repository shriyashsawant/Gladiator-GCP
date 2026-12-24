from app.errors.domain import not_built
from app.modules.drafts.schemas import Draft
from app.modules.retrieval.schemas import SopSearchResult


def write_draft(action_code: str, sops: SopSearchResult) -> Draft:
    raise not_built("EDM-11")
