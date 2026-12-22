from b3tx.eval.gold import GoldDocument, GoldEvent
from b3tx.eval.langfuse_push import DATASET, push_to_langfuse
from b3tx.eval.run_extraction import RunResult
from b3tx.eval.scoring import score_document, summarize
from b3tx.extract.schemas import EventType, GenericEvent


class Item:
    def __init__(self, input):
        self.input = input


class FakeLangfuse:
    def __init__(self):
        self.items, self.experiments, self.flushed = [], [], False

    def create_dataset(self, *, name, **kw):
        raise RuntimeError("dataset already exists")

    def create_dataset_item(self, *, dataset_name, id, input, expected_output, **kw):
        self.items.append((dataset_name, id, input))

    def get_dataset(self, name):
        return type("D", (), {"items": [Item(i[2]) for i in self.items]})()

    def run_experiment(self, *, name, data, task, evaluators, **kw):
        outputs = [task(item=item) for item in data]
        evals = [evaluators[0](input=item.input, output=o, expected_output=None, metadata=None)
                 for item, o in zip(data, outputs, strict=True)]
        self.experiments.append((name, outputs, evals))

    def flush(self):
        self.flushed = True


def test_push_creates_items_and_one_experiment_per_run():
    gold = [GoldDocument(filing_id="F1-v1", reviewed=True, events=[
        GoldEvent(type=EventType.buyback, details=GenericEvent(type="buyback", event_date=None, summary="x"))])]
    scores = [score_document([], gold[0])]
    runs = [RunResult(model="qwen3-14b", schema_version=v, scores=scores, summary=summarize(scores),
                      predictions={"F1-v1": []}, latency_s=None, failures=[]) for v in ("v1", "v2")]
    lf = FakeLangfuse()
    push_to_langfuse(lf, gold, runs)
    assert lf.items == [(DATASET, f"{DATASET}-F1-v1", {"filing_id": "F1-v1"})]
    assert [e[0] for e in lf.experiments] == ["qwen3-14b · v1", "qwen3-14b · v2"] and lf.flushed
    names = {ev.name if hasattr(ev, "name") else ev["name"] for ev in lf.experiments[0][2][0]}
    assert {"event_recall", "invented_fields"} <= names


def test_dataset_description_says_how_the_gold_set_was_made():
    class Recorder(FakeLangfuse):
        description = None

        def get_dataset(self, name):
            if self.description is None:
                raise RuntimeError("404 dataset not found")
            return super().get_dataset(name)

        def create_dataset(self, *, name, **kw):
            self.description = kw.get("description", "")

    lf = Recorder()
    push_to_langfuse(lf, [], [])
    assert "by hand" not in lf.description
    assert "pre-reviewed by AI" in lf.description and "approved by the author" in lf.description


def test_a_failure_creating_the_dataset_is_not_swallowed():
    import pytest

    class Unauthorized(FakeLangfuse):
        def get_dataset(self, name):
            raise RuntimeError("404 dataset not found")

        def create_dataset(self, *, name, **kw):
            raise RuntimeError("401 unauthorized")

    with pytest.raises(RuntimeError, match="401"):
        push_to_langfuse(Unauthorized(), [], [])
