"""Hides private numbers. Used when an email arrives and again on everything read from its files.

Only clear formats, so order numbers, dates and transaction IDs stay readable.
"""

import re

PATTERNS = (
    # "account 1234", "account number is 1234", "A/c no. 1234"
    (
        r"(?i)\b((?:account|acct|a/c)(?:\s+number|\s+no\.?)?(?:\s+is)?[\s:#-]*)"
        r"\d{4,}(?:[\s-]+\d{2,})*",
        r"\1****",
    ),
    # Document readers can put tabs, multiple spaces or line breaks between card groups.
    (r"\b(?:\d{4}[\s-]*\d{4}[\s-]*\d{4}[\s-]*\d{1,7}|\d{4}[\s-]*\d{6}[\s-]*\d{5})\b", "****"),
    (r"(?i)\b(password|otp|pin|cvv)(\s*(?::|=|is)\s*)\S+", r"\1\2****"),
    (r"\b\d{4} \d{4} \d{4}\b", "****"),  # Aadhaar, written in groups
    (r"\b[A-Z]{5}\d{4}[A-Z]\b", "****"),  # PAN
    (r"\+91[ -]?\d{5}[ -]?\d{5}\b", "****"),  # phone with country code
    (r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b", "****"),  # email address
)


def mask(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = re.sub(pattern, replacement, text)
    return text
