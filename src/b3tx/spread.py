"""Debt cost of each extracted series and, for IPCA series, its spread over the nearest NTN-B."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import DebtIssuance, DebtSeries
from b3tx.treasury import NtnbQuote, nearest_ntnb

ReviewKey = tuple[str, int, int]


class DebtReview(BaseModel):
    """Hand check of one extracted series. Once `verified`, `corrected` replaces what the model
    extracted; `exclude` drops the series (a repeat of an issue already counted, or a ceiling rate)."""

    filing_id: str
    event_index: int
    series_index: int
    # The issue the review was made for: the key is a position, and a new extraction can move the events.
    issue_number: int | None = None
    verified: bool
    corrected: DebtSeries | None = None
    exclude: bool = False


class SpreadPoint(BaseModel):
    filing_id: str
    company_key: str
    issue_number: int | None
    series_index: int
    ref_date: date
    ref_date_is_fallback: bool
    indexer: str
    # Read it with `indexer`: the spread over IPCA or over CDI, or the whole rate of a fixed-rate series.
    debt_rate_pct: float = Field(description="IPCA: spread over IPCA; CDI: spread over CDI; fixed: the whole rate")
    ntnb_rate_pct: float | None
    spread_over_ntnb_pct: float | None
    ntnb_maturity: date | None
    approximated: bool
    incentivized: bool | None
    verified: bool


def load_debt_reviews(path: Path) -> dict[ReviewKey, DebtReview]:
    if not path.exists():
        return {}
    reviews = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = DebtReview.model_validate(json.loads(line))
            reviews[(r.filing_id, r.event_index, r.series_index)] = r
    return reviews


def _rate(s: DebtSeries) -> float | None:
    return s.fixed_rate_pct if s.indexer == "fixed" else s.spread_pct


def debt_spreads(
    events: list[ExtractedEvent],
    filings: dict[str, Filing],
    quotes: list[NtnbQuote],
    reviews: dict[ReviewKey, DebtReview] | None = None,
) -> list[SpreadPoint]:
    reviews = reviews or {}
    used: set[ReviewKey] = set()
    points = []
    for ev in events:
        if not isinstance(ev.details, DebtIssuance):
            continue
        filing = filings[ev.filing_id]
        ref_date = ev.details.bookbuilding_date or filing.delivered
        for i, extracted in enumerate(ev.details.series):
            review = reviews.get((ev.filing_id, ev.index, i))
            if review is not None:
                used.add((ev.filing_id, ev.index, i))
                if review.issue_number is not None and review.issue_number != ev.details.issue_number:
                    raise ValueError(f"a revisão de {ev.filing_id}, evento {ev.index}, série {i} é da "
                                     f"{review.issue_number}ª emissão, e o evento extraído ali é da "
                                     f"{ev.details.issue_number}ª: a extração mudou, refaça o modelo de revisão")
            verified = bool(review and review.verified)
            if verified and review.exclude:
                continue
            series = review.corrected if verified and review.corrected else extracted
            rate = _rate(series)
            if rate is None or series.indexer is None:
                continue
            ntnb = nearest_ntnb(quotes, ref_date, series.maturity) if series.indexer == "IPCA" else None
            quote, approximated = ntnb if ntnb else (None, False)
            points.append(SpreadPoint(
                filing_id=ev.filing_id, company_key=ev.company_key, issue_number=ev.details.issue_number,
                series_index=i, ref_date=ref_date, ref_date_is_fallback=ev.details.bookbuilding_date is None,
                indexer=series.indexer, debt_rate_pct=rate,
                ntnb_rate_pct=quote.rate_pct if quote else None,
                spread_over_ntnb_pct=round(rate - quote.rate_pct, 6) if quote else None,
                ntnb_maturity=quote.maturity if quote else None, approximated=approximated,
                incentivized=series.incentivized, verified=verified,
            ))
    stray = sorted(set(reviews) - used)
    if stray:
        where = "; ".join(f"{f}, evento {e}, série {s}" for f, e, s in stray[:5])
        raise ValueError(f"{len(stray)} revisões da dívida não apontam para uma série extraída ({where}): "
                         "a extração mudou ou é de outro modelo")
    return points
