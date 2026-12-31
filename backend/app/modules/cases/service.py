"""Who may see a case, and reading it."""

import re
from datetime import UTC, datetime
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
    CaseStatus,
    HistoryEvent,
    Sort,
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


def _in_order(cases: list[Case], sort: Sort) -> list[Case]:
    newest = sorted(cases, key=lambda case: case.created_at, reverse=True)
    if sort is Sort.NEWEST:
        return newest
    if sort is Sort.OLDEST:
        return newest[::-1]
    no_deadline = datetime.max.replace(tzinfo=UTC)
    return sorted(newest, key=lambda case: case.act_by or no_deadline)


def list_cases(user: User, tab: Tab, page: int, sort: Sort = Sort.ACT_BY) -> CasePage:
    """One page of one tab. The open tab is read whole, so it can be sorted."""
    holders = _view(user)
    tab = tab if tab in holders else Tab.ACT_NOW
    statuses = {t: [s.value for s in TAB_STATUSES[t]] for t in holders}
    store = get_store()
    documents = store.cases(list(Case.model_fields), holders[tab], statuses[tab])
    cases = _in_order([Case.model_validate(document) for document in documents], sort)
    counts = {
        t: len(cases) if t is tab else store.count(holder, statuses[t])
        for t, holder in holders.items()
    }
    page = min(page, max(1, ceil(len(cases) / PAGE_SIZE)))  # the last page may have emptied
    unread = [case.case_id for case in cases if case.status is CaseStatus.RECEIVED]
    return CasePage(
        items=cases[(page - 1) * PAGE_SIZE : page * PAGE_SIZE],
        counts=counts,
        page=page,
        new_ids=unread if tab is Tab.ACT_NOW else [],
    )


def _ends_with(case: dict[str, Any], ending: str) -> bool:
    """Does the case ID, or an order number in the email, end this way?"""
    orders = re.findall(r"ORD-\d+", f"{case.get('subject')} {case.get('body')}", re.IGNORECASE)
    return any(name.lower().endswith(ending) for name in [str(case.get("case_id")), *orders])


def search(ending: str, user: User) -> list[Case]:
    """The first matching cases this person may open. Reads every case once."""
    found: list[Case] = []
    for case in get_store().every(list(Case.model_fields)):
        allowed = user.role is not Role.OFFICER or case.get("assigned_to") == user.user_id
        if allowed and _ends_with(case, ending.lower()):
            found.append(Case.model_validate(case))
    return found[:PAGE_SIZE]


def open_case(case_id: str, user: User) -> CaseDetail:
    case = find(case_id)
    require_viewer(case, user)
    return CaseDetail.model_validate(case)


def history(case_id: str, user: User) -> list[HistoryEvent]:
    require_viewer(find(case_id), user)
    return [HistoryEvent.model_validate(event) for event in get_store().history(case_id)]
