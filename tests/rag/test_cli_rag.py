import json

from conftest import make_chunk

from b3tx.cli import main
from b3tx.rag.chunks import write_chunks
from b3tx.rag.questions import Question


def _setup(tmp_path):
    chunks = [make_chunk("D:p1:0", "leilão do lote 3 com deságio", filing_id="D", page=1),
              make_chunk("E:p1:0", "emissão de debêntures em IPCA", filing_id="E", page=1)]
    write_chunks(tmp_path / "c.jsonl.gz", chunks)
    qs = [Question(id=f"q{i}", question=text, kind="answerable", company_key="TAESA", filing_id=fid, page=1,
                   reference_answer=None, split="test", reviewed=True)
          for i, (text, fid) in enumerate([("deságio do leilão", "D"), ("debêntures IPCA", "E")])]
    (tmp_path / "q.jsonl").write_text("".join(q.model_dump_json() + "\n" for q in qs), encoding="utf-8")
    return ["--retrievers", "bm25", "--chunks", str(tmp_path / "c.jsonl.gz"), "--questions", str(tmp_path / "q.jsonl"),
            "--out-dir", str(tmp_path / "out"), "--no-langfuse"]


def test_eval_retrieval_writes_and_check_confirms(tmp_path):
    args = _setup(tmp_path)
    assert main(["eval-retrieval", *args]) == 0
    data = json.loads((tmp_path / "out" / "busca.json").read_text(encoding="utf-8"))
    assert data["runs"]["bm25"]["hit_at_5"]["value"] == 1.0 and data["n"] == 2 and data["split"] == "test"
    assert main(["eval-retrieval", *args, "--check"]) == 0


def test_check_fails_when_published_numbers_differ(tmp_path):
    args = _setup(tmp_path)
    main(["eval-retrieval", *args])
    path = tmp_path / "out" / "busca.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["runs"]["bm25"]["hit_at_5"]["value"] = 0.5
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main(["eval-retrieval", *args, "--check"]) == 1
