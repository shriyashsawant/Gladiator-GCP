"""Asks the model what kind of email this is. Not built yet (EDM-05)."""

from app.errors.domain import not_built
from app.modules.extraction.schemas import Extraction
from app.modules.triage.schemas import Analysis


def analyze(extraction: Extraction) -> Analysis:
    raise not_built("EDM-05")
