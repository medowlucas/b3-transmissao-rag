"""Hybrid search by reciprocal rank fusion, and every search built from its name."""

from __future__ import annotations

from pathlib import Path

from b3tx.config import Settings
from b3tx.rag.chunks import Chunk
from b3tx.rag.lexical import BM25Index
from b3tx.rag.search import Hit, Retriever, SearchFilter, top_hits

RRF_K = 60
HYBRID_DEPTH = 50


def rrf(rankings: list[list[str]], k_rrf: int = RRF_K) -> list[Hit]:
    """Each ranking adds 1 / (k_rrf + position) to its items, position from 1."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (k_rrf + position)
    return top_hits(scores, len(scores))


class HybridIndex:
    def __init__(self, lexical: Retriever, vector: Retriever, depth: int = HYBRID_DEPTH):
        self.lexical = lexical
        self.vector = vector
        self.depth = depth
        self.name = "hybrid:" + vector.name.removeprefix("vector:")

    def search(self, query: str, k: int, flt: SearchFilter | None = None) -> list[Hit]:
        rankings = [[h.chunk_id for h in r.search(query, self.depth, flt)] for r in (self.lexical, self.vector)]
        return rrf(rankings)[:k]


def make_retriever(name: str, chunks: list[Chunk], settings: Settings, vectors: Path | None = None) -> Retriever:
    """`bm25`, `vector:<model>` or `hybrid:<model>`; vectors come from the snapshot unless `vectors` is given."""
    if name == "bm25":
        return BM25Index(chunks)
    kind, _, model = name.partition(":")
    if kind not in ("vector", "hybrid") or not model:
        raise ValueError(f"unknown retriever {name!r}; use bm25, vector:<model> or hybrid:<model>")
    from b3tx.rag.embeddings import LMStudioEmbedder, VectorIndex, load_vectors, vectors_path

    matrix = load_vectors(vectors or vectors_path(model), model, chunks)
    vector = VectorIndex(chunks, matrix, LMStudioEmbedder(settings, model))
    return vector if kind == "vector" else HybridIndex(BM25Index(chunks), vector)
