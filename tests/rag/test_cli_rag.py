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


class _FakeModel:
    def __init__(self, model):
        self.model = model

    def __call__(self, name, messages, schema):
        from b3tx.eval.judge import Verdict
        from b3tx.rag.answer import AnswerOut

        if schema is Verdict:
            return Verdict(faithful=self.model == "judge" and "gpt" not in name, reason="")
        return AnswerOut(found=True, answer="Resposta [1].", citations=[1])


def _answers_args(tmp_path, monkeypatch):
    import b3tx.llm.client as client

    monkeypatch.setattr(client, "make_llm", lambda settings, model=None: _FakeModel(model))
    return [a for a in _setup(tmp_path) if a not in ("--retrievers", "bm25")] + ["--retriever", "bm25"]


def test_eval_answers_writes_compares_models_and_check_confirms(tmp_path, monkeypatch):
    args = _answers_args(tmp_path, monkeypatch) + ["--models", "qwen,gpt", "--judge", "judge",
                                                   "--labels", str(tmp_path / "none.jsonl")]
    assert main(["eval-answers", *args]) == 0
    data = json.loads((tmp_path / "out" / "respostas.json").read_text(encoding="utf-8"))
    assert data["runs"]["qwen"]["faithful"]["value"] == 1.0 and data["runs"]["gpt"]["faithful"]["value"] == 0.0
    assert data["comparison"]["value"] == -1.0 and data["comparison"]["label"] == "gpt − qwen"
    assert data["agreement"] is None
    assert "Resultados das respostas" in (tmp_path / "out" / "respostas.md").read_text(encoding="utf-8")
    assert main(["eval-answers", *args, "--check"]) == 0
    data["runs"]["qwen"]["answered"]["value"] = 0.1
    (tmp_path / "out" / "respostas.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["eval-answers", *args, "--check"]) == 1


def test_judge_template_then_agreement(tmp_path, monkeypatch):
    base = _answers_args(tmp_path, monkeypatch)
    labels = tmp_path / "labels.jsonl"
    assert main(["judge-template", *[a for a in base if a not in ("--out-dir", str(tmp_path / "out"), "--no-langfuse")],
                 "--model", "qwen", "--n", "2", "--out", str(labels)]) == 0
    rows = [json.loads(x) | {"faithful": True, "reviewed": True} for x in labels.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and rows[0]["model"] == "qwen"
    labels.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert main(["eval-answers", *base, "--models", "qwen", "--judge", "judge", "--labels", str(labels)]) == 0
    agreement = json.loads((tmp_path / "out" / "respostas.json").read_text(encoding="utf-8"))["agreement"]
    assert agreement["accuracy"]["value"] == 1.0 and agreement["n_labels"] == 2 and agreement["ignored"] == 0


def test_eval_retrieval_defaults_to_the_published_set_of_retrievers():
    from b3tx.cli import build_parser
    from b3tx.rag.cli import default_retrievers

    args = build_parser().parse_args(["eval-retrieval"])
    assert args.retrievers is None
    assert default_retrievers("m") == "bm25,vector:m,hybrid:m"


def test_eval_answers_refuses_to_publish_when_a_question_failed(tmp_path, monkeypatch, capsys):
    import b3tx.llm.client as client

    class _Crashes(_FakeModel):
        def __call__(self, name, messages, schema):
            if name.endswith(":q1"):
                raise RuntimeError("LM Studio caiu")
            return super().__call__(name, messages, schema)

    args = _answers_args(tmp_path, monkeypatch) + ["--models", "qwen", "--no-judge"]
    monkeypatch.setattr(client, "make_llm", lambda settings, model=None: _Crashes(model))
    assert main(["eval-answers", *args]) == 1
    assert not (tmp_path / "out" / "respostas.json").exists()
    assert "qwen: 1 failed" in capsys.readouterr().out
    assert main(["eval-answers", *args, "--allow-failures"]) == 0
    assert "1 pergunta" in (tmp_path / "out" / "respostas.md").read_text(encoding="utf-8")
