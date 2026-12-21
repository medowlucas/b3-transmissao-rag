"""Local DuckDB store for filings, page text, download results and extracted events."""

from __future__ import annotations

from pathlib import Path

import duckdb

from b3tx.cvm.documents import DownloadResult
from b3tx.cvm.index import Filing
from b3tx.extract.pipeline import ExtractedEvent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS filings (id VARCHAR PRIMARY KEY, delivered DATE, data JSON);
CREATE TABLE IF NOT EXISTS pages (filing_id VARCHAR, page_no INTEGER, text VARCHAR);
CREATE TABLE IF NOT EXISTS downloads (filing_id VARCHAR PRIMARY KEY, ok BOOLEAN, data JSON);
CREATE TABLE IF NOT EXISTS events (
    filing_id VARCHAR, model VARCHAR, schema_version VARCHAR, idx INTEGER, data JSON
);
-- One row per document already run, so a document with no events is not run again.
CREATE TABLE IF NOT EXISTS extraction_runs (
    filing_id VARCHAR, model VARCHAR, schema_version VARCHAR, PRIMARY KEY (filing_id, model, schema_version)
);
"""


class Store:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = duckdb.connect(str(path))
        self.db.execute(_SCHEMA)

    def close(self) -> None:
        self.db.close()

    def upsert_filings(self, filings: list[Filing]) -> None:
        """Insert or update filings; a protocol keeps only its newest version."""
        for f in filings:
            newer = self.db.execute(
                "SELECT 1 FROM filings WHERE data->>'protocol' = ? AND CAST(data->>'version' AS INTEGER) > ?",
                [f.protocol, f.version],
            ).fetchall()
            if newer:
                continue
            self.db.execute(
                "DELETE FROM filings WHERE data->>'protocol' = ? AND CAST(data->>'version' AS INTEGER) < ?",
                [f.protocol, f.version],
            )
            self.db.execute(
                "INSERT OR REPLACE INTO filings VALUES (?, ?, ?)", [f.id, f.delivered, f.model_dump_json()]
            )

    def filings(self) -> list[Filing]:
        rows = self.db.execute("SELECT data FROM filings ORDER BY delivered, id").fetchall()
        return [Filing.model_validate_json(r[0]) for r in rows]

    def save_pages(self, filing_id: str, pages: list[str]) -> None:
        self.db.execute("DELETE FROM pages WHERE filing_id = ?", [filing_id])
        if pages:
            self.db.executemany(
                "INSERT INTO pages VALUES (?, ?, ?)", [[filing_id, i, text] for i, text in enumerate(pages, start=1)]
            )

    def pages(self, filing_id: str) -> list[str]:
        rows = self.db.execute(
            "SELECT text FROM pages WHERE filing_id = ? ORDER BY page_no", [filing_id]
        ).fetchall()
        return [r[0] for r in rows]

    def filings_with_pages(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT DISTINCT filing_id FROM pages").fetchall()}

    def save_download(self, result: DownloadResult) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO downloads VALUES (?, ?, ?)", [result.filing_id, result.ok, result.model_dump_json()]
        )

    def downloaded_ok(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT filing_id FROM downloads WHERE ok").fetchall()}

    def download_failures(self) -> list[DownloadResult]:
        rows = self.db.execute("SELECT data FROM downloads WHERE NOT ok ORDER BY filing_id").fetchall()
        return [DownloadResult.model_validate_json(r[0]) for r in rows]

    def save_events(self, events: list[ExtractedEvent]) -> None:
        """Replace the events of each (filing, model, schema version) present in the list."""
        if not events:
            return
        for key in {(e.filing_id, e.model, e.schema_version) for e in events}:
            self.db.execute(
                "DELETE FROM events WHERE filing_id = ? AND model = ? AND schema_version = ?", list(key)
            )
        self.db.executemany(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
            [[e.filing_id, e.model, e.schema_version, e.index, e.model_dump_json()] for e in events],
        )

    def replace_document_events(
        self, filing_id: str, model: str, schema_version: str, events: list[ExtractedEvent]
    ) -> None:
        """Store one document's run, even when it found no events, and mark it as extracted."""
        self.db.execute(
            "DELETE FROM events WHERE filing_id = ? AND model = ? AND schema_version = ?",
            [filing_id, model, schema_version],
        )
        self.save_events(events)
        self.mark_extracted(filing_id, model, schema_version)

    def extracted(self, model: str, schema_version: str) -> set[str]:
        rows = self.db.execute(
            "SELECT filing_id FROM extraction_runs WHERE model = ? AND schema_version = ?", [model, schema_version]
        ).fetchall()
        return {r[0] for r in rows}

    def mark_extracted(self, filing_id: str, model: str, schema_version: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO extraction_runs VALUES (?, ?, ?)", [filing_id, model, schema_version])

    def events(self, model: str | None = None, schema_version: str = "v2") -> list[ExtractedEvent]:
        sql = "SELECT e.data FROM events e LEFT JOIN filings f ON f.id = e.filing_id WHERE e.schema_version = ?"
        params: list = [schema_version]
        if model is not None:
            sql += " AND e.model = ?"
            params.append(model)
        sql += " ORDER BY f.delivered, e.filing_id, e.model, e.idx"
        return [ExtractedEvent.model_validate_json(r[0]) for r in self.db.execute(sql, params).fetchall()]
