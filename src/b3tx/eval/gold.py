"""Gold set for the extraction: a fixed, stratified sample of filings.

The events were pre-reviewed by AI against the PDF text and approved by the author.
"""

from __future__ import annotations

import json
import random
import unicodedata
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel, model_validator

from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import EventDetails, EventType

CATEGORIES = ("Fato Relevante", "Comunicado ao Mercado")
MIN_DEBT = 8
MIN_AUCTION = 4


class GoldEvent(BaseModel):
    type: EventType
    details: EventDetails

    @model_validator(mode="after")
    def _same_type(self) -> GoldEvent:
        if self.details.type != self.type.value:
            raise ValueError(f"type {self.type.value!r} differs from details.type {self.details.type!r}")
        return self


class GoldDocument(BaseModel):
    filing_id: str
    reviewed: bool
    events: list[GoldEvent]
    # Context for the reviewer only; not scored.
    company_key: str | None = None
    subject: str | None = None
    url: str | None = None


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def is_debt(f: Filing) -> bool:
    return "debenture" in _plain(f.subject)


def is_auction(f: Filing) -> bool:
    return "leilao" in _plain(f.subject)


def _quotas(counts: dict[str, int], total: int) -> dict[str, int]:
    """Split `total` across keys proportionally to `counts` (largest remainder), capped by each count."""
    pool = sum(counts.values())
    if pool == 0:
        return dict.fromkeys(counts, 0)
    raw = {k: total * c / pool for k, c in counts.items()}
    quota = {k: min(counts[k], int(v)) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - int(raw[k]), reverse=True):
        if sum(quota.values()) >= total:
            break
        if quota[k] < counts[k]:
            quota[k] += 1
    return quota


def select_gold_sample(filings: list[Filing], n: int = 40, seed: int = 21) -> list[Filing]:
    """Half fatos relevantes, half comunicados, each half proportional by company; then swap in
    debt and auction filings (same category and company when possible) up to the minimums."""
    rng = random.Random(seed)
    pool = sorted(filings, key=lambda f: f.id)
    if len(pool) <= n:
        return pool
    by_cat = {c: [f for f in pool if f.category == c] for c in CATEGORIES}
    half = {CATEGORIES[0]: min(n // 2, len(by_cat[CATEGORIES[0]]))}
    half[CATEGORIES[1]] = min(n - half[CATEGORIES[0]], len(by_cat[CATEGORIES[1]]))
    sample: list[Filing] = []
    for cat in CATEGORIES:
        cells: dict[str, list[Filing]] = defaultdict(list)
        for f in by_cat[cat]:
            cells[f.company_key].append(f)
        quota = _quotas({k: len(v) for k, v in cells.items()}, half[cat])
        for company in sorted(cells):
            sample.extend(rng.sample(cells[company], quota[company]))

    for wanted, minimum in ((is_debt, MIN_DEBT), (is_auction, MIN_AUCTION)):
        candidates = [f for f in pool if wanted(f) and f not in sample]
        rng.shuffle(candidates)
        for incoming in candidates:
            if sum(wanted(f) for f in sample) >= minimum:
                break
            plain = [f for f in sample if not is_debt(f) and not is_auction(f)]
            same = [f for f in plain if f.category == incoming.category and f.company_key == incoming.company_key]
            same = same or [f for f in plain if f.category == incoming.category] or plain
            if not same:
                break
            sample[sample.index(rng.choice(same))] = incoming
    return sorted(sample, key=lambda f: (f.delivered, f.id))


def write_gold_template(sample: list[Filing], events_by_filing: dict[str, list[ExtractedEvent]], path: Path) -> None:
    """One JSON line per sampled filing, pre-filled with the model's events, `reviewed: false`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for f in sample:
        events = [GoldEvent(type=e.mention.type, details=e.details) for e in events_by_filing.get(f.id, [])]
        doc = GoldDocument(filing_id=f.id, reviewed=False, events=events, company_key=f.company_key,
                           subject=f.subject, url=f.url)
        lines.append(doc.model_dump_json())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_gold(path: Path, allow_unreviewed: bool = False) -> list[GoldDocument]:
    docs = [GoldDocument.model_validate(json.loads(line))
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    pending = [d.filing_id for d in docs if not d.reviewed]
    if pending and not allow_unreviewed:
        raise ValueError(f"gold set has {len(pending)} unreviewed documents: {', '.join(pending)}")
    return docs
