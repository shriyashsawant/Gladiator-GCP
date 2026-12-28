import pytest

from app.core.masking import mask


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Card 4111\n1111\n1111\n1111", "Card ****"),
        ("Account number is\n123456789012", "Account number is\n****"),
        ("account 1234 5678 9012", "account ****"),
    ],
)
def test_numbers_that_wrap_are_hidden(text: str, masked: str) -> None:
    assert mask(text) == masked


@pytest.mark.parametrize(
    "text",
    ["2026-01-05 refund of 4899", "450 rupees paid", "Amount\n2026\n1200\n4500\n9999"],
)
def test_dates_and_amounts_stay_readable(text: str) -> None:
    assert text in mask(f"Account 123456 {text}")
