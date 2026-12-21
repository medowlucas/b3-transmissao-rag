from datetime import date
from pathlib import Path

from b3tx.treasury import NtnbQuote, load_ntnb, nearest_ntnb

FIXTURE = Path(__file__).parent / "fixtures" / "tesouro_sample.csv"


def q(base, maturity, rate, title="Tesouro IPCA+ com Juros Semestrais"):
    return NtnbQuote(base_date=base, maturity=maturity, rate_pct=rate, title=title)


def test_load_keeps_only_ipca_titles_with_decimal_comma():
    quotes = load_ntnb(FIXTURE)
    assert {x.title for x in quotes} == {"Tesouro IPCA+ com Juros Semestrais", "Tesouro IPCA+"}
    assert q(date(2024, 10, 15), date(2035, 5, 15), 6.50) in quotes and len(quotes) == 3


def test_nearest_maturity_on_the_day():
    quotes = [q(date(2024, 10, 15), date(2035, 5, 15), 6.50), q(date(2024, 10, 15), date(2029, 5, 15), 6.70)]
    quote, approx = nearest_ntnb(quotes, date(2024, 10, 15), date(2034, 10, 15))
    assert quote.maturity == date(2035, 5, 15) and approx is False


def test_uses_latest_base_date_not_after_the_day():
    quotes = [q(date(2024, 10, 11), date(2035, 5, 15), 6.40), q(date(2024, 10, 16), date(2035, 5, 15), 6.90)]
    quote, _ = nearest_ntnb(quotes, date(2024, 10, 13), date(2035, 1, 1))
    assert quote.rate_pct == 6.40


def test_no_quote_before_the_day_returns_none():
    assert nearest_ntnb([q(date(2024, 10, 16), date(2035, 5, 15), 6.9)], date(2024, 10, 15), None) is None


def test_without_maturity_uses_ten_years_and_flags_approximation():
    quotes = [q(date(2024, 10, 15), date(2035, 5, 15), 6.50), q(date(2024, 10, 15), date(2029, 5, 15), 6.70)]
    quote, approx = nearest_ntnb(quotes, date(2024, 10, 15), None)
    assert quote.maturity == date(2035, 5, 15) and approx is True


def test_tie_prefers_semiannual_coupon_title():
    quotes = [q(date(2024, 10, 15), date(2035, 5, 15), 6.6, title="Tesouro IPCA+"),
              q(date(2024, 10, 15), date(2035, 5, 15), 6.5)]
    quote, _ = nearest_ntnb(quotes, date(2024, 10, 15), date(2035, 5, 15))
    assert quote.title == "Tesouro IPCA+ com Juros Semestrais"
