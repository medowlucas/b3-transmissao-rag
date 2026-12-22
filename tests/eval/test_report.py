from datetime import date

from conftest import make_filing

from b3tx.eval.gold import GoldDocument, GoldEvent
from b3tx.eval.report import render_report
from b3tx.eval.run_extraction import run_extraction_eval
from b3tx.eval.scoring import Summary
from b3tx.extract.schemas import DocumentEvents, EventMention, EventType, GenericEvent

METRICS = ["type_accuracy", "field_accuracy", "invented_field_rate", "event_recall", "event_precision"]


def _summary(value, low, high):
    return {m: Summary(metric=m, value=value, ci_low=low, ci_high=high) for m in METRICS}


RUNS = {"qwen3-14b · v2": _summary(0.82, 0.74, 0.89), "qwen3-14b · v1": _summary(0.61, 0.5, 0.7),
        "openai/gpt-oss-20b · v2": _summary(0.7, 0.6, 0.8)}
COMPARISON = Summary(metric="field_accuracy_difference", value=0.21, ci_low=0.1, ci_high=0.3)


def test_report_shows_main_comparison_first_and_intervals():
    md = render_report(RUNS, COMPARISON, {"qwen3-14b · v2": 16.2})
    assert md.index("v1 × v2") < md.index("| Modelo")
    assert "0.82 [0.74–0.89]" in md and "n = 40" in md
    assert "+0.21 [0.10–0.30]" in md and "16.2 s" in md


def test_report_without_comparison_or_latency():
    md = render_report({"qwen3-14b · v2": _summary(0.5, 0.4, 0.6)}, None, {}, n_docs=12)
    assert "v1 × v2" not in md and "n = 12" in md and "—" in md


class FakeLLM:
    def __init__(self, fail_on=()):
        self.fail_on = fail_on

    def __call__(self, name, messages, schema):
        if any(name.endswith(f) for f in self.fail_on):
            raise RuntimeError("model crashed")
        if name.startswith("classify:"):
            return DocumentEvents(events=[EventMention(type=EventType.buyback, quote="recompra", page=1)])
        return GenericEvent(type="buyback", event_date=None, summary="x")


class Pages:
    def pages(self, filing_id):
        return ["programa de recompra"]

    def replace_document_events(self, *args):
        pass


def test_run_counts_a_failed_document_as_all_missed():
    gold = [GoldDocument(filing_id=f"{fid}-v1", reviewed=True,
                         events=[GoldEvent(type=EventType.buyback,
                                           details=GenericEvent(type="buyback", event_date=None, summary="x"))])
            for fid in ("A", "B")]
    filings = {f.id: f for f in (make_filing("A", delivered=date(2024, 1, 1)), make_filing("B"))}
    [run] = run_extraction_eval(Pages(), gold, filings, lambda model: FakeLLM(fail_on=("B-v1",)), ["m"], ["v2"],
                                timed=False)
    assert run.failures == ["B-v1"] and run.summary["event_recall"].value == 0.5 and run.latency_s is None


def test_report_discloses_how_the_gold_set_was_made():
    report = render_report(RUNS, COMPARISON, {})
    assert "pré-revisado por subagentes do Claude" in report
    assert "aprovado pelo autor" in report
    assert "pré-preenchido com a saída do qwen3-14b" in report


def test_main_comparison_title_names_the_model_that_was_compared():
    md = render_report(RUNS, COMPARISON, {}, comparison_model="openai/gpt-oss-20b")
    title = next(line for line in md.splitlines() if line.startswith("## Comparação principal"))
    assert title == "## Comparação principal: esquema v1 × v2 (openai/gpt-oss-20b)"


def test_summary_of_no_documents_is_a_clear_error():
    import pytest

    from b3tx.eval.scoring import summarize

    with pytest.raises(ValueError, match="nenhum documento"):
        summarize([])
