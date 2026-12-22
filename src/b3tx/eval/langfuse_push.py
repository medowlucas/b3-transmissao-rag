"""Optional: publish the gold set as a Langfuse dataset and each run as an experiment with scores."""

from __future__ import annotations

from typing import Any

from b3tx.eval.gold import GoldDocument
from b3tx.eval.run_extraction import RunResult
from b3tx.eval.scoring import DocScore

DATASET = "extraction-gold"
DESCRIPTION = "CVM filings; gold events pre-reviewed by AI against the PDF text, approved by the author"


def _evaluations(score: DocScore) -> list[Any]:
    from langfuse import Evaluation

    matched_or_missed = score.matched_events + score.missed_events
    values = {
        "type_correct": float(score.type_correct),
        "field_accuracy": score.fields_correct / score.fields_total if score.fields_total else 1.0,
        "invented_fields": float(score.invented_fields),
        "event_recall": score.matched_events / matched_or_missed if matched_or_missed else 1.0,
        "extra_events": float(score.extra_events),
    }
    return [Evaluation(name=name, value=value) for name, value in values.items()]


def _push_run(client: Any, items: list, run: RunResult) -> None:
    by_id = {s.filing_id: s for s in run.scores}

    def task(*, item, **kwargs):
        return [e.model_dump(mode="json") for e in run.predictions.get(item.input["filing_id"], [])]

    def evaluator(*, input, output, expected_output, metadata, **kwargs):
        return _evaluations(by_id[input["filing_id"]])

    metadata = {k: f"{v.value:.3f}" for k, v in run.summary.items()}
    client.run_experiment(name=run.label, data=items, task=task, evaluators=[evaluator], max_concurrency=1,
                          metadata=metadata)


def push_to_langfuse(client: Any, gold: list[GoldDocument], runs: list[RunResult]) -> None:
    try:
        client.create_dataset(name=DATASET, description=DESCRIPTION)
    except Exception:  # the dataset already exists
        pass
    for doc in gold:
        client.create_dataset_item(
            dataset_name=DATASET, id=f"{DATASET}-{doc.filing_id}", input={"filing_id": doc.filing_id},
            expected_output=[e.model_dump(mode="json") for e in doc.events],
        )
    items = [i for i in client.get_dataset(DATASET).items if i.input["filing_id"] in {d.filing_id for d in gold}]
    for run in runs:
        _push_run(client, items, run)
    client.flush()
