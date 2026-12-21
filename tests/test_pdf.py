from pathlib import Path

import pymupdf

from b3tx.pdf import extract_pages


def make_pdf(tmp_path: Path, pages: list[str]) -> Path:
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    path = tmp_path / "doc.pdf"
    doc.save(path)
    return path


def test_extract_pages_keeps_page_order(tmp_path):
    path = make_pdf(tmp_path, ["primeira página", "segunda página"])
    assert [p.strip() for p in extract_pages(path)] == ["primeira página", "segunda página"]


def test_blank_page_is_kept_as_empty_string(tmp_path):
    path = make_pdf(tmp_path, ["um", ""])
    assert [p.strip() for p in extract_pages(path)] == ["um", ""]
