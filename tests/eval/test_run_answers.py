import json

import pytest
from conftest import make_chunk

from b3tx.eval.judge import Verdict
from b3tx.eval.run_answers import answer_metrics, run_answer_eval
from b3tx.rag.answer import AnswerOut
from b3tx.rag.questions import Question
from b3tx.rag.search import Hit

CHUNKS = {c.id: c for c in [make_chunk("D:p1:0", "taxa IPCA + 6%", filing_id="D", page=1),
                            make_chunk("E:p1:0", "lote 3", filing_id="E", page=1)]}


def q(qid, kind="answerable", filing="D"):
    ans = kind == "answerable"
    return Question(id=qid, question=f"pergunta {qid}", kind=kind, company_key="TAESA", filing_id=filing if ans else None,
                    page=1 if ans else None, reference_answer=None, split="test", reviewed=True)


QUESTIONS = [q("q1"), q("q2", filing="E"), q("oos-01", kind="out_of_scope")]


class Search:
    name = "fixed"

    def search(self, query, k, flt=None):
        return [Hit(chunk_id="D:p1:0", score=1.0), Hit(chunk_id="E:p1:0", score=0.5)]


class Answerer:
    model = "m"

    def __init__(self, fail_on=()):
        self.fail_on, self.names = fail_on, []

    def __call__(self, name, messages, schema):
        self.names.append(name)
        if any(name.endswith(f) for f in self.fail_on):
            raise RuntimeError("boom")
        if "oos-01" in name:
            return AnswerOut(found=False, answer="", citations=[])
        return AnswerOut(found=True, answer="Resposta [1].", citations=[1])  # always cites D:p1


class Judge:
    model = "j"

    def __init__(self):
        self.names = []

    def __call__(self, name, messages, schema):
        self.names.append(name)
        return Verdict(faithful=not name.endswith("q2"), reason="")


def test_metrics_on_a_hand_built_case():
    [run] = run_answer_eval(QUESTIONS, [Answerer()], Judge(), Search(), CHUNKS)
    m = answer_metrics(run, QUESTIONS)
    assert m["answered"].value == 1.0           # q1 and q2 found
    assert m["cites_source"].value == 0.5       # q2's source is E, but it cites D
    assert m["faithful"].value == 0.5           # judge says q2 unfaithful
    assert m["refuses_out_of_scope"].value == 1.0


def test_call_names_carry_model_and_question():
    answerer, judge = Answerer(), Judge()
    run_answer_eval(QUESTIONS, [answerer], judge, Search(), CHUNKS)
    assert answerer.names == ["answer:m:q1", "answer:m:q2", "answer:m:oos-01"]
    assert judge.names == ["judge:m:q1", "judge:m:q2"]


def test_no_judge_means_no_verdicts():
    [run] = run_answer_eval(QUESTIONS, [Answerer()], None, Search(), CHUNKS)
    assert run.verdicts == {} and answer_metrics(run, QUESTIONS)["faithful"].value == 0.0


def test_a_failed_question_is_recorded_and_the_run_goes_on():
    [run] = run_answer_eval(QUESTIONS, [Answerer(fail_on=("q1",))], None, Search(), CHUNKS)
    assert list(run.failures) == ["q1"] and set(run.answers) == {"q2", "oos-01"}
    assert answer_metrics(run, QUESTIONS)["answered"].value == 0.5


def test_excluded_questions_are_skipped():
    excluded = QUESTIONS[0].model_copy(update={"exclude": True})
    [run] = run_answer_eval([excluded, *QUESTIONS[1:]], [Answerer()], None, Search(), CHUNKS)
    assert "q1" not in run.answers


def test_run_serializes():
    [run] = run_answer_eval(QUESTIONS, [Answerer()], Judge(), Search(), CHUNKS)
    assert json.loads(run.model_dump_json())["model"] == "m"


@pytest.mark.parametrize("missing", ["answered", "cites_source", "faithful", "refuses_out_of_scope"])
def test_all_metrics_present(missing):
    [run] = run_answer_eval(QUESTIONS, [Answerer()], Judge(), Search(), CHUNKS)
    assert missing in answer_metrics(run, QUESTIONS)


def test_report_discloses_how_the_judge_labels_were_made():
    from b3tx.eval.run_answers import render_answer_report
    from b3tx.eval.stats import bootstrap_mean

    s = bootstrap_mean([1.0, 0.0], "accuracy")
    md = render_answer_report({}, {"accuracy": s, "kappa": s, "n_labels": 30, "ignored": 0}, None, None, 75, "test",
                              "j", "r")
    assert "pré-marcadas por subagentes do Claude" in md
    assert "aprovadas pelo autor" in md
    assert "mesmas marcações" in md  # the judge prompt was tuned on them


def test_report_without_a_judge_shows_a_dash_for_faithfulness_not_zero():
    from b3tx.eval.run_answers import render_answer_report
    from b3tx.eval.stats import bootstrap_mean

    s = bootstrap_mean([1.0], "x")
    metrics = {"m": {"answered": s, "cites_source": s, "faithful": bootstrap_mean([], "faithful"),
                     "refuses_out_of_scope": s}}
    md = render_answer_report(metrics, None, None, None, 1, "test", None, "r")
    row = next(line for line in md.splitlines() if line.startswith("| m |"))
    assert row.split("|")[4].strip() == "—" and "0.00 [0.00–0.00]" not in row
