import json
from dataclasses import replace

import httpx
import numpy as np
import pytest
from conftest import make_chunk

from b3tx.config import load_settings
from b3tx.llm.cache import CacheMiss
from b3tx.rag.embeddings import (
    LMStudioEmbedder,
    QueryCache,
    StaleVectors,
    VectorIndex,
    load_vectors,
    save_vectors,
    vectors_path,
)
from b3tx.rag.search import SearchFilter


class FakeEmbedder:
    """Bag of words hashed into 64 slots: similar wording gives similar vectors."""

    model = "fake"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(64, dtype=np.float32)
        for word in text.lower().split():
            v[sum(map(ord, word)) % 64] += 1
        return v / (np.linalg.norm(v) or 1)

    def embed_documents(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)


CHUNKS = [
    make_chunk("debt", "debentures ipca taxa emissao"),
    make_chunk("auction", "leilao lote aneel desagio"),
    make_chunk("alupar", "debentures ipca alupar", company="ALUPAR"),
]


def test_vectors_round_trip_and_are_byte_identical(tmp_path):
    matrix = FakeEmbedder().embed_documents([c.text for c in CHUNKS])
    save_vectors(tmp_path / "a.npy", "fake", matrix, CHUNKS)
    save_vectors(tmp_path / "b.npy", "fake", matrix, CHUNKS)
    assert (tmp_path / "a.npy").read_bytes() == (tmp_path / "b.npy").read_bytes()
    loaded = load_vectors(tmp_path / "a.npy", "fake", CHUNKS)
    assert loaded.dtype == np.float32 and np.allclose(loaded, matrix, atol=1e-3)
    assert json.loads((tmp_path / "a.json").read_text())["dim"] == 64


def test_stale_vectors_are_refused(tmp_path):
    matrix = FakeEmbedder().embed_documents([c.text for c in CHUNKS])
    save_vectors(tmp_path / "v.npy", "fake", matrix, CHUNKS)
    with pytest.raises(StaleVectors, match="chunks"):
        load_vectors(tmp_path / "v.npy", "fake", CHUNKS[:-1])
    with pytest.raises(StaleVectors, match="model"):
        load_vectors(tmp_path / "v.npy", "other", CHUNKS)


def test_vectors_path_is_per_model():
    assert vectors_path("text-embedding-bge-m3").name == "vectors-text-embedding-bge-m3.npy"
    assert vectors_path("org/model").name == "vectors-org_model.npy"


def test_query_cache_replays_and_refuses_unknown(tmp_path):
    calls = []

    def call():
        calls.append(1)
        return np.array([0.6, 0.8], dtype=np.float32)

    QueryCache(tmp_path / "m.json", "record").get_or_call("q", call)
    again = QueryCache(tmp_path / "m.json", "replay").get_or_call("q", call)
    assert calls == [1] and np.allclose(again, [0.6, 0.8])
    with pytest.raises(CacheMiss):
        QueryCache(tmp_path / "m.json", "replay").get_or_call("new", call)


def _embedder(tmp_path, model, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.extend(body["input"])
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [3.0, 4.0]} for i in range(len(body["input"]))]})

    settings = replace(load_settings({}), embed_cache_dir=tmp_path, llm_cache_mode="record")
    return LMStudioEmbedder(settings, model, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_nomic_gets_its_prefixes_and_vectors_are_normalized(tmp_path):
    seen = []
    e = _embedder(tmp_path, "text-embedding-nomic-embed-text-v1.5", seen)
    q = e.embed_query("taxa")
    docs = e.embed_documents(["a", "b"])
    assert seen == ["search_query: taxa", "search_document: a", "search_document: b"]
    assert np.allclose(q, [0.6, 0.8]) and docs.shape == (2, 2)


def test_other_models_get_no_prefix(tmp_path):
    seen = []
    _embedder(tmp_path, "text-embedding-bge-m3", seen).embed_query("taxa")
    assert seen == ["taxa"]


def test_vector_search_ranks_by_cosine_and_filters():
    embedder = FakeEmbedder()
    index = VectorIndex(CHUNKS, embedder.embed_documents([c.search_text for c in CHUNKS]), embedder)
    assert index.name == "vector:fake"
    assert index.search("leilao lote", k=1)[0].chunk_id == "auction"
    hits = index.search("debentures ipca", k=5, flt=SearchFilter(companies=frozenset({"ALUPAR"})))
    assert [h.chunk_id for h in hits] == ["alupar"]


def test_vectors_are_stale_when_only_the_embedded_text_changes(tmp_path):
    matrix = FakeEmbedder().embed_documents([c.text for c in CHUNKS])
    save_vectors(tmp_path / "v.npy", "fake", matrix, CHUNKS)
    edited = [CHUNKS[0].model_copy(update={"subject": "Outro assunto"}), *CHUNKS[1:]]
    with pytest.raises(StaleVectors, match="chunks"):
        load_vectors(tmp_path / "v.npy", "fake", edited)


def test_recording_a_query_returns_the_same_vector_a_replay_will(tmp_path):
    # the recorder used to return the exact vector and the replay the rounded one: a near tie could flip order
    exact = np.array([0.12345678901, -0.98765432109, 0.5], dtype=np.float32)
    recorded = QueryCache(tmp_path / "q.json", "record").get_or_call("taxa", lambda: exact)
    replayed = QueryCache(tmp_path / "q.json", "replay").get_or_call("taxa", lambda: pytest.fail("no call in replay"))
    assert np.array_equal(recorded, replayed)


def test_vectors_whose_shape_disagrees_with_the_sidecar_are_refused(tmp_path):
    # the .npy and its .json are two files: a run stopped between them must not load half-new vectors
    matrix = FakeEmbedder().embed_documents([c.text for c in CHUNKS])
    save_vectors(tmp_path / "v.npy", "fake", matrix, CHUNKS)
    np.save(tmp_path / "v.npy", matrix[:2].astype(np.float16), allow_pickle=False)
    with pytest.raises(StaleVectors, match="2"):
        load_vectors(tmp_path / "v.npy", "fake", CHUNKS)


def test_saving_vectors_leaves_no_temporary_files(tmp_path):
    matrix = FakeEmbedder().embed_documents([c.text for c in CHUNKS])
    save_vectors(tmp_path / "v.npy", "fake", matrix, CHUNKS)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.json", "v.npy"]
