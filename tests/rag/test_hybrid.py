import pytest
from conftest import make_chunk

from b3tx.config import load_settings
from b3tx.rag.hybrid import HybridIndex, make_retriever, rrf
from b3tx.rag.search import Hit, SearchFilter


class Recorder:
    def __init__(self, name, ids):
        self.name, self.ids, self.seen = name, ids, []

    def search(self, query, k, flt=None):
        self.seen.append((k, flt))
        return [Hit(chunk_id=i, score=1.0) for i in self.ids][:k]


def test_rrf_rewards_agreement():
    assert [h.chunk_id for h in rrf([["a", "b", "c"], ["b", "a", "d"]])][:2] == ["a", "b"]
    assert [h.chunk_id for h in rrf([["c", "a"], ["a", "d"]])][0] == "a"


def test_rrf_keeps_items_found_by_one_search_only():
    assert {h.chunk_id for h in rrf([["a"], ["d"]])} == {"a", "d"}


def test_rrf_score_uses_k_60():
    [hit] = rrf([["a"]])
    assert hit.score == pytest.approx(1 / 61)


def test_hybrid_passes_the_filter_and_depth_to_both_searches():
    lexical, vector = Recorder("bm25", ["a", "b"]), Recorder("vector:m", ["b", "c"])
    hybrid = HybridIndex(lexical, vector)
    flt = SearchFilter(companies=frozenset({"TAESA"}))
    hits = hybrid.search("q", k=2, flt=flt)
    assert hybrid.name == "hybrid:m"
    assert lexical.seen == [(50, flt)] and vector.seen == [(50, flt)]
    assert [h.chunk_id for h in hits] == ["b", "a"]


def test_bm25_by_name_needs_no_vectors():
    assert make_retriever("bm25", [make_chunk("a", "debêntures")], load_settings({})).name == "bm25"


def test_unknown_retriever_name_lists_the_valid_ones():
    with pytest.raises(ValueError, match="bm25"):
        make_retriever("tfidf", [], load_settings({}))
