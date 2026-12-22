import io
import json
import zipfile
from pathlib import Path

import httpx
import pymupdf
from conftest import make_filing

import b3tx.cli as cli
from b3tx.cli import main
from b3tx.extract.pipeline import extract_document
from b3tx.extract.schemas import AuctionWon, DocumentEvents, EventMention, EventType
from b3tx.llm.cache import cache_key
from b3tx.llm.client import TEMPERATURE
from b3tx.store import Store

PAGES = ["A Taesa venceu o lote 3 e o lote 7 do leilão 02/2024."]


def record_answers(cache_dir: Path, answers: dict, model: str = "qwen3-14b") -> None:
    """Run the pipeline against canned answers and save them as replay recordings."""

    def fake(name, messages, schema):
        answer = answers[name]
        key = cache_key(model, TEMPERATURE, messages, schema.model_json_schema())
        record = {"name": name, "key": key, "response": answer.model_dump(mode="json")}
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"{name.replace(':', '_')}.{key[:16]}.json").write_text(json.dumps(record), encoding="utf-8")
        return answer

    extract_document(make_filing("F1"), PAGES, fake, model)


def auction(lot: str) -> AuctionWon:
    return AuctionWon(type="auction_won", auction="02/2024", lot=lot, annual_revenue_brl=None, discount_pct=None,
                      capex_brl=None)


def test_extract_command_in_replay_mode(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    record_answers(cache_dir, {
        "classify:F1-v1": DocumentEvents(events=[EventMention(type=EventType.auction_won, quote="lote 3", page=1),
                                                 EventMention(type=EventType.auction_won, quote="lote 7", page=1)]),
        "details:F1-v1:0": auction("3"),
        "details:F1-v1:1": auction("7"),
    })
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1"), make_filing("F2")])
    st.save_pages("F1-v1", PAGES)
    st.close()
    monkeypatch.setenv("LLM_CACHE_MODE", "replay")
    monkeypatch.setenv("LLM_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["extract", "--only", "F1"]) == 0
    assert [e.details.lot for e in Store(tmp_path / "b3tx.duckdb").events()] == ["3", "7"]


def test_extract_reports_failure_and_continues(tmp_path, monkeypatch, capsys):
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1")])
    st.save_pages("F1-v1", PAGES)
    st.close()
    monkeypatch.setenv("LLM_CACHE_MODE", "replay")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "empty"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["extract"]) == 1
    assert "failed=1" in capsys.readouterr().out


def test_fetch_index_and_docs(tmp_path, monkeypatch, capsys):
    fixture = Path(__file__).parent / "fixtures" / "ipe_sample.csv"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ipe_cia_aberta_2024.csv", fixture.read_bytes())
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "fato relevante")
    pdf = doc.tobytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "dados.cvm.gov.br":
            return httpx.Response(200, content=buf.getvalue())
        if "numProtocolo=2&" in str(request.url):
            return httpx.Response(200, content=b"<html>erro</html>")
        return httpx.Response(200, content=pdf)

    monkeypatch.setattr(cli, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(cli, "DOWNLOAD_PAUSE_S", 0)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["fetch-index", "--years", "2024-2024"]) == 0
    assert main(["fetch-docs"]) == 0
    assert "downloaded=3 failed=1" in capsys.readouterr().out
    st = Store(tmp_path / "b3tx.duckdb")
    assert len(st.filings()) == 4 and [r.error for r in st.download_failures()] == ["not a PDF"]
    assert "fato relevante" in st.pages(st.filings()[0].id)[0] or any(st.pages(f.id) for f in st.filings())


def _debt_store(tmp_path):
    from conftest import debt_event
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1")])
    st.save_events([debt_event()])
    st.close()


def test_debt_review_template_keeps_existing_reviews(tmp_path, monkeypatch):
    from b3tx.spread import DebtReview, load_debt_reviews
    _debt_store(tmp_path)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    out = tmp_path / "debt_review.jsonl"
    out.write_text(DebtReview(filing_id="F1-v1", event_index=0, series_index=0, verified=True).model_dump_json() + "\n",
                   encoding="utf-8")
    assert main(["debt-review-template", "--out", str(out)]) == 0
    reviews = load_debt_reviews(out)
    assert reviews[("F1-v1", 0, 0)].verified is True and reviews[("F1-v1", 0, 0)].corrected is None
    assert reviews[("F1-v1", 0, 1)].verified is False and reviews[("F1-v1", 0, 1)].corrected.spread_pct == 5.8438
    from conftest import debt_event
    assert reviews[("F1-v1", 0, 1)].issue_number == debt_event().details.issue_number  # catches a moved event later


def test_spreads_command_writes_csv(tmp_path, monkeypatch):
    import csv
    import shutil
    _debt_store(tmp_path)
    (tmp_path / "tesouro").mkdir()
    shutil.copy(Path(__file__).parent / "fixtures" / "tesouro_sample.csv", tmp_path / "tesouro" / "PrecoTaxaTesouroDireto.csv")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    out = tmp_path / "spreads.csv"
    assert main(["spreads", "--reviews", str(tmp_path / "none.jsonl"), "--out", str(out)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert [r["indexer"] for r in rows] == ["CDI", "IPCA"] and rows[1]["verified"] == "False"


def test_fetch_treasury_downloads_once(tmp_path, monkeypatch):
    calls = []
    body = (Path(__file__).parent / "fixtures" / "tesouro_sample.csv").read_bytes()
    monkeypatch.setattr(cli, "http_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200, content=body))))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert main(["fetch-treasury"]) == 0 and main(["fetch-treasury"]) == 0
    assert len(calls) == 1 and (tmp_path / "tesouro" / "PrecoTaxaTesouroDireto.csv").read_bytes() == body


def test_gold_template_never_overwrites_a_review(tmp_path, monkeypatch):
    from b3tx.eval.gold import load_gold
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1"), make_filing("F2")])
    st.save_pages("F1-v1", PAGES)
    st.save_pages("F2-v1", PAGES)
    st.close()
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    out = tmp_path / "extraction.jsonl"
    assert main(["gold-template", "--out", str(out)]) == 0
    assert [d.filing_id for d in load_gold(out, allow_unreviewed=True)] == ["F1-v1", "F2-v1"]
    out.write_text("reviewed by hand\n", encoding="utf-8")
    assert main(["gold-template", "--out", str(out)]) == 1
    assert out.read_text(encoding="utf-8") == "reviewed by hand\n"


def test_eval_extraction_writes_report_in_replay(tmp_path, monkeypatch):
    from b3tx.eval.gold import GoldDocument, GoldEvent
    cache_dir = tmp_path / "cache"
    record_answers(cache_dir, {
        "classify:F1-v1": DocumentEvents(events=[EventMention(type=EventType.auction_won, quote="lote 3", page=1)]),
        "details:F1-v1:0": auction("3"),
    })
    st = Store(tmp_path / "b3tx.duckdb")
    st.upsert_filings([make_filing("F1")])
    st.save_pages("F1-v1", PAGES)
    st.close()
    gold = tmp_path / "gold.jsonl"
    doc = GoldDocument(filing_id="F1-v1", reviewed=True, events=[GoldEvent(type=EventType.auction_won, details=auction("3"))])
    gold.write_text(doc.model_dump_json() + "\n", encoding="utf-8")
    monkeypatch.setenv("LLM_CACHE_MODE", "replay")
    monkeypatch.setenv("LLM_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    out = tmp_path / "resultados"
    assert main(["eval-extraction", "--models", "qwen3-14b", "--schemas", "v2", "--gold", str(gold),
                 "--out-dir", str(out)]) == 0
    md = (out / "extracao.md").read_text(encoding="utf-8")
    assert "| qwen3-14b · v2 | 1.00 [1.00–1.00]" in md and "n = 1" in md
    data = json.loads((out / "extracao.json").read_text(encoding="utf-8"))
    assert data["runs"]["qwen3-14b · v2"]["summary"]["field_accuracy"]["value"] == 1.0
    assert str(tmp_path) not in md


def test_app_snapshot_command_writes_the_screen_data(tmp_path, monkeypatch, capsys):
    import shutil

    from b3tx.app.snapshot import load_app_snapshot
    _debt_store(tmp_path)
    (tmp_path / "tesouro").mkdir()
    shutil.copy(Path(__file__).parent / "fixtures" / "tesouro_sample.csv", tmp_path / "tesouro" / "PrecoTaxaTesouroDireto.csv")
    spreads = tmp_path / "spreads.csv"
    spreads.write_text("filing_id,company_key,issue_number,series_index,ref_date,ref_date_is_fallback,indexer,"
                       "debt_rate_pct,ntnb_rate_pct,spread_over_ntnb_pct,ntnb_maturity,approximated,incentivized,"
                       "verified\nF1-v1,TAESA,15,1,2024-04-16,False,IPCA,5.8438,6.1,-0.26,2035-05-15,False,True,True\n",
                       encoding="utf-8")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    out = tmp_path / "snap"
    assert main(["app-snapshot", "--spreads", str(spreads), "--out", str(out)]) == 0
    data = load_app_snapshot(out)
    assert [e.event_type for e in data.events] == ["debt_issuance"] and len(data.spreads) == 1 and data.ntnb
    assert "events=1" in capsys.readouterr().out
