import json
from datetime import date

import pytest
from conftest import make_chunk

from b3tx.eval.judge import (
    JudgeLabel,
    Verdict,
    agreement,
    answer_hash,
    cohen_kappa,
    judge_answer,
    load_judge_labels,
    write_judge_template,
)
from b3tx.rag.answer import NOT_FOUND, Answer, Source

CHUNK = make_chunk("c1", "A taxa final foi IPCA + 6,4986% ao ano.", company="ALUPAR", page=3)
BY_ID = {"c1": CHUNK}


def found(text="A taxa foi IPCA + 6,4986% [1].", qid_model="m"):
    src = Source(n=1, chunk_id="c1", filing_id=CHUNK.filing_id, company_key="ALUPAR", delivered=date(2024, 1, 1),
                 page=3, url=CHUNK.url, subject="s")
    return Answer(question="Qual a taxa?", text=text, found=True, sources=[src], retrieved=["c1"], invalid_citations=0,
                  uncited=False, model=qid_model)


def not_found():
    return Answer(question="?", text=NOT_FOUND, found=False, sources=[], retrieved=[], invalid_citations=0,
                  uncited=False, model="m")


class FakeLLM:
    model = "judge"

    def __init__(self):
        self.calls = []

    def __call__(self, name, messages, schema):
        self.calls.append((name, messages))
        return Verdict(faithful=True, reason="ok")


def test_kappa_perfect_and_chance():
    assert cohen_kappa([True, False, True], [True, False, True]) == 1.0
    assert cohen_kappa([True, True, False, False], [True, False, True, False]) == 0.0
    assert cohen_kappa([True, True], [True, True]) == 1.0


def test_not_found_answer_is_not_judged():
    llm = FakeLLM()
    assert judge_answer(llm, not_found(), BY_ID, "judge:m:q1") is None and llm.calls == []


def test_judge_sees_question_answer_and_cited_text():
    llm = FakeLLM()
    assert judge_answer(llm, found(), BY_ID, "judge:m:q1").faithful is True
    name, messages = llm.calls[0]
    assert name == "judge:m:q1" and "6,4986%" in messages[1]["content"] and "Qual a taxa?" in messages[1]["content"]


def test_judge_prompt_says_a_different_number_is_unfaithful():
    llm = FakeLLM()
    judge_answer(llm, found(), BY_ID, "j")
    assert "número" in llm.calls[0][1][0]["content"].lower()


def test_answer_hash_changes_with_text():
    assert answer_hash(found()) == answer_hash(found()) != answer_hash(found("Outra [1]."))
    assert len(answer_hash(found())) == 16


def label(qid, faithful, h, model="m"):
    return JudgeLabel(question_id=qid, model=model, answer_hash=h, question="?", answer="a", sources=[],
                      faithful=faithful, reviewed=True)


def test_label_for_a_changed_answer_is_ignored_and_counted():
    h = answer_hash(found())
    labels = [label("q1", True, h), label("q2", False, h), label("q3", True, "old-hash")]
    verdicts = {("q1", "m"): (h, Verdict(faithful=True, reason="")), ("q2", "m"): (h, Verdict(faithful=True, reason="")),
                ("q3", "m"): (h, Verdict(faithful=True, reason=""))}
    summary, ignored = agreement(labels, verdicts)
    assert ignored == 1 and summary["accuracy"].value == 0.5


def test_template_samples_only_found_answers_and_keeps_full_source_text(tmp_path):
    items = [(f"q{i}", found() if i % 2 else not_found()) for i in range(10)]
    write_judge_template(tmp_path / "j.jsonl", items, BY_ID, n=3, seed=21)
    rows = [json.loads(x) for x in (tmp_path / "j.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3 and all(int(r["question_id"][1:]) % 2 for r in rows)
    assert rows[0]["sources"] == ["[1] A taxa final foi IPCA + 6,4986% ao ano."] and rows[0]["faithful"] is None
    with pytest.raises(FileExistsError):
        write_judge_template(tmp_path / "j.jsonl", items, BY_ID, n=3)
    with pytest.raises(ValueError, match="unreviewed"):
        load_judge_labels(tmp_path / "j.jsonl")


def test_reason_has_a_length_cap():
    assert Verdict.model_json_schema()["properties"]["reason"]["maxLength"] == 300


def test_judge_prompt_covers_the_three_calibration_misses():
    # calibration round 1 (30 labels): the judge called faithful answers unfaithful for
    # ISA Energia vs CTEEP, for leaving out a detail, and for missing a date in spaced PDF text
    from b3tx.eval.judge import JUDGE_SYSTEM

    assert "CTEEP" in JUDGE_SYSTEM
    assert "omitir" in JUDGE_SYSTEM.lower()
    assert "PDF" in JUDGE_SYSTEM


def test_labels_of_models_or_questions_that_did_not_run_are_left_out_not_called_changed():
    from b3tx.eval.judge import labels_for_runs

    def label(qid, model):
        return JudgeLabel(question_id=qid, model=model, answer_hash="h", question="?", answer="a", sources=[],
                          faithful=True, reviewed=True)

    labels = [label("q1", "m"), label("q2", "m"), label("q1", "other")]
    kept = labels_for_runs(labels, {("q1", "m")})
    assert [(x.question_id, x.model) for x in kept] == [("q1", "m")]
