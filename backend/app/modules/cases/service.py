"""Who may see a case, and reading it."""

from math import ceil
from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import (
    PAGE_SIZE,
    TAB_STATUSES,
    Case,
    CasePage,
    HistoryEvent,
    Tab,
)
from app.modules.cases.store import get_store
from app.modules.cases.views import CaseDetail

# ---- 1. Who may see or touch a case ----


def find(case_id: str) -> dict[str, Any]:
    case = get_store().get(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)
    return case


def require_viewer(case: dict[str, Any], user: User) -> None:
    """An officer sees only the cases assigned to them."""
    if user.role is Role.OFFICER and case.get("assigned_to") != user.user_id:
        raise AppError(ErrorCode.FORBIDDEN, "This case is not assigned to you.", 403)


# ---- 2. Reading ----


def list_cases(user: User, tab: Tab, page: int) -> CasePage:
    """One page of one tab. An officer gets only their own cases."""
    owner = user.user_id if user.role is Role.OFFICER else None
    store = get_store()
    counts = {t: store.count(owner, [s.value for s in TAB_STATUSES[t]]) for t in Tab}
    page = min(page, max(1, ceil(counts[tab] / PAGE_SIZE)))  # the last page may have emptied
    statuses = [s.value for s in TAB_STATUSES[tab]]
    skip = (page - 1) * PAGE_SIZE
    found = store.cases(list(Case.model_fields), owner, statuses, skip, PAGE_SIZE)
    return CasePage(items=[Case.model_validate(c) for c in found], counts=counts, page=page)


def open_case(case_id: str, user: User) -> CaseDetail:
    case = find(case_id)
    require_viewer(case, user)
    return CaseDetail.model_validate(case)


def history(case_id: str, user: User) -> list[HistoryEvent]:
    require_viewer(find(case_id), user)
    return [HistoryEvent.model_validate(event) for event in get_store().history(case_id)]
