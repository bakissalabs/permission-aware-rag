"""Small formatting helpers shared by the document templates."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from permission_aware_rag.corpus.model import Lang

MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
    "octobre", "novembre", "décembre",
)  # fmt: skip
MONTHS_EN = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip


def day(value: date, lang: Lang) -> str:
    """`3 mars 2026`, `1er mars 2026` or `3 March 2026`."""
    if lang == "fr":
        first = "1er" if value.day == 1 else str(value.day)
        return f"{first} {MONTHS_FR[value.month - 1]} {value.year}"
    return f"{value.day} {MONTHS_EN[value.month - 1]} {value.year}"


def month(value: date, lang: Lang) -> str:
    """`mars 2026` or `March 2026`."""
    months = MONTHS_FR if lang == "fr" else MONTHS_EN
    return f"{months[value.month - 1]} {value.year}"


def euros(amount: float, lang: Lang) -> str:
    """`12 500 €` or `€12,500`; cents only when there are some."""
    whole = float(amount).is_integer()
    text = f"{amount:,.0f}" if whole else f"{amount:,.2f}"
    if lang == "fr":
        return text.replace(",", "\u202f").replace(".", ",") + "\u00a0€"
    return f"€{text}"


def percent(value: float, lang: Lang) -> str:
    """`12,5 %` or `12.5%`."""
    text = f"{value:g}"
    return text.replace(".", ",") + "\u00a0%" if lang == "fr" else f"{text}%"


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """A Markdown table."""
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def bullets(items: Sequence[str]) -> str:
    """A Markdown list."""
    return "\n".join(f"- {item}" for item in items)


def doc(*parts: str) -> str:
    """Join blocks with a blank line; end with a newline."""
    return "\n\n".join(part.strip("\n") for part in parts if part) + "\n"
