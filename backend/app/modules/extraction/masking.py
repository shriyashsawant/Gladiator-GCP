"""Hide private numbers before any text reaches the model."""

import re

from app.modules.intake import service as intake

# Only clear formats, so order numbers, dates and transaction IDs stay readable.
PATTERNS = (
    (r"(?i)\b(password|otp|pin|cvv)(\s*(?::|=|is)\s*)\S+", r"\1\2****"),
    (r"\b\d{4} \d{4} \d{4}\b", "****"),  # Aadhaar, written in groups
    (r"\b[A-Z]{5}\d{4}[A-Z]\b", "****"),  # PAN
    (r"\+91[ -]?\d{5}[ -]?\d{5}\b", "****"),  # phone with country code
    (r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b", "****"),  # email address
)


def mask(text: str) -> str:
    text = intake.mask(text)  # cards and bank accounts, the same rule as at intake
    for pattern, replacement in PATTERNS:
        text = re.sub(pattern, replacement, text)
    return text
