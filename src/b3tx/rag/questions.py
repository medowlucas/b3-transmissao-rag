"""Evaluation questions: generated from sampled chunks by the local model, then pre-reviewed
by AI against the page text and approved by the author.

A question is tied to the document and page it came from (not to the chunk), so changing the
chunk size does not invalidate the review.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from b3tx.llm.client import StructuredLLM
from b3tx.rag.chunks import SHORT_NAMES, Chunk

QUESTIONS_PATH = Path("eval/gold/questions.jsonl")
MIN_SOURCE_CHARS = 300
DEV_SHARE_TENTHS = 3

OUT_OF_SCOPE = [
    "Qual foi o dividend yield da Taesa em 2023?",
    "Qual foi a cotação de fechamento da Alupar em 31/12/2024?",
    "Qual é o P/L atual da Taesa?",
    "Qual taxa Selic o Copom definiu na última reunião?",
    "Qual é a previsão do boletim Focus para o IPCA de 2027?",
    "Quanto vai valer a ação da ISA Energia daqui a um ano?",
    "Qual é o rating de crédito da Sabesp?",
    "Qual foi o lucro líquido da Eletrobras em 2024?",
    "Quantos clientes residenciais a Taesa atende?",
    "Vale mais a pena comprar ações da Taesa ou da Alupar?",
]

QUESTION_SYSTEM = """Você escreve UMA pergunta de avaliação para um sistema de busca em documentos públicos de empresas
de transmissão de energia (fatos relevantes e comunicados ao mercado).

Regras:
- A pergunta deve ser respondida por este trecho, de preferência com um dado concreto (número, data, nome, valor).
- Escreva como um analista escreveria numa caixa de busca: cite a empresa e o assunto (por exemplo, a emissão,
  o leilão, o lote), para que a pergunta faça sentido sozinha, sem ver o documento.
- Não fale em "trecho", "texto", "documento acima" nem "comunicado acima".
- Em "answer", dê a resposta curta e correta, tirada do trecho.
Responda só com o JSON pedido, em português."""


class GeneratedQuestion(BaseModel):
    question: str = Field(json_schema_extra={"maxLength": 300})
    answer: str = Field(json_schema_extra={"maxLength": 400})


class Question(BaseModel):
    id: str
    question: str
    kind: Literal["answerable", "out_of_scope"]
    company_key: str | None
    filing_id: str | None
    page: int | None
    reference_answer: str | None
    split: Literal["dev", "test"]
    reviewed: bool
    note: str | None = None
    exclude: bool = False  # set in review: a bad question stays in the file, out of every score


def split_for(question_id: str) -> Literal["dev", "test"]:
    h = int(hashlib.sha256(question_id.encode("utf-8")).hexdigest()[:8], 16)
    return "dev" if h % 10 < DEV_SHARE_TENTHS else "test"


def sample_chunks(chunks: list[Chunk], n: int, seed: int) -> list[Chunk]:
    """Round robin over (company, year) groups in a seeded order, at most one chunk per document."""
    rng = random.Random(seed)
    groups: dict[tuple[str, int], list[Chunk]] = {}
    for c in chunks:
        if len(c.text.strip()) >= MIN_SOURCE_CHARS:
            groups.setdefault((c.company_key, c.delivered.year), []).append(c)
    keys = sorted(groups)
    rng.shuffle(keys)
    for key in keys:
        rng.shuffle(groups[key])
    picked: list[Chunk] = []
    used: set[str] = set()
    while len(picked) < n and any(groups[k] for k in keys):
        for key in keys:
            while groups[key]:
                c = groups[key].pop()
                if c.filing_id not in used:
                    picked.append(c)
                    used.add(c.filing_id)
                    break
            if len(picked) == n:
                break
    return picked


def _messages(chunk: Chunk) -> list[dict]:
    header = f"Empresa: {SHORT_NAMES.get(chunk.company_key, chunk.company_key)}\nAssunto: {chunk.subject}\n" \
             f"Data: {chunk.delivered.isoformat()}"
    return [{"role": "system", "content": QUESTION_SYSTEM}, {"role": "user", "content": f"{header}\n\n{chunk.text}"}]


def generate_questions(llm: StructuredLLM, chunks: list[Chunk]) -> list[Question]:
    questions = []
    for c in chunks:
        g = llm(f"question:{c.id}", _messages(c), GeneratedQuestion)
        qid = f"q-{c.id}"
        questions.append(Question(id=qid, question=g.question, kind="answerable", company_key=c.company_key,
                                  filing_id=c.filing_id, page=c.page, reference_answer=g.answer,
                                  split=split_for(qid), reviewed=False))
    for i, text in enumerate(OUT_OF_SCOPE, start=1):
        qid = f"oos-{i:02d}"
        questions.append(Question(id=qid, question=text, kind="out_of_scope", company_key=None, filing_id=None,
                                  page=None, reference_answer=None, split=split_for(qid), reviewed=False))
    return questions


def write_questions_template(path: Path, questions: list[Question], force: bool = False) -> None:
    if path.exists() and not force:
        raise FileExistsError(f"{path} exists (it may hold a review); pass --force to replace it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(q.model_dump(mode="json"), ensure_ascii=False) + "\n" for q in questions),
                    encoding="utf-8")


def load_questions(path: Path, allow_unreviewed: bool = False) -> list[Question]:
    questions = [Question.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
                 if line.strip()]
    pending = [q.id for q in questions if not q.reviewed]
    if pending and not allow_unreviewed:
        raise ValueError(f"question set has {len(pending)} unreviewed questions")
    return questions
