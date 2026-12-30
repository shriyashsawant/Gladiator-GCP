"""Screen a copy of the text without changing the original evidence."""

import re
from dataclasses import dataclass

from app.core.masking import visible_text
from app.modules.guardrails import injection, risk

# Keep Devanagari vowel marks when removing punctuation between words.
_SEPARATORS = re.compile(r"(?:[^\w\u0900-\u097f]|_)+")


@dataclass(frozen=True)
class Signals:
    empty: bool
    instructs_ai: bool
    serious_risk: bool

    @property
    def needs_attention(self) -> bool:
        return self.instructs_ai or self.serious_risk


def screen(text: str) -> Signals:
    words = _SEPARATORS.sub(" ", visible_text(text).casefold()).strip()
    return Signals(
        empty=not words,
        instructs_ai=bool(injection.PATTERN.search(words)),
        serious_risk=bool(risk.PATTERN.search(words)),
    )
