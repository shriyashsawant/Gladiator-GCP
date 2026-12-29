"""Hides private numbers. Used when an email arrives and again on everything read from its files.

Only clear formats, so order numbers, dates and transaction IDs stay readable.
"""

import re

PATTERNS = (
    # "account 1234", "account number is 1234", "A/c no. 1234"
    (
        r"(?i)\b((?:account|acct|a/c)(?: number| no\.?)?(?: is)?[\s:#-]*)"
        r"(?:\d{4}(?:[ -]\d{4})+|\d{4,})",  # one number, or one written in fours
        r"\1****",
    ),
    # Card numbers with spaces, hyphens, dots, or no separators.
    (r"\b(?:\d{4}[ .-]?\d{4}[ .-]?\d{4}[ .-]?\d{1,7}|\d{4}[ .-]?\d{6}[ .-]?\d{5})\b", "****"),
    # A card split over lines: 16 digits that start like a card (3 to 6, or 22 to 27).
    (r"\b(?:[3-6]\d{3}|2[2-7]\d{2})(?:\s+\d{4}){3}\b", "****"),
    (r"(?i)\b(password|otp|pin|cvv)(\s*(?::|=|is)\s*)\S+", r"\1\2****"),
    (r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b", "****"),  # possible Aadhaar number
    (r"\b[A-Z]{5}\d{4}[A-Z]\b", "****"),  # PAN
    (r"\+91[ -]?\d{5}[ -]?\d{5}\b", "****"),  # phone with country code
    (r"(?<![\w+])(?:0[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\w)", "****"),  # Indian mobile
    (r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b", "****"),  # email address
    (r"(?i)\b[\w.+-]+@[\w-]+\b", "****"),  # UPI IDs
)


def mask(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = re.sub(pattern, replacement, text)
    return text
