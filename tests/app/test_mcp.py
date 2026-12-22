import asyncio
from datetime import date

from conftest import make_chunk

from b3tx.app.mcp_server import create_server, debt_spread, list_events, search_documents
from b3tx.app.snapshot import AppData, NtnbPoint, TimelineEvent
from b3tx.rag.lexical import BM25Index
from b3tx.spread import SpreadPoint

CHUNKS = [make_chunk("D:p1:0", "Taesa venceu o lote 3 do leilão com deságio de 47,94%", filing_id="D",
                     delivered=date(2024, 9, 27)),
          make_chunk("E:p1:0", "Alupar: emissão de debêntures em IPCA + 6,47%", company="ALUPAR", filing_id="E",
                     delivered=date(2021, 3, 1))]


def _event(fid, company, day, kind):
    return TimelineEvent(filing_id=fid, company_key=company, delivered=day, event_type=kind, summary="s", quote="q",
                         page=1, url=f"http://cvm/{fid}", subject="Assunto", details={"lot": "3"})


def _spread(fid, company, day, spread):
    return SpreadPoint(filing_id=fid, company_key=company, issue_number=20, series_index=0, ref_date=day,
                       ref_date_is_fallback=False, indexer="IPCA", debt_rate_pct=6.47, ntnb_rate_pct=6.97,
                       spread_over_ntnb_pct=spread, ntnb_maturity=date(2035, 5, 15), approximated=True,
                       incentivized=True, verified=True)


DATA = AppData(events=[_event("D", "TAESA", date(2024, 9, 27), "auction_won"),
                       _event("E", "ALUPAR", date(2021, 3, 1), "debt_issuance")],
               ntnb=[NtnbPoint(month=date(2024, 9, 1), rate_pct=6.5, maturity=date(2035, 5, 15))],
               spreads=[_spread("D", "TAESA", date(2024, 9, 27), -0.5), _spread("E", "ALUPAR", date(2021, 3, 1), None)])


def test_search_documents_cites_document_and_page_and_filters():
    index, by_id = BM25Index(CHUNKS), {c.id: c for c in CHUNKS}
    [hit] = search_documents(index, by_id, "deságio do leilão", company="TAESA", k=1)
    assert hit["company"] == "Taesa" and hit["page"] == 1 and hit["url"] == "http://cvm/D:p1:0" and "47,94%" in hit["text"]
    assert search_documents(index, by_id, "deságio do leilão", start_year=2025) == []


def test_list_events_filters_by_company_type_and_years():
    assert [e["filing_id"] for e in list_events(DATA, company="ALUPAR")] == ["E"]
    assert [e["filing_id"] for e in list_events(DATA, event_type="auction_won", start_year=2024)] == ["D"]
    assert list_events(DATA, start_year=2025) == []


def test_debt_spread_returns_ipca_series_with_a_spread_and_its_flags():
    [s] = debt_spread(DATA)
    assert s["company"] == "Taesa" and s["spread_over_ntnb_pct"] == -0.5 and s["approximated"] is True
    assert debt_spread(DATA, company="ALUPAR") == []


def test_server_registers_the_three_tools():
    server = create_server(DATA, CHUNKS)
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"search_documents", "list_events", "debt_spread"}


def test_search_rejects_years_out_of_range():
    import pytest

    index, by_id = BM25Index(CHUNKS), {c.id: c for c in CHUNKS}
    with pytest.raises(ValueError, match="ano"):
        search_documents(index, by_id, "leilão", start_year=-5)


def test_company_is_accepted_in_any_case_or_by_its_name():
    index, by_id = BM25Index(CHUNKS), {c.id: c for c in CHUNKS}
    for name in ("taesa", "Taesa", " TAESA "):
        assert [e["filing_id"] for e in list_events(DATA, company=name)] == ["D"], name
        assert len(search_documents(index, by_id, "deságio do leilão", company=name)) == 1, name
    assert [s["filing_id"] for s in debt_spread(DATA, company="taesa")] == ["D"]
    assert list_events(DATA, company="ISA Energia") == list_events(DATA, company="cteep") == []


def test_unknown_company_or_event_type_says_so_instead_of_an_empty_list():
    import pytest

    index, by_id = BM25Index(CHUNKS), {c.id: c for c in CHUNKS}
    with pytest.raises(ValueError, match="empresa desconhecida.*TAESA, ISA ou ALUPAR"):
        list_events(DATA, company="Eletrobras")
    with pytest.raises(ValueError, match="empresa desconhecida"):
        search_documents(index, by_id, "leilão", company="Eletrobras")
    with pytest.raises(ValueError, match="empresa desconhecida"):
        debt_spread(DATA, company="Eletrobras")
    with pytest.raises(ValueError, match="tipo de evento desconhecido.*auction_won"):
        list_events(DATA, event_type="leilao")
