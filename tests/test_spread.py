from datetime import date

import pytest
from conftest import make_filing

from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import DebtIssuance, DebtSeries, EventMention, EventType
from b3tx.spread import DebtReview, debt_spreads, load_debt_reviews
from b3tx.treasury import NtnbQuote

FILINGS = {"F1": make_filing("F1", delivered=date(2024, 10, 17))}


def q(base, maturity, rate):
    return NtnbQuote(base_date=base, maturity=maturity, rate_pct=rate, title="Tesouro IPCA+ com Juros Semestrais")


QUOTES = [q(date(2024, 10, 15), date(2035, 5, 15), 6.50), q(date(2024, 10, 17), date(2035, 5, 15), 6.60)]


def ipca(spread, maturity=None):
    return DebtSeries(indexer="IPCA", spread_pct=spread, fixed_rate_pct=None, maturity=maturity, amount_brl=None,
                      incentivized=True)


def cdi(spread):
    return DebtSeries(indexer="CDI", spread_pct=spread, fixed_rate_pct=None, maturity=None, amount_brl=None,
                      incentivized=False)


def debt_event(series, bookbuilding=date(2024, 10, 15)):
    details = DebtIssuance(type="debt_issuance", issue_number=8, bookbuilding_date=bookbuilding, series=series)
    return ExtractedEvent(filing_id="F1", company_key="ALUPAR", index=0,
                          mention=EventMention(type=EventType.debt_issuance, quote="x", page=1),
                          details=details, evidence_ok=True, model="qwen3-14b", schema_version="v2")


def test_ipca_series_spread_over_ntnb():
    [p] = debt_spreads([debt_event(bookbuilding=date(2024, 10, 15), series=[ipca(6.4986, maturity=date(2034, 10, 15))])],
                       FILINGS, [q(date(2024, 10, 15), date(2035, 5, 15), 6.50), q(date(2024, 10, 15), date(2029, 5, 15), 6.70)])
    assert p.ntnb_maturity == date(2035, 5, 15) and p.spread_over_ntnb_pct == pytest.approx(-0.0014)
    assert p.ref_date == date(2024, 10, 15) and p.ref_date_is_fallback is False and p.approximated is False
    assert (p.company_key, p.issue_number, p.series_index, p.verified) == ("ALUPAR", 8, 0, False)


def test_cdi_series_has_no_ntnb_spread():
    [p] = debt_spreads([debt_event(series=[cdi(0.63)])], FILINGS, QUOTES)
    assert p.indexer == "CDI" and p.spread_over_ntnb_pct is None and p.debt_rate_pct == 0.63


def test_missing_bookbuilding_date_uses_delivery_date_and_flags_it():
    [p] = debt_spreads([debt_event(series=[ipca(6.5)], bookbuilding=None)], FILINGS, QUOTES)
    assert p.ref_date == date(2024, 10, 17) and p.ref_date_is_fallback is True and p.ntnb_rate_pct == 6.60


def test_no_quote_before_the_day_leaves_ntnb_empty():
    [p] = debt_spreads([debt_event(series=[ipca(6.5)], bookbuilding=date(2020, 1, 1))], FILINGS, QUOTES)
    assert p.ntnb_rate_pct is None and p.spread_over_ntnb_pct is None


def test_without_series_maturity_flags_approximation():
    [p] = debt_spreads([debt_event(series=[ipca(6.5)])], FILINGS, QUOTES)
    assert p.approximated is True and p.spread_over_ntnb_pct == pytest.approx(0.0)


def test_series_without_rate_is_skipped():
    assert debt_spreads([debt_event(series=[ipca(None)])], FILINGS, QUOTES) == []


def test_review_correction_replaces_extracted_series_and_marks_verified():
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=True,
                        corrected=ipca(6.50, maturity=date(2034, 10, 15)))
    [p] = debt_spreads([debt_event(series=[ipca(9.99)])], FILINGS, QUOTES, {("F1", 0, 0): review})
    assert p.debt_rate_pct == 6.50 and p.verified is True


def test_load_debt_reviews(tmp_path):
    review = DebtReview(filing_id="F1", event_index=0, series_index=1, verified=True, corrected=None)
    path = tmp_path / "debt_review.jsonl"
    path.write_text(review.model_dump_json() + "\n\n", encoding="utf-8")
    assert load_debt_reviews(path) == {("F1", 0, 1): review}
    assert load_debt_reviews(tmp_path / "missing.jsonl") == {}


def test_series_without_indexer_is_skipped():
    # a rate with no indexer cannot go on the chart: CDI + 0,6 and IPCA + 0,6 mean different things
    unknown = DebtSeries(indexer=None, spread_pct=0.6, fixed_rate_pct=None, maturity=None, amount_brl=None,
                         incentivized=False)
    assert debt_spreads([debt_event(series=[unknown])], FILINGS, QUOTES) == []


def test_a_review_that_points_to_no_debt_series_is_an_error():
    # reviews are keyed by position: if a new extraction moved the events, a review must not land on another series
    review = DebtReview(filing_id="F1", event_index=3, series_index=0, verified=True, corrected=ipca(9.9))
    with pytest.raises(ValueError, match="F1.*3.*0"):
        debt_spreads([debt_event([ipca(6.4986)])], FILINGS, QUOTES, {("F1", 3, 0): review})


def test_a_review_made_for_another_issue_is_an_error():
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=True, corrected=ipca(9.9),
                        issue_number=15)
    with pytest.raises(ValueError, match="15.*8"):
        debt_spreads([debt_event([ipca(6.4986)])], FILINGS, QUOTES, {("F1", 0, 0): review})


def test_a_review_without_issue_number_still_applies():
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=True, corrected=ipca(7.0))
    [p] = debt_spreads([debt_event([ipca(6.4986)])], FILINGS, QUOTES, {("F1", 0, 0): review})
    assert p.debt_rate_pct == 7.0
