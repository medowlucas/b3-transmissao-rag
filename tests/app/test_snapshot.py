from datetime import date

from conftest import auction_event, debt_event, make_filing

from b3tx.app.snapshot import (
    AppData,
    load_app_snapshot,
    ntnb_monthly,
    read_spreads,
    timeline_events,
    write_app_snapshot,
)
from b3tx.spread import SpreadPoint
from b3tx.treasury import SEMIANNUAL, NtnbQuote


def _filings():
    return {"F1-v1": make_filing("F1", subject="Emissão <15ª>", delivered=date(2024, 4, 16)),
            "F2-v1": make_filing("F2", subject="Leilão", delivered=date(2024, 3, 1))}


def test_events_come_from_the_reference_model_only_in_date_order():
    events = [debt_event(), debt_event(model="openai/gpt-oss-20b"), auction_event()]
    out = timeline_events(events, _filings(), model="qwen3-14b")
    assert [(e.filing_id, e.event_type) for e in out] == [("F2-v1", "auction_won"), ("F1-v1", "debt_issuance")]
    first = out[0]
    assert first.delivered == date(2024, 3, 1) and first.url == "http://cvm/F2" and first.subject == "Leilão"
    assert first.quote == "lote 3" and first.page == 1 and first.details["discount_pct"] == 53.45


def _q(base, maturity, rate, title=SEMIANNUAL):
    return NtnbQuote(base_date=base, maturity=maturity, rate_pct=rate, title=title)


def test_ntnb_monthly_uses_the_semiannual_bond_nearest_ten_years():
    quotes = [_q(date(2024, 1, 2), date(2035, 5, 15), 5.8), _q(date(2024, 1, 3), date(2035, 5, 15), 6.0),
              _q(date(2024, 1, 2), date(2045, 5, 15), 6.5), _q(date(2024, 1, 2), date(2029, 5, 15), 5.0),
              _q(date(2024, 1, 2), date(2034, 1, 1), 1.0, title="Tesouro IPCA+")]
    [p] = ntnb_monthly(quotes)
    assert p.month == date(2024, 1, 1) and p.maturity == date(2035, 5, 15) and abs(p.rate_pct - 5.9) < 1e-9


def _spread():
    return SpreadPoint(filing_id="F1-v1", company_key="TAESA", issue_number=None, series_index=0,
                       ref_date=date(2024, 4, 16), ref_date_is_fallback=True, indexer="IPCA", debt_rate_pct=5.8438,
                       ntnb_rate_pct=None, spread_over_ntnb_pct=None, ntnb_maturity=None, approximated=False,
                       incentivized=None, verified=True)


def test_snapshot_round_trips_and_is_byte_identical(tmp_path):
    data = AppData(events=timeline_events([debt_event(), auction_event()], _filings(), "qwen3-14b"),
                   ntnb=ntnb_monthly([_q(date(2024, 1, 2), date(2035, 5, 15), 5.8)]), spreads=[_spread()])
    write_app_snapshot(tmp_path / "a", data)
    write_app_snapshot(tmp_path / "b", data)
    for name in ("events.jsonl.gz", "ntnb-monthly.csv", "spreads.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    assert load_app_snapshot(tmp_path / "a") == data


def test_read_spreads_turns_empty_cells_into_none(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("filing_id,company_key,issue_number,series_index,ref_date,ref_date_is_fallback,indexer,debt_rate_pct,"
                 "ntnb_rate_pct,spread_over_ntnb_pct,ntnb_maturity,approximated,incentivized,verified\n"
                 "F1-v1,TAESA,,0,2024-04-16,True,IPCA,5.8438,,,,False,,True\n", encoding="utf-8")
    assert read_spreads(p) == [_spread()]


def test_the_committed_snapshot_loads():
    # a fresh clone (and CI) reads the screen data straight from snapshot/
    from b3tx.rag.chunks import SNAPSHOT_DIR

    data = load_app_snapshot(SNAPSHOT_DIR)
    assert len(data.events) > 500 and len(data.ntnb) > 90
    assert sum(1 for s in data.spreads if s.indexer == "IPCA" and s.spread_over_ntnb_pct is not None) >= 30
