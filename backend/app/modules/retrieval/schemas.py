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


class SopSearchResult(BaseModel):
    status: MatchStatus
    hits: list[SopHit]
