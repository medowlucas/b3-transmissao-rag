from datetime import date

import pytest
from conftest import make_chunk

from b3tx.rag.lexical import BM25Index, tokenize
from b3tx.rag.search import SearchFilter


@pytest.fixture
def index() -> BM25Index:
    return BM25Index([
        make_chunk("exact", "Aprovada a emissão de uma debênture simples."),
        make_chunk("debentures-chunk", "Oferta pública de debêntures incentivadas."),
        make_chunk("alupar-2024", "A Alupar fixou a taxa das debêntures.", company="ALUPAR", delivered=date(2024, 5, 2)),
        make_chunk("alupar-2020", "A Alupar emitiu debêntures em 2020.", company="ALUPAR", delivered=date(2020, 5, 2)),
        make_chunk("auction", "Leilão de transmissão da ANEEL, lote 3."),
    ])


def test_tokenize_folds_accents_and_adds_stems():
    assert tokenize("Debêntures da TAESA") == ["w:debentures", "r:debe", "w:taesa", "r:taes"]


def test_plural_finds_singular_through_the_stem(index):
    hits = index.search("debênture", k=5)
    assert "debentures-chunk" in {h.chunk_id for h in hits}


def test_exact_word_beats_stem_only_match(index):
    assert index.search("debênture", k=1)[0].chunk_id == "exact"


def test_no_shared_term_returns_nothing(index):
    assert index.search("futebol", k=5) == []


def test_empty_query_returns_nothing(index):
    assert index.search("  ", k=5) == []


def test_filter_by_company_and_period(index):
    flt = SearchFilter(companies=frozenset({"ALUPAR"}), start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert [h.chunk_id for h in index.search("debênture", k=5, flt=flt)] == ["alupar-2024"]


def test_scores_are_descending_and_k_is_respected(index):
    hits = index.search("debêntures Alupar", k=2)
    assert len(hits) == 2 and hits[0].score >= hits[1].score
