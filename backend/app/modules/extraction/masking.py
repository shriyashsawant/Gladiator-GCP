"""Remove common secrets and identifiers before extracted text reaches the model."""

import re

PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[REDACTED SECRET]"),
    (re.compile(r"(?i)\b(?:password|passcode|pin|cvv|cvc|otp|one[- ]time (?:password|code)|"
                r"api[_ -]?key|access[_ -]?token|auth(?:orization)? token|client secret)"
                r"\s*(?::|=|\bis\b)\s*(?:\"[^\"]+\"|'[^']+'|[^\s,;]+)"), "[REDACTED SECRET]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}"), "[REDACTED TOKEN]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|AKIA[0-9A-Z]{16})\b"), "[REDACTED KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
     "[REDACTED TOKEN]"),
    (re.compile(r"(?i)\b(?:bank\s+)?(?:account|a/c)(?:\s+(?:number|no\.?))?"
                r"\s*[:#-]?\s*\d{6,18}\b"), "[REDACTED ACCOUNT]"),
    (re.compile(r"(?<!\w)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![ -]?\d)(?!\w)"),
     "[REDACTED AADHAAR]"),
    (re.compile(r"(?<!\w)[A-Z]{5}\d{4}[A-Z](?!\w)", re.I), "[REDACTED PAN]"),
    (re.compile(r"(?<!\w)(?:\d[ -]?){12,18}\d(?!\w)"), "[REDACTED CARD]"),
    (re.compile(r"(?<!\w)(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\w)"),
     "[REDACTED PHONE]"),
    (re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"), "[REDACTED EMAIL]"),
)


# Replace recognized sensitive values before returning text.
def mask(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text
