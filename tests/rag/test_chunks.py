from conftest import make_filing

from b3tx.rag.chunks import build_chunks, load_chunks, split_text, write_chunks


def test_paragraphs_are_packed_up_to_the_size():
    text = "\n\n".join(["a" * 300, "b" * 300, "c" * 300])
    assert [len(c) for c in split_text(text, size=700, overlap=100)] == [602, 300]


def test_long_paragraph_is_cut_with_overlap():
    parts = split_text("x" * 2000, size=900, overlap=150)
    assert [len(p) for p in parts] == [900, 900, 500]
    assert parts[1][:150] == parts[0][-150:]


def test_tiny_pieces_are_dropped():
    assert split_text("ok") == []
    assert split_text("   \n\n  ") == []


def test_chunk_ids_follow_filing_page_and_order():
    chunks = build_chunks([make_filing("P1")], lambda fid: ["a" * 100, "b" * 100], size=900)
    assert [c.id for c in chunks] == ["P1-v1:p1:0", "P1-v1:p2:0"]
    assert chunks[1].page == 2 and chunks[1].company_key == "TAESA"


def test_search_text_carries_company_and_subject():
    [c] = build_chunks([make_filing("P1", subject="Emissão de debêntures")], lambda fid: ["z" * 100])
    assert c.search_text.startswith("Taesa · Emissão de debêntures\n")


def test_chunks_are_ordered_by_delivery_date():
    from datetime import date

    late, early = make_filing("L", delivered=date(2025, 1, 1)), make_filing("E", delivered=date(2020, 1, 1))
    chunks = build_chunks([late, early], lambda fid: ["t" * 100])
    assert [c.filing_id for c in chunks] == ["E-v1", "L-v1"]


def test_snapshot_is_byte_identical_when_rebuilt(tmp_path):
    chunks = build_chunks([make_filing("P1")], lambda fid: ["á" * 100])
    write_chunks(tmp_path / "a.jsonl.gz", chunks)
    write_chunks(tmp_path / "b.jsonl.gz", chunks)
    assert (tmp_path / "a.jsonl.gz").read_bytes() == (tmp_path / "b.jsonl.gz").read_bytes()
    assert load_chunks(tmp_path / "a.jsonl.gz") == chunks
