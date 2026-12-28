"""What a search returns."""

from enum import StrEnum

from pydantic import BaseModel


class MatchStatus(StrEnum):
    MATCHED = "matched"
    WEAK = "weak"
    NO_MATCH = "no_match"


class SopHit(BaseModel):
    sop_id: str
    version: str
    section: str
    excerpt: str
    score: float


class Reference(BaseModel):
    doc_id: str
    excerpt: str
    score: float


class SopSearchResult(BaseModel):
    status: MatchStatus
    hits: list[SopHit]
    policies: list[Reference] = []
    history: list[Reference] = []
