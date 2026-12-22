from datetime import date

import httpx
import pymupdf
import pytest

import b3tx.cvm.documents as documents
from b3tx.cvm.documents import download_document
from b3tx.cvm.index import Filing

FILING = Filing(
    protocol="021490IPE000000000000000000006-01",
    version=2,
    cvm_code="21490",
    company_key="ALUPAR",
    category="Fato Relevante",
    type="",
    subject="Emissão de debêntures",
    reference_date=date(2024, 10, 1),
    delivered=date(2024, 10, 2),
    url="https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?numProtocolo=6&numVersao=2",
)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(documents, "RETRY_WAIT_S", 0)


@pytest.fixture
def pdf_bytes() -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "hello")
    return doc.tobytes()


def mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_downloads_pdf_once(tmp_path, pdf_bytes):
    calls = []
    client = mock_client(lambda req: calls.append(req) or httpx.Response(200, content=pdf_bytes))
    r1 = download_document(FILING, tmp_path, client)
    r2 = download_document(FILING, tmp_path, client)
    assert r1.ok and r2.ok and len(calls) == 1
    assert r1.path == tmp_path / f"{FILING.id}.pdf" and r1.filing_id == FILING.id


def test_sends_project_user_agent(tmp_path, pdf_bytes):
    agents = []
    def handler(req):
        agents.append(req.headers["user-agent"])
        return httpx.Response(200, content=pdf_bytes)

    client = mock_client(handler)
    download_document(FILING, tmp_path, client)
    assert agents == ["b3-transmissao-rag"]


def test_html_error_page_is_failure_not_crash(tmp_path):
    client = mock_client(lambda req: httpx.Response(200, content=b"<html>erro</html>"))
    r = download_document(FILING, tmp_path, client)
    assert r.ok is False and "not a PDF" in r.error and not (tmp_path / f"{FILING.id}.pdf").exists()


def test_empty_body_is_failure(tmp_path):
    r = download_document(FILING, tmp_path, mock_client(lambda req: httpx.Response(200, content=b"")))
    assert r.ok is False and r.path is None


def test_retries_three_times_then_fails(tmp_path):
    calls = []
    client = mock_client(lambda req: calls.append(req) or httpx.Response(503))
    r = download_document(FILING, tmp_path, client)
    assert r.ok is False and len(calls) == 3 and "503" in r.error


def test_transient_error_then_success(tmp_path, pdf_bytes):
    responses = iter([httpx.Response(500), httpx.Response(200, content=pdf_bytes)])
    r = download_document(FILING, tmp_path, mock_client(lambda req: next(responses)))
    assert r.ok


def test_zip_body_is_failure_and_nothing_is_saved(tmp_path):
    zipped = b"PK\x03\x04" + b"\x00" * 40
    r = download_document(FILING, tmp_path, mock_client(lambda req: httpx.Response(200, content=zipped)))
    assert r.ok is False and r.error == "not a PDF" and not (tmp_path / f"{FILING.id}.pdf").exists()
