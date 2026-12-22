"""Optional: publish a question set as a Langfuse dataset and each search or model as an experiment."""

from __future__ import annotations

from typing import Any


def push_experiments(client: Any, dataset: str, items: dict[str, dict], expected: dict[str, object],
                     runs: dict[str, dict[str, tuple[object, dict[str, float]]]]) -> None:
    """`runs[label][item_id] = (output, {score name: value})`; one experiment per label."""
    from langfuse import Evaluation

    try:
        client.create_dataset(name=dataset)
    except Exception:  # the dataset already exists
        pass
    for item_id, payload in items.items():
        client.create_dataset_item(dataset_name=dataset, id=f"{dataset}-{item_id}", input={"id": item_id, **payload},
                                   expected_output=expected.get(item_id))
    data = [i for i in client.get_dataset(dataset).items if i.input.get("id") in items]
    for label, by_item in runs.items():

        def task(*, item, _by_item=by_item, **kwargs):
            return _by_item.get(item.input["id"], (None, {}))[0]

        def evaluator(*, input, output, expected_output, metadata, _by_item=by_item, **kwargs):
            scores = _by_item.get(input["id"], (None, {}))[1]
            return [Evaluation(name=name, value=value) for name, value in scores.items()]

        client.run_experiment(name=label, data=data, task=task, evaluators=[evaluator], max_concurrency=1)
    client.flush()
