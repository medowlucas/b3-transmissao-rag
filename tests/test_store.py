from conftest import debt_event, make_filing

from b3tx.cvm.documents import DownloadResult
from b3tx.store import Store


def test_filings_roundtrip_and_upsert(tmp_path):
    st = Store(tmp_path / "t.duckdb")
    st.upsert_filings([make_filing("F1"), make_filing("F2")])
    st.upsert_filings([make_filing("F1", subject="novo")])
    fs = Store(tmp_path / "t.duckdb").filings()
    assert [f.id for f in fs] == ["F1-v1", "F2-v1"] and fs[0].subject == "novo"


def test_pages_roundtrip(tmp_path):
    st = Store(tmp_path / "t.duckdb")
    st.save_pages("F1-v1", ["um", "dois"])
    st.save_pages("F1-v1", ["um", "dois", "três"])
    assert st.pages("F1-v1") == ["um", "dois", "três"] and st.pages("nada") == []


def test_events_roundtrip(tmp_path, ev_debt, ev_auction):
    st = Store(tmp_path / "t.duckdb")
    st.save_events([ev_debt, ev_auction])
    assert Store(tmp_path / "t.duckdb").events(model="qwen3-14b") == [ev_debt, ev_auction]


def test_save_events_replaces_same_filing_model_schema(tmp_path, ev_debt):
    st = Store(tmp_path / "t.duckdb")
    st.save_events([ev_debt, debt_event(index=1)])
    st.save_events([ev_debt])
    st.save_events([debt_event(model="openai/gpt-oss-20b")])
    assert len(st.events(model="qwen3-14b")) == 1 and len(st.events()) == 2


def test_events_filtered_by_schema_version(tmp_path, ev_debt):
    st = Store(tmp_path / "t.duckdb")
    st.save_events([ev_debt, ev_debt.model_copy(update={"schema_version": "v1"})])
    assert [e.schema_version for e in st.events(schema_version="v1")] == ["v1"]


def test_download_failures(tmp_path):
    st = Store(tmp_path / "t.duckdb")
    st.save_download(DownloadResult(filing_id="F1-v1", path=tmp_path / "F1-v1.pdf", ok=True))
    st.save_download(DownloadResult(filing_id="F2-v1", path=None, ok=False, error="not a PDF"))
    assert st.download_failures() == [DownloadResult(filing_id="F2-v1", path=None, ok=False, error="not a PDF")]
    st.save_download(DownloadResult(filing_id="F2-v1", path=tmp_path / "F2-v1.pdf", ok=True))
    assert st.download_failures() == []


def test_document_with_no_events_is_marked_extracted(tmp_path, ev_debt):
    st = Store(tmp_path / "t.duckdb")
    st.save_events([ev_debt])
    st.replace_document_events("F1-v1", "qwen3-14b", "v2", [])
    assert st.events() == [] and st.extracted("qwen3-14b", "v2") == {"F1-v1"}
