"""Writes the reply a person will check. Not built yet (EDM-11)."""

from app.errors.domain import not_built
from app.modules.drafts.schemas import Draft
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis


def write_draft(action_code: str, analysis: Analysis, sops: SopSearchResult) -> Draft:
    raise not_built("EDM-11")
