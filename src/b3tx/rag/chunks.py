"""Split each filing page into overlapping chunks, and keep them as a versioned snapshot."""

from __future__ import annotations

import gzip
import io
import json
import os
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from b3tx.cvm.index import Filing

CHUNK_SIZE = 900
CHUNK_OVERLAP = 150
MIN_CHUNK_CHARS = 40
SNAPSHOT_DIR = Path("snapshot")
CHUNKS_PATH = SNAPSHOT_DIR / "chunks.jsonl.gz"
# What people type: the legal name of Taesa never says "Taesa".
SHORT_NAMES = {"TAESA": "Taesa", "ISA": "ISA Energia (ex-CTEEP)", "ALUPAR": "Alupar"}


class Chunk(BaseModel):
    id: str
    filing_id: str
    company_key: str
    delivered: date
    category: str
    subject: str
    url: str
    page: int
    text: str

    @property
    def search_text(self) -> str:
        """What the lexical and vector searches index."""
        return f"{SHORT_NAMES.get(self.company_key, self.company_key)} · {self.subject}\n{self.text}"


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Mailboxes of a role (investor relations, the CVM's departments, a trustee's desk), kept: they are part of the
# document. Any other address is a person's and is removed, even though the filing is public.
_ROLE_MAILBOX = re.compile(r"^(ri|sep|smi|vfr|gea-?\d*|\d+|emissores|assembleias|investor\.relations|"
                           r"valores\.mobiliarios|legal\.br|escrituracao\..+|dg\.projeto_.+)$", re.IGNORECASE)
PERSONAL_EMAIL = "[e-mail pessoal removido]"


def redact_personal_emails(text: str) -> str:
    return _EMAIL.sub(lambda m: m.group(0) if _ROLE_MAILBOX.match(m.group(0).split("@")[0]) else PERSONAL_EMAIL,
                      text)


def split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Pack paragraphs up to `size` characters; a paragraph longer than that is cut with `overlap`."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces: list[str] = []
    current = ""
    for p in paragraphs:
        if len(p) > size:
            if current:
                pieces.append(current)
                current = ""
            step = size - overlap
            pieces += [p[i:i + size] for i in range(0, len(p), step) if i == 0 or i + overlap < len(p)]
        elif current and len(current) + 2 + len(p) <= size:
            current += "\n\n" + p
        else:
            if current:
                pieces.append(current)
            current = p
    if current:
        pieces.append(current)
    return [p for p in pieces if len(p.strip()) >= MIN_CHUNK_CHARS]


def build_chunks(filings: list[Filing], pages_of: Callable[[str], list[str]], size: int = CHUNK_SIZE,
                 overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    chunks = []
    for f in sorted(filings, key=lambda f: (f.delivered, f.id)):
        for page, text in enumerate(pages_of(f.id), start=1):
            for n, piece in enumerate(split_text(text, size, overlap)):
                chunks.append(Chunk(id=f"{f.id}:p{page}:{n}", filing_id=f.id, company_key=f.company_key,
                                    delivered=f.delivered, category=f.category, subject=f.subject, url=f.url,
                                    page=page, text=redact_personal_emails(piece)))
    return chunks


def write_chunks(path: Path, chunks: list[Chunk]) -> None:
    """One JSON line per chunk, gzip with no timestamp, so the same chunks give the same bytes."""
    lines = "".join(json.dumps(c.model_dump(mode="json"), ensure_ascii=False, sort_keys=True) + "\n" for c in chunks)
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, filename="") as gz:
        gz.write(lines.encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(buffer.getvalue())
    os.replace(tmp, path)


def load_chunks(path: Path) -> list[Chunk]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [Chunk.model_validate_json(line) for line in f if line.strip()]
