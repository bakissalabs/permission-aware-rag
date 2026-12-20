"""The language of a question, French or English: the two languages of the corpus."""

from __future__ import annotations

import re
from typing import Literal

FRENCH_HINTS = re.compile(
    r"\b(le|la|les|des|du|de|un|une|est|sont|quel|quelle|quels|quelles|combien|pour|qui|"
    r"quand|où|comment|je|mon|ma|mes|on|au|aux|à|y a-t-il)\b|[éèêàùçôî]",
    re.IGNORECASE,
)
ENGLISH_HINTS = re.compile(
    r"\b(the|is|are|what|which|who|when|where|how|many|much|does|do|my|can|of|for)\b",
    re.IGNORECASE,
)


def language(question: str) -> Literal["fr", "en"]:
    """French or English, from common words and accents; English when unsure."""
    french = len(FRENCH_HINTS.findall(question))
    english = len(ENGLISH_HINTS.findall(question))
    return "fr" if french > english else "en"
