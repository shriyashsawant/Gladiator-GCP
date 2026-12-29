"""Who gets a case after it is read."""

from typing import Any

import pytest

from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority
from app.modules.workflow import record


def assigned(category: Category, **found: Any) -> str | None:
    fields: dict[str, Any] = dict(
        category=category, dispute_type=DisputeType.DUPLICATE_CHARGE, priority=Priority.LOW,
        entities=[], missing_facts=[], summary="s", confidence=1, uncertain=False,
    )
    analysis = Analysis(**{**fields, **found})
    holder: str | None = record.fields({"analysis": analysis})["assigned_to"]
    return holder


@pytest.mark.parametrize(
    ("category", "found", "holder"),
    [
        (Category.DISPUTE, {}, "officer"),
        (Category.DISPUTE, {"uncertain": True}, None),
        # Money or safety at risk: the officer, even when unclear.
        (Category.DISPUTE, {"uncertain": True, "serious_risk": True}, "officer"),
        (
            Category.DISPUTE,
            {"uncertain": True, "dispute_type": DisputeType.UNAUTHORIZED_PAYMENT},
            "officer",
        ),
        (Category.GENERAL_QUERY, {}, None),
        (Category.NON_ACTIONABLE, {}, None),
    ],
)
def test_who_gets_a_case(category: Category, found: dict[str, Any], holder: str | None) -> None:
    assert assigned(category, **found) == holder
