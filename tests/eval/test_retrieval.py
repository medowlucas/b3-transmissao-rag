import json

from conftest import make_chunk

from b3tx.eval.retrieval import RetrievalRun, retrieval_metrics, run_retrieval_eval, source_rank
from b3tx.rag.questions import Question
from b3tx.rag.search import Hit

CHUNKS = {c.id: c for c in [
    make_chunk("D:p2:0", "a", filing_id="D", page=2),
    make_chunk("D:p2:1", "b", filing_id="D", page=2),
    make_chunk("D:p3:0", "c", filing_id="D", page=3),
    make_chunk("E:p2:0", "d", filing_id="E", page=2),
]}


def q(qid="q1", filing="D", page=2, kind="answerable", exclude=False):
    return Question(id=qid, question="?", kind=kind, company_key="TAESA", filing_id=filing if kind == "answerable" else None,
                    page=page if kind == "answerable" else None, reference_answer=None, split="test", reviewed=True,
                    exclude=exclude)


def hits(*ids):
    return [Hit(chunk_id=i, score=1.0) for i in ids]


def test_source_rank_matches_document_and_page_not_chunk():
    assert source_rank(hits("E:p2:0", "D:p2:1"), CHUNKS, q()) == 2
    assert source_rank(hits("D:p3:0", "E:p2:0"), CHUNKS, q()) is None


def test_metrics_hit_at_5_and_mrr_zero_after_10():
    run = RetrievalRun(label="r", ranks={"a": 1, "b": 5, "c": 6, "d": 11, "e": None})
    m = retrieval_metrics(run)
    assert m["hit_at_5"].value == 0.4
    assert abs(m["mrr_at_10"].value - (1 + 1 / 5 + 1 / 6) / 5) < 1e-9


class Fixed:
    name = "fixed"

    def __init__(self):
        self.calls = []

    def search(self, query, k, flt=None):
        self.calls.append((query, k, flt))
        return hits("E:p2:0", "D:p2:0")


def test_only_answerable_not_excluded_questions_are_scored_without_filter():
    r = Fixed()
    [run] = run_retrieval_eval([r], [q("q1"), q("o1", kind="out_of_scope"), q("x1", exclude=True)], CHUNKS)
    assert run.label == "fixed" and run.ranks == {"q1": 2}
    assert r.calls == [("?", 10, None)]


def test_run_serializes():
    assert json.loads(RetrievalRun(label="r", ranks={"a": None}).model_dump_json())["ranks"] == {"a": None}


def test_report_discloses_how_the_questions_were_reviewed():
    from b3tx.eval.retrieval import render_retrieval_report

    md = render_retrieval_report([], None, None, 68, "test")
    assert "pré-revisadas por subagentes do Claude" in md
    assert "aprovadas pelo autor" in md
