"""Legal, fraud and safety terms that require urgent review."""

import re

PATTERN = re.compile(
    r"\b(?:lawyers?|courts?|ombudsman|fraud\w*|unauthori[sz]ed|data breach|chargeback|legal action"
    r"|social media|the press|go to (?:the )?media|sue you|suicid\w*|self harm"
    r"|(?:hurt|kill|harm) (?:you|myself|your staff)|end my life|jaan se maar)\b"
    r"|वकील|अदालत|धोखाधड़ी|आत्महत्या|जान से मार"
)
