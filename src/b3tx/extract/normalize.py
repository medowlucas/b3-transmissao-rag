"""Normalization of Brazilian-formatted numbers and dates found in model output."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

# A number below this is read as a fraction (0.064986 -> 6.4986%). Kept low on purpose:
# CDI spreads such as 0.63 are already percentages and must stay as they are.
FRACTION_BELOW = 0.1

_MONTHS = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def fraction_to_pct(value: float | None) -> float | None:
    """A model answer below 0.1 is a fraction (0.064986 -> 6.4986). Applied once, to model output only:
    a person writing 0.05 for "DI + 0,05%" means 0.05."""
    return value * 100 if value is not None and 0 < value < FRACTION_BELOW else value


def parse_pct(v: object) -> float | None:
    """Percentage as a number: "6,4986%" -> 6.4986. Numbers pass through unchanged, so parsing twice
    gives the same value."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError("percentage cannot be a boolean")
    if isinstance(v, int | float):
        return float(v)
    text = str(v).strip().replace("%", "").replace(" ", "")
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    return float(text)


def parse_date_pt(v: object) -> date | None:
    """Date from ISO, dd/mm/yyyy or "15 de outubro de 2024". Unreadable text becomes None."""
    if v is None or isinstance(v, date):
        return v
    text = str(v).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*[ºo°]?\s+de\s+([a-zç]+)\s+de\s+(\d{4})", _plain(text))
    if m and m.group(2) in _MONTHS:
        return date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    return None
