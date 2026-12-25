from app.errors.domain import not_built
from app.modules.extraction.schemas import Extraction


def extract(case_id: str) -> Extraction:
    raise not_built("EDM-04")
