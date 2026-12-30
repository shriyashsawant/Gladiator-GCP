"""What a person does to a case: approve, edit, reject, pass it on, or restore."""

from datetime import UTC, datetime
from typing import Any

from app.core.identity import Role, User
from app.core.masking import mask
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import (
    OFFICER,
    Case,
    CaseStatus,
    Decision,
    HistoryEvent,
    Restore,
    Review,
)
from app.modules.cases.service import find, require_viewer
from app.modules.cases.store import get_store
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft

# A case in one of these is waiting for a person.
WAITING = (CaseStatus.READY_FOR_REVIEW, CaseStatus.NEEDS_INFORMATION, CaseStatus.ESCALATE)


# Passing a case on: who gets it, and the status it waits in.
HANDOVER = {
    Decision.ESCALATE: (OFFICER, CaseStatus.ESCALATE),
    Decision.SEND_BACK: (None, CaseStatus.READY_FOR_REVIEW),
}


# ---- 1. A person decides ----


def _require_reviewer(case: dict[str, Any], decision: Decision, user: User) -> None:
    """Whoever has the case decides it. Each role can also pass it to the other."""
    with_officer = case.get("assigned_to") is not None
    allowed = False  # any other role

    if user.role is Role.OFFICER:
        require_viewer(case, user)  # only a case assigned to them
        allowed = decision is not Decision.ESCALATE  # it is already with the officer
    elif user.role is Role.AGENT and not with_officer:
        # A case nobody could read may be a dispute: pass it on, unless the officer returned it.
        read = case.get("category") is not None or bool(case.get("returned"))
        allowed = decision is Decision.ESCALATE or (read and decision is not Decision.SEND_BACK)

    if not allowed:
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot make this decision.", 403)


def check_review(case: dict[str, Any], review: Review, user: User) -> None:
    """Refuse an old version, a case that is not waiting, or the wrong person."""
    if case["version"] != review.expected_version:
        message = "The case has changed. Open it again."
        raise AppError(ErrorCode.STALE_REVIEW, message, 409)
    if case["status"] not in WAITING:
        message = "This case is not waiting for review."
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)
    _require_reviewer(case, review.decision, user)


def save_decision(
    case_id: str, review: Review, actor: User, recommended: Recommendation, draft: Draft | None
) -> None:
    """Called by the graph when it resumes after the review pause.

    The workflow has already checked the person; saving refuses an old version.
    """
    if review.decision in HANDOVER:  # still waiting, now for the other person
        holder, status = HANDOVER[review.decision]
        fields: dict[str, Any] = {"status": status.value, "assigned_to": holder}
        if review.decision is Decision.SEND_BACK:
            fields["returned"] = True
        chosen = None
    else:
        rejected = review.decision is Decision.REJECT
        status = CaseStatus.REJECTED if rejected else CaseStatus.APPROVED
        fields = {"status": status.value, "checkpoint": None}  # finished
        chosen = review.chosen_action or recommended.action_code

    drafted = draft.draft_text if draft else None
    edited = mask(review.edited_text) if review.edited_text else None
    final = {Decision.APPROVE: drafted, Decision.EDIT: edited}
    event = HistoryEvent(
        actor_id=actor.user_id,
        actor_role=actor.role,
        action=review.decision.value,
        reason=mask(review.reason),
        at=datetime.now(UTC),
        recommended_action=recommended.action_code,
        recommended_text=drafted,
        chosen_action=chosen,
        final_text=final.get(review.decision),
    )
    _save_with_history(case_id, review.expected_version, fields, event)


# ---- 2. Bring back a case that was set aside ----


def restore(case_id: str, request: Restore, user: User) -> Case:
    """For an email wrongly marked as needing no reply."""
    if user.role is not Role.AGENT:
        raise AppError(ErrorCode.FORBIDDEN, "Only support agents can restore cases.", 403)
    case = find(case_id)
    if case["status"] != CaseStatus.SUPPRESSED:
        message = "Only a suppressed case can be restored."
        raise AppError(ErrorCode.ALREADY_PROCESSED, message, 409)
    event = HistoryEvent(
        actor_id=user.user_id,
        actor_role=user.role,
        action="restore",
        reason=mask(request.reason),
        at=datetime.now(UTC),
    )
    # `restored` stops the next run from suppressing it again.
    fields: dict[str, Any] = {
        "status": CaseStatus.RECEIVED.value, "checkpoint": None,
        "restored": True, "processing_failed": False, "reasons": [],
    }
    _save_with_history(case_id, case["version"], fields, event)
    return Case.model_validate(find(case_id))


# ---- Saving (used by 1 and 2) ----


def _save_with_history(
    case_id: str, version: int, fields: dict[str, Any], event: HistoryEvent
) -> None:
    """The change and its history entry are saved together, or not at all."""
    saved = {**event.model_dump(), "actor_role": event.actor_role.value}
    if not get_store().decide(case_id, version, fields, saved):
        raise AppError(ErrorCode.STALE_REVIEW, "The case has changed. Open it again.", 409)
