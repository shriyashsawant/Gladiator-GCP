import pytest
from pydantic import ValidationError

from app.modules.cases.schemas import Decision, Review
from app.modules.extraction.schemas import MAX_TEXT_BYTES, Extraction, TextElement
from app.modules.triage.schemas import Analysis, Category, DisputeType, Priority


@pytest.mark.parametrize("decision", [Decision.EDIT, Decision.REJECT])
def test_a_review_without_its_details_is_refused(decision: Decision) -> None:
    with pytest.raises(ValidationError):
        Review(decision=decision, reason="x", expected_version=1)


def analysis(category: Category, kind: DisputeType | None) -> Analysis:
    return Analysis(
        category=category, dispute_type=kind, priority=Priority.LOW, entities=[],
        missing_facts=[], summary="s", confidence=0.9, uncertain=False,
    )


def test_only_disputes_have_a_type() -> None:
    assert analysis(Category.DISPUTE, None).dispute_type is DisputeType.OTHER
    assert analysis(Category.GENERAL_QUERY, DisputeType.ITEM_ISSUE).dispute_type is None


def test_very_long_text_goes_to_a_person() -> None:
    big = TextElement(source_id="a", page=None, text="x" * MAX_TEXT_BYTES)
    small = TextElement(source_id="b", page=None, text="y")
    result = Extraction(elements=[big, small], needs_human=False)
    assert result.needs_human and result.elements == [big]
