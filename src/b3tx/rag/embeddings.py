"""Local embeddings from LM Studio, the chunk vectors kept in the snapshot, and the vector search.

Chunk vectors are computed once and saved next to the chunks (float16, with a sidecar that
says which model and which chunks made them). Query vectors go through a small record/replay
cache, so the retrieval evaluation runs in CI without a model.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from b3tx.config import Settings
from b3tx.llm.cache import CacheMiss, CacheMode
from b3tx.rag.chunks import SNAPSHOT_DIR, Chunk
from b3tx.rag.search import Hit, SearchFilter, top_hits

# Models trained with task prefixes: (query, document).
PREFIXES: dict[str, tuple[str, str]] = {
    "text-embedding-nomic-embed-text-v1.5": ("search_query: ", "search_document: "),
}
BATCH = 64


class StaleVectors(Exception):
    """The saved vectors were made by another model or for other chunks."""


class Embedder(Protocol):
    model: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return (m / np.where(norms == 0, 1, norms)).astype(np.float32)


class QueryCache:
    """One JSON file per model: sha256 of the prefixed query -> its vector."""

    def __init__(self, path: Path, mode: CacheMode):
        self.path = Path(path)
        self.mode = mode
        self.data: dict[str, list[float]] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )

    def get_or_call(self, text: str, call: Callable[[], np.ndarray]) -> np.ndarray:
        if self.mode == "off":
            return call()
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self.data:
            return np.array(self.data[key], dtype=np.float32)
        if self.mode == "replay":
            raise CacheMiss(f"no recorded embedding for query {text[:60]!r} in {self.path}")
        self.data[key] = [round(float(x), 6) for x in call()]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, sort_keys=True, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, self.path)
        # The rounded vector, the same one a replay reads: a near tie must not rank differently in CI.
        return np.array(self.data[key], dtype=np.float32)


class LMStudioEmbedder:
    def __init__(self, settings: Settings, model: str, client: httpx.Client | None = None):
        self.settings = settings
        self.model = model
        self.client = client or httpx.Client(timeout=600)
        self.query_prefix, self.doc_prefix = PREFIXES.get(model, ("", ""))
        self.cache = QueryCache(settings.embed_cache_dir / f"{_safe(model)}.json", settings.llm_cache_mode)

    def _post(self, texts: list[str]) -> np.ndarray:
        url = f"{self.settings.lmstudio_url}/embeddings"
        response = self.client.post(url, json={"model": self.model, "input": texts})
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda d: d["index"])
        return _normalize(np.array([d["embedding"] for d in data], dtype=np.float32))

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        parts = [self._post([self.doc_prefix + t for t in texts[i:i + BATCH]]) for i in range(0, len(texts), BATCH)]
        return np.concatenate(parts) if parts else np.zeros((0, 0), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        prefixed = self.query_prefix + text
        return self.cache.get_or_call(prefixed, lambda: self._post([prefixed])[0])


def vectors_path(model: str) -> Path:
    return SNAPSHOT_DIR / f"vectors-{_safe(model)}.npy"


def _chunks_sha(chunks: list[Chunk]) -> str:
    """Hash of what was embedded: ids alone miss a text change (new SHORT_NAMES, re-extracted page)."""
    h = hashlib.sha256()
    for c in chunks:
        h.update(c.id.encode("utf-8") + b"\0" + c.search_text.encode("utf-8") + b"\0")
    return h.hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save_vectors(path: Path, model: str, matrix: np.ndarray, chunks: list[Chunk]) -> None:
    """Each file is replaced whole; load_vectors also checks that the two files agree."""
    buffer = io.BytesIO()
    np.save(buffer, np.ascontiguousarray(matrix, dtype=np.float16), allow_pickle=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, buffer.getvalue())
    meta = {"model": model, "dim": int(matrix.shape[1]), "rows": int(matrix.shape[0]),
            "chunks_sha256": _chunks_sha(chunks)}
    _atomic_write(path.with_suffix(".json"), (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("utf-8"))


def load_vectors(path: Path, model: str, chunks: list[Chunk]) -> np.ndarray:
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if meta["model"] != model:
        raise StaleVectors(f"{path} was made by model {meta['model']!r}, not {model!r}")
    if meta["rows"] != len(chunks) or meta["chunks_sha256"] != _chunks_sha(chunks):
        raise StaleVectors(f"{path} was made for other chunks; run `b3tx embed --model {model}` again")
    matrix = np.load(path, allow_pickle=False)
    if matrix.shape != (meta["rows"], meta["dim"]):
        raise StaleVectors(f"{path} has shape {matrix.shape}, its sidecar says {(meta['rows'], meta['dim'])}; "
                           f"run `b3tx embed --model {model}` again")
    return _normalize(matrix.astype(np.float32))


class VectorIndex:
    def __init__(self, chunks: list[Chunk], matrix: np.ndarray, embedder: Embedder):
        self.chunks = chunks
        self.matrix = matrix
        self.embedder = embedder
        self.name = f"vector:{embedder.model}"

    def search(self, query: str, k: int, flt: SearchFilter | None = None) -> list[Hit]:
        if not query.strip():
            return []
        sims = self.matrix @ self.embedder.embed_query(query)
        scores = {c.id: float(s) for c, s in zip(self.chunks, sims, strict=True) if flt is None or flt.allows(c)}
        return top_hits(scores, k)
