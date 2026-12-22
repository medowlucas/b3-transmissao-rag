from b3tx.eval.langfuse_rag import push_experiments


class Item:
    def __init__(self, input):
        self.input = input


class FakeLangfuse:
    def __init__(self, exists=False):
        self.items, self.experiments, self.datasets, self.exists = [], [], [], exists

    def create_dataset(self, *, name, **kw):
        if self.exists:
            raise RuntimeError("dataset already exists")
        self.datasets.append(name)

    def create_dataset_item(self, *, dataset_name, id, input, expected_output, **kw):
        self.items.append((dataset_name, id, input, expected_output))

    def get_dataset(self, name):
        if not self.exists and name not in self.datasets:
            raise RuntimeError("404 dataset not found")
        return type("D", (), {"items": [Item(i[2]) for i in self.items] + [Item({"id": "other"})]})()

    def run_experiment(self, *, name, data, task, evaluators, **kw):
        outputs = [task(item=item) for item in data]
        evals = [evaluators[0](input=item.input, output=o, expected_output=None, metadata=None)
                 for item, o in zip(data, outputs, strict=True)]
        self.experiments.append((name, outputs, evals))

    def flush(self):
        self.flushed = True


def test_push_creates_dataset_items_and_one_experiment_per_run():
    lf = FakeLangfuse()
    items = {"q1": {"question": "a?"}, "q2": {"question": "b?"}}
    runs = {"bm25": {"q1": ({"rank": 1}, {"hit_at_5": 1.0}), "q2": ({"rank": None}, {"hit_at_5": 0.0})}}
    push_experiments(lf, "retrieval-questions", items, {"q1": "D p1", "q2": "E p2"}, runs)
    assert lf.datasets == ["retrieval-questions"]
    assert [i[1] for i in lf.items] == ["retrieval-questions-q1", "retrieval-questions-q2"]
    [(name, outputs, evals)] = lf.experiments
    assert name == "bm25" and outputs == [{"rank": 1}, {"rank": None}]
    assert [[(e.name, e.value) for e in ev] for ev in evals] == [[("hit_at_5", 1.0)], [("hit_at_5", 0.0)]]
    assert lf.flushed


def test_existing_dataset_is_reused():
    lf = FakeLangfuse(exists=True)
    push_experiments(lf, "d", {"q1": {}}, {"q1": None}, {"r": {"q1": ("x", {"s": 1.0})}})
    assert len(lf.experiments) == 1


def test_a_failure_creating_the_question_dataset_is_not_swallowed():
    import pytest

    class Unauthorized(FakeLangfuse):
        def get_dataset(self, name):
            raise RuntimeError("404 dataset not found")

        def create_dataset(self, *, name, **kw):
            raise RuntimeError("401 unauthorized")

    with pytest.raises(RuntimeError, match="401"):
        push_experiments(Unauthorized(), "d", {}, {}, {})
