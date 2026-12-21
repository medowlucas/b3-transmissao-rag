"""Text of a PDF, one string per page, in reading order."""

from __future__ import annotations

from pathlib import Path

import pymupdf


def extract_pages(pdf_path: Path) -> list[str]:
    with pymupdf.open(pdf_path) as doc:
        return [page.get_text(sort=True) for page in doc]
