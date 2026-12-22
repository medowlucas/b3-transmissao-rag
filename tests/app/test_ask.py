import httpx
import pytest
from conftest import make_chunk
from fastapi.testclient import TestClient

from b3tx.app.api import create_app
from b3tx.app.ask import AskRequest, DocumentsAsker, ModelOffline, call_name_for
from b3tx.app.snapshot import AppData
from b3tx.llm.cache import CacheMiss
from b3tx.rag.answer import AnswerOut
from b3tx.rag.lexical import BM25Index

CHUNKS = [make_chunk("D:p1:0", "Taesa venceu o lote 3 do leilão com deságio de 47,94%", filing_id="D"),
          make_chunk("E:p1:0", "emissão de debêntures em IPCA + 6,47%", filing_id="E")]


class _Model:
    model = "qwen3-14b"

    def __init__(self, raises=None):
        self.raises, self.names = raises, []

    def __call__(self, name, messages, schema):
        self.names.append(name)
        if self.raises:
            raise self.raises
        return AnswerOut(found=True, answer="Deságio de 47,94% [1].", citations=[1])


class _MissingVectors:
    name = "hybrid:fake"

    def search(self, query, k, flt=None):
        raise CacheMiss("no recorded embedding")


def _asker(llm, retriever=None):
    bm25 = BM25Index(CHUNKS)
    return DocumentsAsker(CHUNKS, retriever or bm25, bm25, llm)


def test_recorded_question_answers_with_sources():
    llm = _Model()
    r = _asker(llm).ask(AskRequest(question="deságio do leilão"))
    assert r.mode == "answer" and r.answer == "Deságio de 47,94% [1]." and r.notice is None
    assert r.sources[0].n == 1 and r.sources[0].company == "Taesa" and "47,94%" in r.sources[0].text
    assert llm.names == [call_name_for("deságio do leilão")]


def test_unrecorded_question_returns_bm25_sources_and_notice_without_calling_a_model():
    llm = _Model(raises=AssertionError("the model must not be called"))
    r = _asker(llm, _MissingVectors()).ask(AskRequest(question="deságio do leilão"))
    assert r.mode == "search_only" and r.answer is None and llm.names == []
    assert "LM Studio" in r.notice and r.sources[0].text.startswith("Taesa venceu")


def test_unrecorded_answer_falls_back_to_the_sources_found():
    r = _asker(_Model(raises=CacheMiss("no recording"))).ask(AskRequest(question="deságio do leilão"))
    assert r.mode == "search_only" and r.sources and "LM Studio" in r.notice


def test_model_offline_raises_and_the_api_says_503_in_portuguese():
    asker = _asker(_Model(raises=httpx.ConnectError("refused")))
    with pytest.raises(ModelOffline):
        asker.ask(AskRequest(question="deságio do leilão"))
    app = create_app(AppData(events=[], ntnb=[], spreads=[]), asker, [])
    r = TestClient(app).post("/api/ask", json={"question": "deságio do leilão"})
    assert r.status_code == 503 and "LM Studio" in r.json()["detail"]


def test_call_name_is_stable_and_safe():
    assert call_name_for("Qual a RAP?") == call_name_for("Qual a RAP?") != call_name_for("Qual a RAP")
    assert call_name_for("x").startswith("ask_")


def test_demo_questions_are_all_recorded(monkeypatch):
    # the GIF and a fresh clone depend on this: every ready-made question replays without LM Studio
    import json

    from b3tx.app.main import DEMO_QUESTIONS_PATH, build_asker
    from b3tx.config import load_settings

    monkeypatch.setenv("LLM_CACHE_MODE", "replay")
    asker = build_asker(load_settings())
    questions = json.loads(DEMO_QUESTIONS_PATH.read_text(encoding="utf-8"))
    assert len(questions) >= 8
    for q in questions:
        r = asker.ask(AskRequest(question=q["question"]))
        assert r.mode == "answer", q["id"]


def test_out_of_range_years_are_422_not_500():
    app = create_app(AppData(events=[], ntnb=[], spreads=[]), _asker(_Model()), [])
    c = TestClient(app)
    for body in ({"start": -5}, {"start": 10000}, {"end": 99999}, {"start": 0}):
        assert c.post("/api/ask", json={"question": "taxa", **body}).status_code == 422, body
    assert c.get("/api/timeline", params={"start": 99999}).status_code == 422


def test_model_not_loaded_is_503_not_500():
    import openai

    response = httpx.Response(400, request=httpx.Request("POST", "http://127.0.0.1:1234/v1/chat/completions"))
    error = openai.BadRequestError("No models loaded", response=response, body=None)
    app = create_app(AppData(events=[], ntnb=[], spreads=[]), _asker(_Model(raises=error)), [])
    r = TestClient(app).post("/api/ask", json={"question": "deságio do leilão"})
    assert r.status_code == 503 and "LM Studio" in r.json()["detail"]


def test_blank_question_is_422_not_a_search():
    app = create_app(AppData(events=[], ntnb=[], spreads=[]), _asker(_Model()), [])
    assert TestClient(app).post("/api/ask", json={"question": "   "}).status_code == 422


class _CitesTooFar(_Model):
    def __call__(self, name, messages, schema):
        return AnswerOut(found=True, answer="Deságio de 47,94% [1] e lote 3 [7].", citations=[1, 7])


def test_screen_drops_a_citation_the_answer_discarded():
    r = _asker(_CitesTooFar()).ask(AskRequest(question="deságio do leilão"))
    assert r.answer == "Deságio de 47,94% [1] e lote 3." and [s.n for s in r.sources] == [1]


def test_malformed_model_answer_is_502_in_portuguese_not_500():
    from pydantic import ValidationError

    try:
        AnswerOut.model_validate({"found": True})
    except ValidationError as e:
        broken = e
    app = create_app(AppData(events=[], ntnb=[], spreads=[]), _asker(_Model(raises=broken)), [])
    r = TestClient(app).post("/api/ask", json={"question": "deságio do leilão"})
    assert r.status_code == 502 and "modelo" in r.json()["detail"]


class _CountingRetriever:
    name = "counting"

    def __init__(self):
        import threading

        self.lock, self.now, self.most = threading.Lock(), 0, 0

    def search(self, query, k, flt=None):
        import time

        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
        time.sleep(0.05)
        with self.lock:
            self.now -= 1
        return BM25Index(CHUNKS).search(query, k, flt)


def test_questions_from_the_screen_run_one_at_a_time():
    # the recordings and the embedding cache keep state per call: two at once could cross them
    from concurrent.futures import ThreadPoolExecutor

    retriever = _CountingRetriever()
    asker = _asker(_Model(), retriever)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: asker.ask(AskRequest(question="deságio do leilão")), range(4)))
    assert retriever.most == 1


def test_serve_in_record_mode_writes_recordings_outside_the_repository(tmp_path):
    from b3tx.app.main import screen_settings
    from b3tx.config import load_settings

    record = screen_settings(load_settings({"LLM_CACHE_MODE": "record", "DATA_DIR": str(tmp_path)}))
    assert record.llm_cache_dir == tmp_path / "screen_cache" / "llm"
    assert record.embed_cache_dir == tmp_path / "screen_cache" / "embed"
    replay = load_settings({"LLM_CACHE_MODE": "replay"})
    assert screen_settings(replay) == replay
