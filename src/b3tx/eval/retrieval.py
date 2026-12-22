"""Retrieval evaluation: is the source page of each question among the first results?"""

from __future__ import annotations

from pydantic import BaseModel

from b3tx.eval.scoring import Summary
from b3tx.eval.stats import bootstrap_mean
from b3tx.rag.chunks import Chunk
from b3tx.rag.questions import Question
from b3tx.rag.search import Hit, Retriever

DEPTH = 10
HIT_AT = 5


class RetrievalRun(BaseModel):
    label: str
    ranks: dict[str, int | None]


def source_rank(hits: list[Hit], chunks_by_id: dict[str, Chunk], question: Question) -> int | None:
    """Position (from 1) of the first chunk from the question's document and page."""
    for position, hit in enumerate(hits, start=1):
        c = chunks_by_id[hit.chunk_id]
        if c.filing_id == question.filing_id and c.page == question.page:
            return position
    return None


def scored_questions(questions: list[Question]) -> list[Question]:
    return [q for q in questions if q.kind == "answerable" and not q.exclude]


def run_retrieval_eval(retrievers: list[Retriever], questions: list[Question],
                       chunks_by_id: dict[str, Chunk]) -> list[RetrievalRun]:
    """No filter: a question typed with no company chosen is the harder, honest case."""
    runs = []
    for r in retrievers:
        ranks = {q.id: source_rank(r.search(q.question, DEPTH), chunks_by_id, q) for q in scored_questions(questions)}
        runs.append(RetrievalRun(label=r.name, ranks=ranks))
    return runs


def hit_values(run: RetrievalRun) -> dict[str, float]:
    return {qid: float(rank is not None and rank <= HIT_AT) for qid, rank in run.ranks.items()}


def rr_values(run: RetrievalRun) -> dict[str, float]:
    return {qid: (1 / rank if rank is not None and rank <= DEPTH else 0.0) for qid, rank in run.ranks.items()}


def retrieval_metrics(run: RetrievalRun) -> dict[str, Summary]:
    return {"hit_at_5": bootstrap_mean(list(hit_values(run).values()), "hit_at_5"),
            "mrr_at_10": bootstrap_mean(list(rr_values(run).values()), "mrr_at_10")}


def _cell(s: Summary) -> str:
    return f"{s.value:.2f} [{s.ci_low:.2f}–{s.ci_high:.2f}]"


def render_retrieval_report(runs: list[RetrievalRun], comparison: Summary | None, comparison_label: str | None,
                            n: int, split: str) -> str:
    lines = ["# Resultados da busca", ""]
    if comparison is not None:
        lines += [f"## Comparação principal: {comparison_label}", "",
                  f"Diferença em acerto nos 5 primeiros: **{comparison.value:+.2f} "
                  f"[{comparison.ci_low:+.2f}–{comparison.ci_high:+.2f}]**", ""]
    lines += ["## Por busca", "", "| Busca | Acerto nos 5 primeiros | MRR@10 |", "|---|---|---|"]
    for run in runs:
        m = retrieval_metrics(run)
        lines.append(f"| {run.label} | {_cell(m['hit_at_5'])} | {_cell(m['mrr_at_10'])} |")
    lines += [
        "",
        f"Cada célula: valor [intervalo de 95% por bootstrap das perguntas]. Amostra: n = {n} perguntas da parte "
        f"`{split}`, geradas pelo modelo local a partir de trechos sorteados, pré-revisadas por subagentes do "
        "Claude contra o "
        "texto da página e aprovadas pelo autor. A busca roda sem filtro "
        "de empresa ou período; um resultado conta como certo quando vem do mesmo documento e da mesma página.",
        "",
        "- **Acerto nos 5 primeiros:** a página de onde a pergunta saiu está entre os 5 primeiros trechos.",
        "- **MRR@10:** média de 1/posição dessa página nos 10 primeiros (0 se não aparece).",
        "",
    ]
    return "\n".join(lines)
