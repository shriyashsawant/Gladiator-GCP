"""EDM-13 review validation and EDM-14 decision persistence."""

from datetime import UTC, datetime

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases.schemas import CaseStatus, Decision, Review
from app.modules.cases.store import get_store
from app.modules.cases.views import CaseDetail
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts.schemas import Draft
from app.modules.triage.schemas import Category


def get_case(case_id: str) -> CaseDetail:
    raise not_built("EDM-03")


def check_review(case_id: str, review: Review, user: User) -> None:
    """Validate reviewer role, assignment, version and case status."""
    if user.role not in (Role.AGENT, Role.OFFICER):
        raise AppError(ErrorCode.FORBIDDEN, "Review denied.", 403)

    data = get_store().get(case_id)
    if data is None:
        raise AppError(ErrorCode.NOT_FOUND, "Case not found.", 404)

    case = CaseDetail.model_validate(data)
    if case.version != review.expected_version:
        raise AppError(ErrorCode.STALE_REVIEW, "Outdated review.", 409)

    if case.status not in (CaseStatus.READY_FOR_REVIEW, CaseStatus.ESCALATE):
        raise AppError(ErrorCode.INVALID_INPUT, "Case is not reviewable.", 400)

    if user.role is Role.OFFICER:
        allowed = (
            case.category is Category.DISPUTE
            and case.assigned_to == user.user_id
        )
    else:
        escalating = review.decision is Decision.ESCALATE or (
            review.decision is Decision.REJECT
            and (review.chosen_action or "").strip().lower() == "escalate"
        )
        allowed = case.category is Category.GENERAL_QUERY or (
            case.category is Category.DISPUTE and escalating
        )

    if not allowed:
        raise AppError(ErrorCode.FORBIDDEN, "Review denied.", 403)


def save_decision(
    case_id: str,
    review: Review,
    actor: User,
    recommended: Recommendation,
    draft: Draft | None,
) -> None:
    """Atomically update the case and append review history."""
    check_review(case_id, review, actor)

    action = recommended.action_code
    text = draft.draft_text if draft else None
    escalating = review.decision is Decision.ESCALATE or (
        review.decision is Decision.REJECT
        and (review.chosen_action or "").strip().lower() == "escalate"
    )
    status = (
        CaseStatus.ESCALATE if escalating
        else CaseStatus.REJECTED if review.decision is Decision.REJECT
        else CaseStatus.APPROVED
    )

    event = {
        "actor_id": actor.user_id,
        "actor_role": actor.role.value,
        "action": review.decision.value,
        "reason": review.reason,
        "at": datetime.now(UTC).isoformat(),
        "recommended_action": action,
        "recommended_text": text,
        "chosen_action": review.chosen_action or action,
        "final_text": (
            review.edited_text if review.decision is Decision.EDIT
            else text if review.decision is Decision.APPROVE
            else None
        ),
    }
    updates = {
        "status": status.value,
        "version": review.expected_version + 1,
        "checkpoint": None,
    }
    get_store().commit_decision(
        case_id, review.expected_version, updates, event
    )