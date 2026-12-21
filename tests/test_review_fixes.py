"""Reproductions of the final review's findings, one test per finding."""

import json
from datetime import date

import httpx
import pytest
from conftest import make_filing

from b3tx.eval.gold import GoldDocument, GoldEvent
from b3tx.eval.scoring import same_value, score_document
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import DebtIssuance, DebtSeries, DocumentEvents, EventMention, EventType, GenericEvent
from b3tx.llm.cache import LLMCache
from b3tx.spread import DebtReview, debt_spreads
from b3tx.store import Store
from b3tx.treasury import NtnbQuote, load_ntnb, nearest_ntnb


# 1. latency must come from the live call, also when a recording is reused
def test_recorded_latency_is_reported_on_reuse(tmp_path):
    from b3tx.config import Settings
    from b3tx.eval.run_extraction import run_extraction_eval
    from b3tx.llm.client import LangChainLLM

    settings = Settings(lmstudio_url="http://127.0.0.1:9/v1", model="m", llm_cache_mode="replay",
                        llm_cache_dir=tmp_path, data_dir=tmp_path, langfuse_enabled=False)
    llm = LangChainLLM(settings, "m")
    answers = {"classify": DocumentEvents(events=[]).model_dump(mode="json")}

    def fake_live(name, key, call):
        return answers["classify"]

    recorder = LLMCache(tmp_path, "record")
    from b3tx.extract.prompts import CLASSIFY_SYSTEM, document_text
    from b3tx.llm.cache import cache_key
    from b3tx.llm.client import TEMPERATURE
    messages = [{"role": "system", "content": CLASSIFY_SYSTEM}, {"role": "user", "content": document_text(["x"], 14000)}]
    key = cache_key("m", TEMPERATURE, messages, DocumentEvents.model_json_schema())
    recorder.get_or_call("classify:F1-v1", key, lambda: answers["classify"])
    path = recorder.path_for("classify:F1-v1", key)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["elapsed_s"] = 7.5
    path.write_text(json.dumps(record), encoding="utf-8")

    class Pages:
        def pages(self, fid):
            return ["x"]

        def replace_document_events(self, *a):
            pass

    gold = [GoldDocument(filing_id="F1-v1", reviewed=True, events=[])]
    [run] = run_extraction_eval(Pages(), gold, {"F1-v1": make_filing("F1")}, lambda m: llm, ["m"], ["v2"])
    assert run.latency_s == pytest.approx(7.5)


def test_cache_records_elapsed_seconds(tmp_path):
    cache = LLMCache(tmp_path, "record")
    cache.get_or_call("n", "k" * 64, lambda: {"x": 1})
    assert cache.last_elapsed_s is not None
    record = json.loads(cache.path_for("n", "k" * 64).read_text(encoding="utf-8"))
    assert record["elapsed_s"] >= 0


# 2. a newer version replaces the older one in the store
def test_newer_version_replaces_older_in_store(tmp_path):
    st = Store(tmp_path / "t.duckdb")
    st.upsert_filings([make_filing("P1")])
    st.upsert_filings([make_filing("P1").model_copy(update={"version": 2})])
    st.upsert_filings([make_filing("P1")])
    assert [f.id for f in st.filings()] == ["P1-v2"]


def test_current_year_index_is_downloaded_again(tmp_path):
    import io
    import zipfile

    from b3tx.cvm.index import download_index
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ipe_cia_aberta_2026.csv", "a;b\n")
    calls = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200, content=buf.getvalue())))
    download_index(2026, tmp_path, client)
    download_index(2026, tmp_path, client, refresh=True)
    assert len(calls) == 2


# 3. a corrupt PDF is a recorded failure, and is retried on the next run
def test_corrupt_pdf_is_failure_and_retried(tmp_path, monkeypatch, capsys):
    import pymupdf

    import b3tx.cli as cli
    from b3tx.cli import main
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1")])
    st.close()
    good = pymupdf.open()
    good.new_page().insert_text((72, 72), "ok")
    bodies = iter([b"%PDF-1.4 truncated garbage", good.tobytes()])
    monkeypatch.setattr(cli, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=next(bodies)))))
    monkeypatch.setattr(cli, "DOWNLOAD_PAUSE_S", 0)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["fetch-docs"]) == 0
    assert "downloaded=0 failed=1" in capsys.readouterr().out
    assert main(["fetch-docs"]) == 0
    assert "downloaded=1 failed=0" in capsys.readouterr().out
    assert Store(tmp_path / "b3tx.duckdb").pages("F1-v1")


# 4. filled fields of an extra (unpaired) v2 event count as invented
def test_extra_event_fields_count_as_invented():
    gold = GoldDocument(filing_id="F1-v1", reviewed=True, events=[
        GoldEvent(type=EventType.dividend_policy, details=GenericEvent(type="dividend_policy", event_date=None, summary="x"))])
    debt = DebtIssuance(type="debt_issuance", issue_number=None, bookbuilding_date=None, series=[
        DebtSeries(indexer="IPCA", spread_pct=6.5, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=None)])
    preds = [
        ExtractedEvent(filing_id="F1-v1", company_key="T", index=0, mention=EventMention(type=EventType.dividend_policy, quote="", page=1),
                       details=GenericEvent(type="dividend_policy", event_date=None, summary="x"), evidence_ok=True, model="m", schema_version="v2"),
        ExtractedEvent(filing_id="F1-v1", company_key="T", index=1, mention=EventMention(type=EventType.debt_issuance, quote="", page=1),
                       details=debt, evidence_ok=True, model="m", schema_version="v2"),
    ]
    s = score_document(preds, gold)
    assert s.invented_fields == 2 and s.predicted_fields == 2 and s.fields_total == 0


# 5. text fields need the same numbers on both sides
@pytest.mark.parametrize("pred,gold,expected", [
    ("Lote", "Lote 3", False), ("2024", "02/2024", False), ("1", "Lote 1, 2 e 3", False),
    ("Lote 3", "3", True), ("Leilão de Transmissão nº 02/2024", "02/2024", True), ("2/2024", "02/2024", True),
])
def test_text_match_requires_same_numbers(pred, gold, expected):
    assert same_value(pred, gold) is expected


# 6. gold event type must agree with its details
def test_gold_event_type_must_match_details():
    with pytest.raises(ValueError):
        GoldEvent(type="debt_issuance", details={"type": "other", "event_date": None, "summary": "x"})


# 7. far-off NTN-B maturity is flagged; zero rates are skipped
def test_far_ntnb_maturity_is_flagged():
    quotes = [NtnbQuote(base_date=date(2024, 10, 15), maturity=date(2035, 5, 15), rate_pct=6.5, title="Tesouro IPCA+")]
    _, approx = nearest_ntnb(quotes, date(2024, 10, 15), date(2049, 6, 15))
    assert approx is True


def test_zero_rate_quotes_are_skipped(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"
                 "Tesouro IPCA+;15/05/2035;15/10/2024;0,00;6,62;0;0;0\n", encoding="latin-1")
    assert load_ntnb(p) == []


# 8. a reviewed series can be excluded (duplicate or ceiling rate); unverified corrections are ignored
def _debt_event(rate):
    details = DebtIssuance(type="debt_issuance", issue_number=8, bookbuilding_date=date(2024, 10, 15), series=[
        DebtSeries(indexer="IPCA", spread_pct=rate, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=None)])
    return ExtractedEvent(filing_id="F1", company_key="A", index=0, mention=EventMention(type=EventType.debt_issuance, quote="", page=1),
                          details=details, evidence_ok=True, model="m", schema_version="v2")


QUOTES = [NtnbQuote(base_date=date(2024, 10, 15), maturity=date(2034, 10, 15), rate_pct=6.5, title="Tesouro IPCA+")]


def test_excluded_series_is_dropped():
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=True, exclude=True)
    assert debt_spreads([_debt_event(6.5)], {"F1": make_filing("F1")}, QUOTES, {("F1", 0, 0): review}) == []


def test_unverified_correction_is_ignored():
    stale = DebtSeries(indexer="IPCA", spread_pct=9.0, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=None)
    review = DebtReview(filing_id="F1", event_index=0, series_index=0, verified=False, corrected=stale)
    [p] = debt_spreads([_debt_event(6.6)], {"F1": make_filing("F1")}, QUOTES, {("F1", 0, 0): review})
    assert p.debt_rate_pct == 6.6 and p.verified is False


def test_details_prompt_mentions_ceiling_rate():
    from b3tx.extract.prompts import DETAILS_SYSTEM
    assert "teto" in DETAILS_SYSTEM


# re-graded: fraction rule only on live model output, schema parsing is idempotent
def test_schema_keeps_small_percentages_as_written():
    s = DebtSeries(indexer="CDI", spread_pct=0.05, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=None)
    assert DebtSeries.model_validate(s.model_dump(mode="json")).spread_pct == 0.05


def test_pipeline_converts_fraction_from_model():
    from b3tx.extract.pipeline import extract_document

    def llm(name, messages, schema):
        if name.startswith("classify"):
            return DocumentEvents(events=[EventMention(type=EventType.debt_issuance, quote="IPCA", page=1)])
        return DebtIssuance(type="debt_issuance", issue_number=None, bookbuilding_date=None, series=[
            DebtSeries(indexer="IPCA", spread_pct=0.064986, fixed_rate_pct=None, maturity=None, amount_brl=None, incentivized=None)])

    [ev] = extract_document(make_filing("F1"), ["IPCA"], llm, "m")
    assert ev.details.series[0].spread_pct == pytest.approx(6.4986)


# re-graded: unreadable recording is re-called in record mode
def test_corrupt_recording_is_recalled_in_record_mode(tmp_path):
    cache = LLMCache(tmp_path, "record")
    cache.path_for("n", "k" * 64).write_text('{"name": "n", "key": "kkk', encoding="utf-8")
    assert cache.get_or_call("n", "k" * 64, lambda: {"x": 2}) == {"x": 2}
    assert LLMCache(tmp_path, "replay").get_or_call("n", "k" * 64, lambda: pytest.fail("called")) == {"x": 2}
