"""What every search shares: a hit, the company and period filter, and the search interface."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from pydantic import BaseModel

from b3tx.rag.chunks import Chunk


class Hit(BaseModel):
    chunk_id: str
    score: float


class SearchFilter(BaseModel):
    """Chosen on the screen, never guessed by the model. Dates compare with the delivery date, inclusive."""

    companies: frozenset[str] | None = None
    start: date | None = None
    end: date | None = None

    def allows(self, chunk: Chunk) -> bool:
        if self.companies is not None and chunk.company_key not in self.companies:
            return False
        if self.start is not None and chunk.delivered < self.start:
            return False
        return self.end is None or chunk.delivered <= self.end


class Retriever(Protocol):
    name: str

    def search(self, query: str, k: int, flt: SearchFilter | None = None) -> list[Hit]: ...


def top_hits(scores: dict[str, float], k: int) -> list[Hit]:
    """Highest score first; ties by chunk id, so the order never depends on dict order."""
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return [Hit(chunk_id=cid, score=score) for cid, score in ranked[:k]]
