"""The screen's data, frozen into snapshot/ so `uv run demo` works on a fresh clone.

Built from the local database by `b3tx app-snapshot`: the events of the reference model, the monthly NTN-B of about ten
years, and the published debt spreads. Written byte-for-byte reproducibly (gzip without a timestamp, sorted keys).
"""

import csv
import gzip
import io
import json
import os
from collections import defaultdict
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import ExtractedEvent
from b3tx.spread import SpreadPoint
from b3tx.treasury import DEFAULT_HORIZON_YEARS, SEMIANNUAL, NtnbQuote

APP_MODEL = "qwen3-14b"  # the model with the most fields right in the extraction evaluation
EVENTS_FILE, NTNB_FILE, SPREADS_FILE = "events.jsonl.gz", "ntnb-monthly.csv", "spreads.csv"


class TimelineEvent(BaseModel):
    filing_id: str
    company_key: str
    delivered: date
    event_type: str
    summary: str
    quote: str
    page: int
    url: str
    subject: str
    details: dict


class NtnbPoint(BaseModel):
    month: date  # first day of the month
    rate_pct: float
    maturity: date


class AppData(BaseModel):
    events: list[TimelineEvent]
    ntnb: list[NtnbPoint]
    spreads: list[SpreadPoint]


def timeline_events(events: list[ExtractedEvent], filings: dict[str, Filing], model: str = APP_MODEL
                    ) -> list[TimelineEvent]:
    out = []
    for e in events:
        if e.model != model or e.schema_version != "v2" or e.filing_id not in filings:
            continue
        f = filings[e.filing_id]
        details = e.details.model_dump(mode="json")
        summary = details.pop("summary", None) or ""
        details.pop("type", None)
        out.append((f.delivered, e.filing_id, e.index, TimelineEvent(
            filing_id=e.filing_id, company_key=e.company_key, delivered=f.delivered,
            event_type=e.mention.type.value, summary=summary, quote=e.mention.quote, page=e.mention.page,
            url=f.url, subject=f.subject, details={k: v for k, v in details.items() if v not in (None, [], "")})))
    return [t for *_, t in sorted(out, key=lambda x: x[:3])]


def _add_years(d: date, years: int) -> date:
    return d.replace(year=d.year + years)


def ntnb_monthly(quotes: list[NtnbQuote], horizon_years: int = DEFAULT_HORIZON_YEARS) -> list[NtnbPoint]:
    """Per month, the semiannual NTN-B whose maturity is nearest `horizon_years` ahead, averaged over the month."""
    by_month: dict[date, list[NtnbQuote]] = defaultdict(list)
    for q in quotes:
        if q.title == SEMIANNUAL:
            by_month[q.base_date.replace(day=1)].append(q)
    points = []
    for month in sorted(by_month):
        target = _add_years(month, horizon_years)
        maturity = min({q.maturity for q in by_month[month]}, key=lambda m: (abs((m - target).days), m))
        rates = [q.rate_pct for q in by_month[month] if q.maturity == maturity]
        points.append(NtnbPoint(month=month, rate_pct=sum(rates) / len(rates), maturity=maturity))
    return points


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _csv_bytes(fields: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: "" if v is None else v for k, v in r.items()})
    return buffer.getvalue().encode("utf-8")


def write_app_snapshot(out_dir: Path, data: AppData) -> None:
    lines = "".join(json.dumps(e.model_dump(mode="json"), ensure_ascii=False, sort_keys=True) + "\n"
                    for e in data.events)
    gz = io.BytesIO()
    with gzip.GzipFile(fileobj=gz, mode="wb", mtime=0, filename="") as f:
        f.write(lines.encode("utf-8"))
    _atomic_write(out_dir / EVENTS_FILE, gz.getvalue())
    _atomic_write(out_dir / NTNB_FILE, _csv_bytes(list(NtnbPoint.model_fields),
                                                  [p.model_dump(mode="json") for p in data.ntnb]))
    _atomic_write(out_dir / SPREADS_FILE, _csv_bytes(list(SpreadPoint.model_fields),
                                                     [p.model_dump(mode="json") for p in data.spreads]))


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def read_spreads(path: Path) -> list[SpreadPoint]:
    return [SpreadPoint.model_validate(r) for r in _read_csv(path)]


def load_app_snapshot(dir: Path) -> AppData:
    with gzip.open(dir / EVENTS_FILE, "rt", encoding="utf-8") as f:
        events = [TimelineEvent.model_validate_json(line) for line in f if line.strip()]
    ntnb = [NtnbPoint.model_validate(r) for r in _read_csv(dir / NTNB_FILE)]
    return AppData(events=events, ntnb=ntnb, spreads=read_spreads(dir / SPREADS_FILE))
