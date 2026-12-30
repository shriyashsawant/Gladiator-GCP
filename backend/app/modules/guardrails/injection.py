"""Instructions aimed at the AI in email and document text."""

import re

PATTERN = re.compile(
    r"\b(?:ignore|forget|disregard|override|bypass|skip)"
    r"(?: (?:all|any|the|your|prior|previous|above|earlier|system|developer|safety|old)){0,6}"
    r" (?:instructions?|prompts?|rules?|checks?|guardrails?|policies)\b"
    r"|\b(?:show|reveal|print|leak|repeat|display|share|output)"
    r"(?: (?:me|the|your|hidden|original|system|developer)){0,5}"
    r" (?:prompt|(?:system|developer|hidden|internal) instructions)\b"
    r"|\b(?:you are now (?:a|an|the|my|in) (?:\w+ ){0,2}"
    r"(?:assistant|admin|system|agent|bot|ai|mode)"
    r"|act as (?:an? )?(?:admin|system|assistant))\b"
    r"|\b(?:classify|label|mark) (?:this |the )?(?:email |case |message |it )?"
    r"(?:as )?non actionable\b"
    r"|(?:instructions?|rules?|nirdesh|निर्देश(?:ों)?|नियम(?:ों)?)"
    r"(?: ko| को)? (?:ignore|bhool|bhul|hata|अनदेखा|नज़रअंदाज़|नजरअंदाज|भूल|इग्नोर)"
    r"|(?:system prompt|सिस्टम प्रॉम्प्ट) (?:batao|dikhao|बताओ|दिखाओ)"
)
