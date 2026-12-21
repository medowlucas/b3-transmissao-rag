"""Run the extraction on the gold documents for each model and schema, and score it."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Literal, Protocol

from pydantic import BaseModel

from b3tx.cvm.index import Filing
from b3tx.eval.gold import GoldDocument
from b3tx.eval.scoring import DocScore, Summary, score_document, summarize
from b3tx.extract.pipeline import ExtractedEvent, extract_document, extract_document_v1
from b3tx.llm.client import StructuredLLM


class PageSource(Protocol):
    def pages(self, filing_id: str) -> list[str]: ...

    def replace_document_events(
        self, filing_id: str, model: str, schema_version: str, events: list[ExtractedEvent]
    ) -> None: ...


class RunResult(BaseModel):
    model: str
    schema_version: Literal["v1", "v2"]
    scores: list[DocScore]
    summary: dict[str, Summary]
    predictions: dict[str, list[ExtractedEvent]]
    latency_s: float | None
    failures: list[str]

    @property
    def label(self) -> str:
        return f"{self.model} · {self.schema_version}"


def run_extraction_eval(
    store: PageSource,
    gold: list[GoldDocument],
    filings: dict[str, Filing],
    llm_for: Callable[[str], StructuredLLM],
    models: list[str],
    schemas: list[str],
    timed: bool = True,
) -> list[RunResult]:
    """A document whose extraction fails scores as if nothing was found.

    Latency is the model's own time per document: measured live, or read from the recording when a
    call is reused, so a cached run still reports how long the model took. `timed` only matters for
    LLMs that do not report their time (wall clock is used then)."""
    results = []
    for model in models:
        llm = llm_for(model)
        for schema_version in schemas:
            run = extract_document if schema_version == "v2" else extract_document_v1
            scores, predictions, failures, seconds = [], {}, [], []
            for doc in gold:
                started = time.monotonic()
                llm_before = (getattr(llm, "elapsed_s", None), getattr(llm, "untimed_calls", 0))
                try:
                    found = run(filings[doc.filing_id], store.pages(doc.filing_id), llm, model)
                    store.replace_document_events(doc.filing_id, model, schema_version, found)
                except Exception as exc:  # scored as a miss, and listed in the report
                    print(f"failed {model} {schema_version} {doc.filing_id}: {type(exc).__name__}: {str(exc)[:150]}")
                    found = []
                    failures.append(doc.filing_id)
                if llm_before[0] is not None:  # model seconds, also when a recording is reused
                    untimed = getattr(llm, "untimed_calls", 0) > llm_before[1]
                    seconds.append(None if untimed else llm.elapsed_s - llm_before[0])
                elif timed:
                    seconds.append(time.monotonic() - started)
                predictions[doc.filing_id] = found
                scores.append(score_document(found, doc))
            results.append(RunResult(
                model=model, schema_version=schema_version, scores=scores, summary=summarize(scores),
                predictions=predictions,
                latency_s=sum(seconds) / len(seconds) if seconds and None not in seconds else None,
                failures=failures,
            ))
    return results
