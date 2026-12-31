"""Who may see a case, and reading it."""

from math import ceil
from typing import Any

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import (
    OFFICER,
    PAGE_SIZE,
    TAB_STATUSES,
    Case,
    CasePage,
    HistoryEvent,
    Tab,
)
from app.modules.cases.store import ANY, get_store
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


def _view(user: User) -> dict[Tab, str | None]:
    """The tabs this person has, and whose cases each one shows."""
    if user.role is Role.OFFICER:
        return {Tab.ACT_NOW: user.user_id, Tab.NEEDS_INFORMATION: user.user_id,
                Tab.CLOSED: user.user_id}
    return {Tab.ACT_NOW: None, Tab.NEEDS_INFORMATION: None, Tab.NO_REPLY: None,
            Tab.WITH_OFFICER: OFFICER, Tab.CLOSED: ANY}  # an agent can answer "what happened?"


def list_cases(user: User, tab: Tab, page: int) -> CasePage:
    """One page of one tab."""
    holders = _view(user)
    tab = tab if tab in holders else Tab.ACT_NOW
    statuses = {t: [s.value for s in TAB_STATUSES[t]] for t in holders}
    store = get_store()
    counts = {t: store.count(holder, statuses[t]) for t, holder in holders.items()}
    page = min(page, max(1, ceil(counts[tab] / PAGE_SIZE)))  # the last page may have emptied
    skip = (page - 1) * PAGE_SIZE
    found = store.cases(list(Case.model_fields), holders[tab], statuses[tab], skip, PAGE_SIZE)
    return CasePage(items=[Case.model_validate(c) for c in found], counts=counts, page=page)


def search(ending: str, user: User) -> list[Case]:
    """Cases whose ID ends this way, only those this person may open. Reads every ID once."""
    store = get_store()
    matching = [key for key in store.ids() if key.lower().endswith(ending.lower())]
    found: list[Case] = []
    for key in matching:
        case = find(key)
        if user.role is not Role.OFFICER or case.get("assigned_to") == user.user_id:
            found.append(Case.model_validate(case))
        if len(found) == PAGE_SIZE:
            break
    return found


def open_case(case_id: str, user: User) -> CaseDetail:
    case = find(case_id)
    require_viewer(case, user)
    return CaseDetail.model_validate(case)


def history(case_id: str, user: User) -> list[HistoryEvent]:
    require_viewer(find(case_id), user)
    return [HistoryEvent.model_validate(event) for event in get_store().history(case_id)]
