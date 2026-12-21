"""Tesouro IPCA+ (NTN-B) rates from the Tesouro Transparente open data."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel

TREASURY_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv"
)
SEMIANNUAL = "Tesouro IPCA+ com Juros Semestrais"
TITLES = (SEMIANNUAL, "Tesouro IPCA+")
DEFAULT_HORIZON_YEARS = 10


class NtnbQuote(BaseModel):
    base_date: date
    maturity: date
    rate_pct: float
    title: str


def _br_date(text: str) -> date:
    return datetime.strptime(text.strip(), "%d/%m/%Y").date()


def load_ntnb(csv_path: Path) -> list[NtnbQuote]:
    quotes = []
    with open(csv_path, encoding="latin-1", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            title = row["Tipo Titulo"].strip()
            rate = row["Taxa Compra Manha"].strip()
            if title not in TITLES or not rate:
                continue
            quotes.append(NtnbQuote(
                base_date=_br_date(row["Data Base"]), maturity=_br_date(row["Data Vencimento"]),
                rate_pct=float(rate.replace(".", "").replace(",", ".")), title=title,
            ))
    return quotes


def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def nearest_ntnb(quotes: list[NtnbQuote], on: date, maturity: date | None) -> tuple[NtnbQuote, bool] | None:
    """The quote of the latest base date not after `on` whose maturity is closest to `maturity`
    (or to `on` + 10 years when the series has none, flagged as approximated)."""
    days = [x.base_date for x in quotes if x.base_date <= on]
    if not days:
        return None
    base = max(days)
    target, approximated = (maturity, False) if maturity else (_add_years(on, DEFAULT_HORIZON_YEARS), True)
    candidates = [x for x in quotes if x.base_date == base]
    best = min(candidates, key=lambda x: (abs((x.maturity - target).days), x.title != SEMIANNUAL))
    return best, approximated
