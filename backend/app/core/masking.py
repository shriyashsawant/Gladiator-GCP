"""Hides private numbers. Used when an email arrives and again on everything read from its files.

Only clear formats, so order numbers, dates and transaction IDs stay readable.
"""

import re
import unicodedata

PATTERNS = (
    # Credentials in pasted API snippets and support messages.
    (
        r"(?i)\b(bearer\s+|(?:api[ _-]?key|access[ _-]?token|client[ _-]?secret)"
        r"\s*(?:is\b|[:=])\s*)[^\s,;]+",
        r"\1****",
    ),
    (r"(?i)\b((?:otp|pin|cvv)\s+)\d{3,8}\b", r"\1****"),
    # "account 1234", "account number is 1234", "A/c no. 1234"
    (
        r"(?i)\b((?:account|acct|a/c)(?: number| no\.?)?(?: is)?[\s:#-]*)"
        r"(?:\d{4}(?:[\s.-]+\d{4,})+|\d{4,})",
        r"\1****",
    ),
    # Card numbers with spaces, hyphens, dots, or no separators.
    # Across lines, require a card prefix to avoid hiding columns of dates and amounts.
    (
        r"\b(?:[3-6]\d{3}|2[2-7]\d{2})(?:(?:[\s.-]*\d{4}){2}[\s.-]*\d{1,7}"
        r"|[\s.-]*\d{6}[\s.-]*\d{5})\b",
        "****",
    ),
    (r"\b(?:\d{4}[ .-]*\d{4}[ .-]*\d{4}[ .-]*\d{1,7}|\d{4}[ .-]*\d{6}[ .-]*\d{5})\b", "****"),
    (r"(?i)\b(password|otp|pin|cvv)(\s*(?::|=|is)\s*)\S+", r"\1\2****"),
    (r"\b\d{4} \d{4} \d{4}\b", "****"),  # Aadhaar, written in groups
    (r"\b[A-Z]{5}\d{4}[A-Z]\b", "****"),  # PAN
    (r"\+91[ -]?\d{5}[ -]?\d{5}\b", "****"),  # phone with country code
    (r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b", "****"),  # email address
    (r"\b[\w.+-]+@[A-Za-z][\w-]*\b", "****"),  # UPI ID
)

# A 10 digit mobile number, or a 12 digit Aadhaar number written together or with hyphens.
BARE_NUMBER = r"(?<![\w+])(?:\d{4}-?\d{4}-?\d{4}|(?:0[ -]?)?[6-9]\d{4}[ -]?\d{5})(?!\w)"

# Words that say the number after them is a reference or an amount, which an officer needs.
REFERENCE_WORDS = re.compile(
    r"(?i)(\b(orders?|transaction|txn|utr|awb|tracking|invoice|ref|reference|inr|rs\.?)|₹)"
    r"( id| no\.?| number)?( is)?[\s:#-]*$"
)


def _hide_unless_named(found: re.Match[str]) -> str:
    before = found.string[: found.start()]
    return found[0] if REFERENCE_WORDS.search(before) else "****"


def mask(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = re.sub(pattern, replacement, text)
    return re.sub(BARE_NUMBER, _hide_unless_named, text)


_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
# Redact explicitly labelled personal details from the model copy only.
_PERSONAL = re.compile(
    r"(?im)^([ \t]*(?:(?:full|customer) )?name|[ \t]*(?:(?:home|shipping|billing|delivery) )?"
    r"address)[ \t]*[:=][^\r\n]+"
)


def visible_text(text: str) -> str:
    """Remove hidden formatting and convert full-width characters before security checks."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def mask_for_model(text: str) -> str:
    """Recheck even a checkpoint created before the current masking rules."""
    return _PERSONAL.sub(r"\1: ****", mask(visible_text(text)))
