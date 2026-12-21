"""Text of a PDF, one string per page, in reading order."""

from __future__ import annotations

from pathlib import Path

import pymupdf


def extract_pages(pdf_path: Path) -> list[str]:
    # Opened from bytes so a failed open never keeps the file locked (Windows).
    with pymupdf.open(stream=Path(pdf_path).read_bytes(), filetype="pdf") as doc:
        return [page.get_text(sort=True) for page in doc]
