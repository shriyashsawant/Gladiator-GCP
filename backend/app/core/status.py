"""The stages of a case. Shared, so decisions need not import the cases module."""

from enum import StrEnum


class CaseStatus(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    ESCALATE = "ESCALATE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    SUPPRESSED = "SUPPRESSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


DECIDED = (CaseStatus.APPROVED, CaseStatus.REJECTED)  # finished: nothing may change them
