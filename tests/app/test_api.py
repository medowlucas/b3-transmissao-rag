from datetime import date

from fastapi.testclient import TestClient

from b3tx.app.api import create_app
from b3tx.app.snapshot import AppData, NtnbPoint, TimelineEvent
from b3tx.spread import SpreadPoint


def _event(fid, company, day, summary="Venceu o lote 3"):
    return TimelineEvent(filing_id=fid, company_key=company, delivered=day, event_type="auction_won", summary=summary,
                         quote="lote 3", page=1, url=f"http://cvm/{fid}", subject="Leilão", details={})


def _spread(fid, company, day, spread=-0.5, indexer="IPCA"):
    return SpreadPoint(filing_id=fid, company_key=company, issue_number=20, series_index=0, ref_date=day,
                       ref_date_is_fallback=False, indexer=indexer, debt_rate_pct=6.47, ntnb_rate_pct=6.97,
                       spread_over_ntnb_pct=spread, ntnb_maturity=date(2035, 5, 15), approximated=False,
                       incentivized=True, verified=True)


DATA = AppData(
    events=[_event("A", "TAESA", date(2020, 5, 1)), _event("B", "ALUPAR", date(2025, 2, 1), summary="<script>x</script>")],
    ntnb=[NtnbPoint(month=date(2018, 12, 1), rate_pct=4.5, maturity=date(2028, 8, 15)),
          NtnbPoint(month=date(2020, 5, 1), rate_pct=3.9, maturity=date(2030, 8, 15))],
    spreads=[_spread("A", "TAESA", date(2020, 5, 1)), _spread("C", "ISA", date(2025, 3, 1)),
             _spread("D", "ISA", date(2025, 3, 1), indexer="CDI"), _spread("E", "TAESA", date(2021, 1, 1), spread=None)],
)


def _client():
    return TestClient(create_app(DATA, asker=None, demo_questions=[{"id": "d1", "question": "Qual a RAP?"}]))


def test_timeline_filters_by_company_and_years():
    r = _client().get("/api/timeline", params={"company": "TAESA", "start": 2019, "end": 2021})
    assert r.status_code == 200
    body = r.json()
    assert [e["filing_id"] for e in body["events"]] == ["A"]
    assert [s["filing_id"] for s in body["spreads"]] == ["A"]  # IPCA with a spread only
    assert body["spreads"][0]["url"] == "http://cvm/A" and body["spreads"][0]["subject"] == "Leilão"
    assert [n["month"] for n in body["ntnb"]] == ["2020-05-01"]


def test_timeline_without_company_is_all_companies():
    body = _client().get("/api/timeline").json()
    assert {s["filing_id"] for s in body["spreads"]} == {"A", "C"} and len(body["events"]) == 2


def test_timeline_empty_period_returns_empty_lists():
    body = _client().get("/api/timeline", params={"company": "ALUPAR", "start": 2019, "end": 2019}).json()
    assert body == {"ntnb": [], "spreads": [], "events": []}


def test_unknown_company_or_inverted_years_is_400():
    c = _client()
    assert c.get("/api/timeline", params={"company": "SABESP"}).status_code == 400
    assert c.get("/api/timeline", params={"start": 2025, "end": 2020}).status_code == 400


def test_document_text_is_returned_as_plain_json_strings():
    body = _client().get("/api/timeline", params={"company": "ALUPAR"}).json()
    assert body["events"][0]["summary"] == "<script>x</script>"


def test_demo_questions_are_listed():
    assert _client().get("/api/demo-questions").json() == [{"id": "d1", "question": "Qual a RAP?"}]


def test_ask_without_an_asker_is_503():
    r = _client().post("/api/ask", json={"question": "Qual a RAP?"})
    assert r.status_code == 503 and "modelo" in r.json()["detail"]


def test_links_that_are_not_http_never_reach_the_page():
    bad = _event("X", "TAESA", date(2020, 6, 1)).model_copy(update={"url": "javascript:alert(1)"})
    data = AppData(events=[bad], ntnb=[], spreads=[_spread("X", "TAESA", date(2020, 6, 1))])
    body = TestClient(create_app(data, asker=None, demo_questions=[])).get("/api/timeline").json()
    assert body["events"][0]["url"] is None and body["spreads"][0]["url"] is None


def test_https_links_pass_unchanged():
    good = _event("Y", "TAESA", date(2020, 6, 1)).model_copy(update={"url": "https://www.rad.cvm.gov.br/x"})
    body = TestClient(create_app(AppData(events=[good], ntnb=[], spreads=[]), None, [])).get("/api/timeline").json()
    assert body["events"][0]["url"] == "https://www.rad.cvm.gov.br/x"
