import io
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest

from b3tx.companies import COMPANIES
from b3tx.cvm.index import download_index, index_url, load_filings

FIXTURE = Path(__file__).parent.parent / "fixtures" / "ipe_sample.csv"
DUPLICATED = "021490IPE000000000000000000006-01"


@pytest.fixture
def sample_csv() -> Path:
    return FIXTURE


def test_keeps_only_target_companies_and_categories(sample_csv):
    fs = load_filings([sample_csv], COMPANIES)
    assert {f.company_key for f in fs} == {"TAESA", "ISA", "ALUPAR"}
    assert all(f.category in ("Fato Relevante", "Comunicado ao Mercado") for f in fs)
    assert not any(f.type.startswith("Apresentações a analistas") for f in fs)
    assert len(fs) == 4


def test_redelivered_filing_keeps_latest_version(sample_csv):
    fs = [f for f in load_filings([sample_csv], COMPANIES) if f.protocol == DUPLICATED]
    assert [f.version for f in fs] == [2]
    assert fs[0].delivered == date(2024, 10, 2)
    assert fs[0].id == f"{DUPLICATED}-v2"


def test_reads_latin1_accents(sample_csv):
    assert any("ç" in f.subject or "ã" in f.subject for f in load_filings([sample_csv], COMPANIES))


def test_cvm_code_compared_without_leading_zeros(tmp_path):
    text = FIXTURE.read_text(encoding="latin-1").replace(";20257;", ";020257;")
    p = tmp_path / "padded.csv"
    p.write_text(text, encoding="latin-1")
    assert "TAESA" in {f.company_key for f in load_filings([p], COMPANIES)}


def test_index_url():
    assert index_url(2024) == "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2024.zip"


def test_download_index_extracts_csv_and_reuses_it(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ipe_cia_aberta_2024.csv", FIXTURE.read_bytes())
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=buf.getvalue())

    client = httpx.Client(transport=httpx.MockTransport(handler))
    path = download_index(2024, tmp_path, client)
    assert path.name == "ipe_cia_aberta_2024.csv"
    assert len(load_filings([path], COMPANIES)) == 4
    download_index(2024, tmp_path, client)
    assert calls == [index_url(2024)]
