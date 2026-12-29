from collections.abc import Iterator

import pytest

from app.core.identity import Role, User
from app.core.masking import mask
from app.errors.domain import AppError
from app.modules.auth import throttle
from app.modules.cases.review import _require_reviewer
from app.modules.cases.schemas import Decision
from app.modules.drafts.service import _valid_fact
from app.modules.triage.schemas import Analysis, Category, Priority
from app.modules.workflow.graph import after_analyze

AGENT = User(user_id="agent", role=Role.AGENT)


# ---- 1. A case with no category ----


def test_an_agent_cannot_approve_an_unclassified_case_only_hand_it_over() -> None:
    with pytest.raises(AppError):
        _require_reviewer({"category": None}, Decision.APPROVE, AGENT)
    _require_reviewer({"category": None}, Decision.ESCALATE, AGENT)


def test_the_officer_can_decide_it_once_handed_over() -> None:
    officer = User(user_id="officer", role=Role.OFFICER)
    _require_reviewer({"category": None, "assigned_to": "officer"}, Decision.APPROVE, officer)


# ---- 2. What a draft may repeat ----


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("order_id", "#23504"),
        ("order_id", "ORD-112371"),
        ("amount", "INR 1,299"),
        ("amount", "₹1,299.00"),
        ("amount", "799 INR"),
    ],
)
def test_normal_references_and_amounts_are_accepted(name: str, value: str) -> None:
    assert _valid_fact(name, value)


@pytest.mark.parametrize("value", ["PAID-IN-FULL-2-TIMES", "refund of INR 500 is approved"])
def test_a_sentence_is_not_an_order_number(value: str) -> None:
    assert not _valid_fact("order_id", value)


# ---- 3. Wrong passwords ----


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    now = [100.0]
    monkeypatch.setattr(throttle, "monotonic", lambda: now[0])
    throttle._failures.clear()
    yield now
    throttle._failures.clear()


def test_one_address_is_slowed_and_others_are_not(clock: list[float]) -> None:
    for _ in range(throttle.LIMIT):
        throttle.record_failure("guesser")
    with pytest.raises(AppError) as refused:
        throttle.check("guesser")
    assert refused.value.http_status == 429
    throttle.check("colleague")
    clock[0] += throttle.WINDOW_SECONDS + 1
    throttle.check("guesser")


# ---- 4. Masking ----


@pytest.mark.parametrize(
    "private",
    ["4111.1111.1111.1111", "123456789012", "1234-5678-9012", "9876543210", "ravi.k@ybl"],
)
def test_private_numbers_are_hidden(private: str) -> None:
    assert private not in mask(private)


@pytest.mark.parametrize(
    "kept",
    [
        "Order 9876543210",
        "transaction ID: 234567890123",
        "UPI ref 412345678901",
        "AWB no. 7012345678",
        "Tracking 98765 43210 9",
        "3 items@499",
    ],
)
def test_references_an_officer_needs_are_kept(kept: str) -> None:
    assert mask(kept) == kept


# ---- 5. A flagged email is never dropped ----


@pytest.mark.parametrize(
    "flag",
    [
        {"instructs_the_ai": True},
        {"evidence_disagrees": True},
        {"serious_risk": True},
        {"missing_facts": ["order"]},
    ],
)
def test_a_flagged_email_is_not_dropped_as_noise(flag: dict[str, object]) -> None:
    noise = Analysis(
        category=Category.NON_ACTIONABLE,
        dispute_type=None,
        priority=Priority.LOW,
        entities=[],
        missing_facts=[],
        summary="",
        confidence=1,
        uncertain=False,
    ).model_copy(update=flag)
    assert after_analyze({"analysis": noise}) == "retrieve"  # type: ignore[typeddict-item]
