"""Scoring of extracted events against the gold set, with bootstrap confidence intervals.

Rules:
- Events pair up by type. Within a type, debt issues pair by issue number and auctions by lot first,
  the rest by order. A predicted event left without a pair is an extra; a gold one is a miss.
- Fields are scored only inside a pair, and only where the gold or the prediction has a value
  (a null on both sides is not counted). Numbers match within 0.1%; texts match when both carry the
  same numbers and the other words of one are all in the other, ignoring accents and case
  ("Lote 3" = "3", "Lote" != "Lote 3"). `summary` is not scored.
- Debt series pair by indexer and order; a series on one side only counts all its filled fields as wrong.
- An invented field is filled in the prediction and null in the gold. Every filled field of a
  predicted event left without a pair is invented too, and so is the `invented_extra` of v1 events
  (debt fields on a non-debt event); all of these add to both invented and predicted fields.
- Type accuracy is per document: the set of event types predicted equals the gold set.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable
from datetime import date

import numpy as np
from pydantic import BaseModel

from b3tx.eval.gold import GoldDocument, GoldEvent
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.extract.schemas import AuctionWon, DebtIssuance, DebtSeries

REL_TOL = 0.001
SKIP_FIELDS = {"type", "summary", "series"}


class DocScore(BaseModel):
    filing_id: str
    type_correct: int
    type_total: int
    fields_correct: int
    fields_total: int
    invented_fields: int
    predicted_fields: int
    missed_events: int
    extra_events: int
    matched_events: int = 0


class Summary(BaseModel):
    metric: str
    value: float
    ci_low: float
    ci_high: float


def _tokens(text: str) -> set[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    return {t.lstrip("0") or "0" if t.isdigit() else t for t in re.findall(r"[a-z0-9]+", plain)}


def _text_match(pred: str, gold: str) -> bool:
    a, b = _tokens(pred), _tokens(gold)
    if not a or not b or {t for t in a if t.isdigit()} != {t for t in b if t.isdigit()}:
        return False
    return a <= b or b <= a


def same_value(pred: object, gold: object) -> bool:
    if pred is None or gold is None:
        return pred is gold
    if isinstance(gold, bool) or isinstance(pred, bool):
        return pred == gold
    if isinstance(gold, int | float) and isinstance(pred, int | float):
        return math.isclose(float(pred), float(gold), rel_tol=REL_TOL)
    if isinstance(gold, date):
        return pred == gold
    if isinstance(gold, str) and isinstance(pred, str):
        return _text_match(pred, gold)
    return pred == gold


def _pair(preds: list, golds: list, key: Callable[[object], object] | None) -> list[tuple]:
    """Pair by key where both sides agree, then the rest by order; leftovers pair with None."""
    preds, golds = list(preds), list(golds)
    pairs = []
    if key is not None:
        for g in list(golds):
            k = key(g)
            if k is None:
                continue
            p = next((p for p in preds if key(p) == k), None)
            if p is not None:
                pairs.append((p, g))
                preds.remove(p)
                golds.remove(g)
    for p, g in zip(preds, golds, strict=False):
        pairs.append((p, g))
    n = min(len(preds), len(golds))
    pairs += [(p, None) for p in preds[n:]] + [(None, g) for g in golds[n:]]
    return pairs


def _lot_key(item: object) -> str | None:
    details = item.details
    return " ".join(sorted(_tokens(details.lot))) if isinstance(details, AuctionWon) and details.lot else None


def _issue_key(item: object) -> int | None:
    details = item.details
    return details.issue_number if isinstance(details, DebtIssuance) else None


EventPair = tuple[ExtractedEvent | None, GoldEvent | None]


def match_events(pred: list[ExtractedEvent], gold: list[GoldEvent]) -> list[EventPair]:
    pairs: list[EventPair] = []
    types = list(dict.fromkeys([g.type for g in gold] + [p.mention.type for p in pred]))
    for t in types:
        ps = [p for p in pred if p.mention.type == t]
        gs = [g for g in gold if g.type == t]
        key = _issue_key if t == "debt_issuance" else _lot_key if t == "auction_won" else None
        pairs += _pair(ps, gs, key)
    return pairs


def _filled(model: BaseModel | None, exclude: set[str]) -> dict:
    if model is None:
        return {}
    return {k: v for k, v in dict(model).items() if k not in exclude and v is not None}


def _score_fields(pred: BaseModel | None, gold: BaseModel | None, exclude: set[str]) -> tuple[int, int, int, int]:
    """(correct, total, invented, predicted) over fields where either side has a value."""
    p, g = _filled(pred, exclude), _filled(gold, exclude)
    keys = set(p) | set(g)
    correct = sum(1 for k in keys if k in p and k in g and same_value(p[k], g[k]))
    invented = sum(1 for k in p if k not in g)
    return correct, len(keys), invented, len(p)


def _score_series(pred: list[DebtSeries], gold: list[DebtSeries]) -> tuple[int, int, int, int]:
    totals = [0, 0, 0, 0]
    for indexer in dict.fromkeys([s.indexer for s in gold] + [s.indexer for s in pred]):
        ps = [s for s in pred if s.indexer == indexer]
        gs = [s for s in gold if s.indexer == indexer]
        n = min(len(ps), len(gs))
        pairs = list(zip(ps[:n], gs[:n], strict=True)) + [(s, None) for s in ps[n:]] + [(None, s) for s in gs[n:]]
        for p, g in pairs:
            for i, v in enumerate(_score_fields(p, g, set())):
                totals[i] += v
    return tuple(totals)


def score_document(pred: list[ExtractedEvent], gold_doc: GoldDocument) -> DocScore:
    pairs = match_events(pred, gold_doc.events)
    correct = total = invented = predicted = 0
    for p, g in pairs:
        if p is None:
            continue
        if g is None:  # an extra event: everything it fills is invented, nothing is scored as a field
            series = p.details.series if isinstance(p.details, DebtIssuance) else []
            for _, _, i, n in (_score_fields(p.details, None, SKIP_FIELDS), _score_series(series, [])):
                invented, predicted = invented + i, predicted + n
            continue
        counts = [_score_fields(p.details, g.details, SKIP_FIELDS)]
        if isinstance(p.details, DebtIssuance) and isinstance(g.details, DebtIssuance):
            counts.append(_score_series(p.details.series, g.details.series))
        for c, t, i, n in counts:
            correct, total, invented, predicted = correct + c, total + t, invented + i, predicted + n
    extra_invented = sum(p.invented_extra for p in pred)
    types_ok = {p.mention.type for p in pred} == {g.type for g in gold_doc.events}
    return DocScore(
        filing_id=gold_doc.filing_id,
        type_correct=int(types_ok), type_total=1,
        fields_correct=correct, fields_total=total,
        invented_fields=invented + extra_invented, predicted_fields=predicted + extra_invented,
        missed_events=sum(1 for p, g in pairs if p is None),
        extra_events=sum(1 for p, g in pairs if g is None),
        matched_events=sum(1 for p, g in pairs if p is not None and g is not None),
    )


# metric -> (numerator columns, denominator columns), summed over documents
_METRICS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "type_accuracy": (("type_correct",), ("type_total",)),
    "field_accuracy": (("fields_correct",), ("fields_total",)),
    "invented_field_rate": (("invented_fields",), ("predicted_fields",)),
    "event_recall": (("matched_events",), ("matched_events", "missed_events")),
    "event_precision": (("matched_events",), ("matched_events", "extra_events")),
}
_COLUMNS = sorted({c for num, den in _METRICS.values() for c in num + den})


def _matrix(scores: list[DocScore]) -> np.ndarray:
    rows = [[getattr(s, c) for c in _COLUMNS] for s in scores]
    return np.array(rows, dtype=float).reshape(len(scores), len(_COLUMNS))


def _ratio(sums: np.ndarray, metric: str) -> np.ndarray:
    num, den = _METRICS[metric]
    n = sum(sums[..., _COLUMNS.index(c)] for c in num)
    d = sum(sums[..., _COLUMNS.index(c)] for c in den)
    return np.divide(n, d, out=np.zeros_like(n, dtype=float), where=d > 0)


def _resampled_sums(m: np.ndarray, n_boot: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(m), size=(n_boot, len(m)))
    return m[idx].sum(axis=1)


def _summary(metric: str, point: float, boot: np.ndarray) -> Summary:
    low, high = np.percentile(boot, [2.5, 97.5])
    return Summary(metric=metric, value=float(point), ci_low=float(low), ci_high=float(high))


def summarize(scores: list[DocScore], n_boot: int = 2000, seed: int = 21) -> dict[str, Summary]:
    if not scores:
        raise ValueError("nenhum documento para resumir: o gabarito está vazio ou nenhum documento foi avaliado")
    m = _matrix(scores)
    sums, boot = m.sum(axis=0), _resampled_sums(m, n_boot, seed)
    return {metric: _summary(metric, _ratio(sums, metric), _ratio(boot, metric)) for metric in _METRICS}


def paired_difference(a: list[DocScore], b: list[DocScore], metric: str, n_boot: int = 2000, seed: int = 21) -> Summary:
    """metric(b) - metric(a), resampling the same documents for both runs."""
    by_id = {s.filing_id: s for s in b}
    common = [s for s in a if s.filing_id in by_id]
    ma, mb = _matrix(common), _matrix([by_id[s.filing_id] for s in common])
    point = _ratio(mb.sum(axis=0), metric) - _ratio(ma.sum(axis=0), metric)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(common), size=(n_boot, len(common)))
    boot = _ratio(mb[idx].sum(axis=1), metric) - _ratio(ma[idx].sum(axis=1), metric)
    return _summary(f"{metric}_difference", point, boot)
