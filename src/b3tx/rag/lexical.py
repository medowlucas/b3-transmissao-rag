"""BM25 written by hand, with 4-letter stems so plurals and verb forms still match.

Rewritten from the author's earlier personal project.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from b3tx.rag.chunks import Chunk
from b3tx.rag.search import Hit, SearchFilter, top_hits

STEM_WEIGHT = 0.35  # a stem-only match counts less than the whole word
BM25_K1 = 1.5
BM25_B = 0.75
STEM_LEN = 4


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def tokenize(text: str) -> list[str]:
    """Whole words ("w:") of 3+ letters without accents, plus the first 4 letters ("r:") of words of 4+."""
    terms = []
    for word in re.findall(r"[a-z0-9]{3,}", _fold(text)):
        terms.append("w:" + word)
        if len(word) >= STEM_LEN:
            terms.append("r:" + word[:STEM_LEN])
    return terms


def _weight(term: str) -> float:
    return STEM_WEIGHT if term.startswith("r:") else 1.0


class BM25Index:
    name = "bm25"

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.counts = [Counter(tokenize(c.search_text)) for c in chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.avg_len = (sum(self.lengths) / len(self.lengths)) if chunks else 0.0
        df: Counter[str] = Counter()
        for c in self.counts:
            df.update(c.keys())
        n = len(chunks)
        # The IDF is over every chunk: the filter only limits who can show up.
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def search(self, query: str, k: int, flt: SearchFilter | None = None) -> list[Hit]:
        terms = set(tokenize(query)) & self.idf.keys()
        if not terms:
            return []
        scores = {}
        for chunk, counts, length in zip(self.chunks, self.counts, self.lengths, strict=True):
            if flt is not None and not flt.allows(chunk):
                continue
            score = 0.0
            for term in terms:
                f = counts.get(term, 0)
                if f:
                    norm = f + BM25_K1 * (1 - BM25_B + BM25_B * length / self.avg_len)
                    score += _weight(term) * self.idf[term] * f * (BM25_K1 + 1) / norm
            if score > 0:
                scores[chunk.id] = score
        return top_hits(scores, k)
