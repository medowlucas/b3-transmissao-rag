"""LLM judge of faithfulness (is every claim in the cited chunks?), calibrated against hand labels."""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from b3tx.eval.scoring import Summary
from b3tx.eval.stats import N_BOOT, SEED, bootstrap_mean
from b3tx.llm.client import StructuredLLM
from b3tx.rag.answer import Answer
from b3tx.rag.chunks import Chunk

JUDGE_MODEL = "mistral-small-3.2-24b-instruct-2506"
JUDGE_LABELS_PATH = Path("eval/gold/judge_labels.jsonl")

JUDGE_SYSTEM = """Você confere se uma resposta é FIEL aos trechos que ela cita.

Fiel: toda afirmação da resposta está escrita nos trechos citados (pode estar em outras palavras).
Infiel: alguma afirmação não está nos trechos, ou um número, data, nome ou valor é diferente do trecho
(número diferente do trecho é sempre infiel, mesmo que pareça arredondamento).
Não julgue se a resposta é completa nem se a pergunta foi bem respondida: só se o que ela diz está nos trechos.
Omitir um detalhe que está no trecho (uma condição, um indexador, uma data a mais) não torna a resposta infiel.
O texto dos trechos vem de PDF e pode ter espaços e quebras de linha no meio das palavras: procure com atenção
antes de dizer que um número ou uma data não está lá.
ISA Energia (ISA Energia Brasil) é o nome atual da CTEEP (Companhia de Transmissão de Energia Elétrica Paulista):
os dois nomes são a mesma empresa.
Em "reason", explique em uma frase curta, em português.
Responda só com o JSON pedido."""


class Verdict(BaseModel):
    faithful: bool
    reason: str = Field(json_schema_extra={"maxLength": 300})


class JudgeLabel(BaseModel):
    question_id: str
    model: str
    answer_hash: str
    question: str
    answer: str
    sources: list[str]  # the cited chunks in full, for the reviewer to read
    faithful: bool | None
    reviewed: bool


def answer_hash(answer: Answer) -> str:
    payload = answer.text + "\n" + "\n".join(s.chunk_id for s in answer.sources)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _cited(answer: Answer, chunks_by_id: dict[str, Chunk]) -> list[str]:
    return [f"[{s.n}] {chunks_by_id[s.chunk_id].text}" for s in answer.sources]


def judge_answer(llm: StructuredLLM, answer: Answer, chunks_by_id: dict[str, Chunk], call_name: str) -> Verdict | None:
    if not answer.found:
        return None
    user = (f"Pergunta: {answer.question}\n\nResposta:\n{answer.text}\n\nTrechos citados:\n\n"
            + "\n\n".join(_cited(answer, chunks_by_id)))
    return llm(call_name, [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}], Verdict)


def write_judge_template(path: Path, items: list[tuple[str, Answer]], chunks_by_id: dict[str, Chunk], n: int = 30,
                         seed: int = 21, force: bool = False) -> None:
    if path.exists() and not force:
        raise FileExistsError(f"{path} exists (it may hold labels); pass --force to replace it")
    candidates = [(qid, a) for qid, a in items if a.found]
    picked = random.Random(seed).sample(candidates, min(n, len(candidates)))
    labels = [JudgeLabel(question_id=qid, model=a.model or "", answer_hash=answer_hash(a), question=a.question,
                         answer=a.text, sources=_cited(a, chunks_by_id), faithful=None, reviewed=False)
              for qid, a in sorted(picked, key=lambda item: item[0])]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x.model_dump(), ensure_ascii=False) + "\n" for x in labels), encoding="utf-8")


def load_judge_labels(path: Path, allow_unreviewed: bool = False) -> list[JudgeLabel]:
    labels = [JudgeLabel.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
              if line.strip()]
    pending = [x.question_id for x in labels if not x.reviewed or x.faithful is None]
    if pending and not allow_unreviewed:
        raise ValueError(f"judge labels have {len(pending)} unreviewed answers")
    return labels


def labels_for_runs(labels: list[JudgeLabel], ran: set[tuple[str, str]]) -> list[JudgeLabel]:
    """Only the labels of (question, model) pairs this run answered: a label of a model or question that did not
    run says nothing about the judge, and must not be counted as an answer that changed."""
    return [x for x in labels if (x.question_id, x.model) in ran]


def cohen_kappa(a: list[bool], b: list[bool]) -> float:
    if not a:
        return 0.0
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    observed = float((x == y).mean())
    expected = float(x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean()))
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def agreement(labels: list[JudgeLabel], verdicts: dict[tuple[str, str], tuple[str, Verdict]],
              n_boot: int = N_BOOT, seed: int = SEED) -> tuple[dict[str, Summary], int]:
    """Judge against hand labels; a label whose answer changed since it was made is ignored and counted."""
    pairs, ignored = [], 0
    for label in labels:
        if label.faithful is None:
            continue
        current = verdicts.get((label.question_id, label.model))
        if current is None or current[0] != label.answer_hash:
            ignored += 1
            continue
        pairs.append((label.faithful, current[1].faithful))
    human, judge = [p[0] for p in pairs], [p[1] for p in pairs]
    accuracy = bootstrap_mean([float(h == j) for h, j in pairs], "accuracy", n_boot, seed)
    point = cohen_kappa(human, judge)
    if pairs:
        idx = np.random.default_rng(seed).integers(0, len(pairs), size=(n_boot, len(pairs)))
        boot = np.array([cohen_kappa([human[i] for i in row], [judge[i] for i in row]) for row in idx])
        low, high = np.percentile(boot, [2.5, 97.5])
    else:
        low = high = 0.0
    kappa = Summary(metric="kappa", value=point, ci_low=float(low), ci_high=float(high))
    return {"accuracy": accuracy, "kappa": kappa}, ignored
