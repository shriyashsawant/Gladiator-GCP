"""A person's decision: who may make it, and how it is saved."""

from datetime import UTC, datetime
from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import Case, CaseStatus, Decision, HistoryEvent, Restore, Review
from app.modules.cases.store import get_store
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.triage.schemas import Category

# A case in one of these is waiting for a person.
WAITING = (CaseStatus.READY_FOR_REVIEW, CaseStatus.NEEDS_INFORMATION, CaseStatus.ESCALATE)


# ---- Who may see or touch a case ----


def find(case_id: str) -> dict[str, Any]:
    case = get_store().get(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return case


def require_viewer(case: dict[str, Any], user: User) -> None:
    """An officer sees only the cases assigned to them."""
    if user.role is Role.OFFICER and case.get("assigned_to") != user.user_id:
        raise AppError(ErrorCode.FORBIDDEN, "This case is not assigned to you.", 403)


def require_owner(case: dict[str, Any], user: User) -> None:
    """An officer may not work on a case assigned to another officer."""
    if case.get("assigned_to"):
        require_viewer(case, user)


def _require_reviewer(case: dict[str, Any], decision: Decision, user: User) -> None:
    """Officers decide disputes. Agents handle the rest, and can hand a dispute over."""
    disputed = case.get("category") == Category.DISPUTE
    escalating = decision is Decision.ESCALATE
    allowed = False  # any other role

    if user.role is Role.OFFICER:
        require_viewer(case, user)
        allowed = disputed and not escalating  # it is already with the officer
    elif user.role is Role.AGENT and disputed:
        allowed = escalating  # an agent can only hand a dispute over
    elif user.role is Role.AGENT:
        allowed = not escalating  # only a dispute is handed over

    if not allowed:
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot make this decision.", 403)


# ---- Review (EDM-13) ----


def check_review(case_id: str, review: Review, user: User) -> None:
    """Refuse an old version, a case that is not waiting, or the wrong person."""
    case = find(case_id)
    if case["version"] != review.expected_version:
        message = "The case has changed. Open it again."
        raise AppError(ErrorCode.STALE_REVIEW, message, 409)
    if case["status"] not in WAITING:
        message = "This case is not waiting for review."
        raise AppError(ErrorCode.NOT_AWAITING_REVIEW, message, 409)
    _require_reviewer(case, review.decision, user)


# ---- Saving (EDM-14) ----


def _record(case_id: str, version: int, fields: dict[str, Any], event: HistoryEvent) -> None:
    saved = {**event.model_dump(), "actor_role": event.actor_role.value}
    if not get_store().decide(case_id, version, fields, saved):
        raise AppError(ErrorCode.STALE_REVIEW, "The case has changed. Open it again.", 409)


def save_decision(
    case_id: str, review: Review, actor: User, recommended: Recommendation, draft: Draft | None
) -> None:
    """Called by the graph when it resumes after the review pause."""
    check_review(case_id, review, actor)
    drafted = draft.draft_text if draft else None
    final = {Decision.APPROVE: drafted, Decision.EDIT: review.edited_text}

    if review.decision is Decision.ESCALATE:
        fields: dict[str, Any] = {"status": CaseStatus.ESCALATE.value}  # still waiting
        chosen = None
    else:
        rejected = review.decision is Decision.REJECT
        status = CaseStatus.REJECTED if rejected else CaseStatus.APPROVED
        fields = {"status": status.value, "checkpoint": None}
        chosen = review.chosen_action or recommended.action_code

    event = HistoryEvent(
        actor_id=actor.user_id,
        actor_role=actor.role,
        action=review.decision.value,
        reason=review.reason,
        at=datetime.now(UTC),
        recommended_action=recommended.action_code,
        recommended_text=drafted,
        chosen_action=chosen,
        final_text=final.get(review.decision),
    )
    _record(case_id, review.expected_version, fields, event)


def restore(case_id: str, request: Restore, user: User) -> Case:
    """Bring back an email wrongly marked as needing no reply."""
    case = find(case_id)
    if case["status"] != CaseStatus.SUPPRESSED:
        message = "Only a suppressed case can be restored."
        raise AppError(ErrorCode.ALREADY_PROCESSED, message, 409)
    event = HistoryEvent(
        actor_id=user.user_id,
        actor_role=user.role,
        action="restore",
        reason=request.reason,
        at=datetime.now(UTC),
    )
    # `restored` stops the next run from suppressing it again.
    fields = {"status": CaseStatus.RECEIVED.value, "checkpoint": None, "restored": True}
    _record(case_id, case["version"], fields, event)
    return Case.model_validate(find(case_id))


# ---- Reading ----


def list_cases(user: User) -> list[Case]:
    """Nearest deadline first. An officer gets only their own cases."""
    owner = user.user_id if user.role is Role.OFFICER else None
    found = [Case.model_validate(c) for c in get_store().cases(list(Case.model_fields), owner)]
    later = datetime.max.replace(tzinfo=UTC)  # no deadline goes last
    return sorted(found, key=lambda case: (case.act_by or later, case.case_id))


def history(case_id: str, user: User) -> list[HistoryEvent]:
    require_viewer(find(case_id), user)
    return [HistoryEvent.model_validate(event) for event in get_store().history(case_id)]


def get_case(case_id: str) -> CaseDetail:
    return CaseDetail.model_validate(find(case_id))


def open_case(case_id: str, user: User) -> CaseDetail:
    case = find(case_id)
    require_viewer(case, user)
    from app.modules.cases import record
    from app.modules.workflow.checkpoint import get_checkpointer

    saved = get_checkpointer().get_tuple(
        {"configurable": {"thread_id": case_id, "checkpoint_ns": ""}}
    )
    state = saved.checkpoint.get("channel_values", {}) if saved else {}
    extraction = state.get("extraction")
    if extraction:
        fields = record.fields({"extraction": extraction})
        display_fields = {
            "body": fields["body"],
            "extracted_attachments": fields["extracted_attachments"],
        }
        if any(case.get(key) != value for key, value in display_fields.items()):
            get_store().write(case_id, display_fields)
            case = {**case, **display_fields}
    return CaseDetail.model_validate(case)
