"""Download of a filing's PDF from the CVM, with retries. Failures are reported, never raised."""

from __future__ import annotations

import time
from pathlib import Path

import httpx
from pydantic import BaseModel

from b3tx.cvm.index import Filing

USER_AGENT = "b3-transmissao-rag"
ATTEMPTS = 3
RETRY_WAIT_S = 2.0


class DownloadResult(BaseModel):
    filing_id: str
    path: Path | None
    ok: bool
    error: str | None = None


def download_document(filing: Filing, dest_dir: Path, client: httpx.Client) -> DownloadResult:
    path = dest_dir / f"{filing.id}.pdf"
    if path.exists():
        return DownloadResult(filing_id=filing.id, path=path, ok=True)
    error = "no attempt made"
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(RETRY_WAIT_S * attempt)
        try:
            response = client.get(
                filing.url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60
            )
        except httpx.HTTPError as exc:
            error = f"{type(exc).__name__}: {exc}"
            continue
        if response.status_code != 200:
            error = f"HTTP {response.status_code}"
            continue
        if not response.content.startswith(b"%PDF"):
            # A 200 with an HTML error page or an empty body will not get better on retry.
            return DownloadResult(filing_id=filing.id, path=None, ok=False, error="not a PDF")
        dest_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
        return DownloadResult(filing_id=filing.id, path=path, ok=True)
    return DownloadResult(filing_id=filing.id, path=None, ok=False, error=error)
