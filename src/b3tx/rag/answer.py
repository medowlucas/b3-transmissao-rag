"""Answers in Portuguese from the retrieved chunks, with a mandatory [n] citation for every claim."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

from b3tx.llm.client import StructuredLLM
from b3tx.rag.chunks import SHORT_NAMES, Chunk
from b3tx.rag.search import Retriever, SearchFilter

NOT_FOUND = "Não encontrei essa informação nos documentos."
ANSWER_K = 5

ANSWER_SYSTEM = """Você responde perguntas sobre documentos públicos (fatos relevantes e comunicados ao mercado) de
empresas de transmissão de energia listadas na B3, usando SÓ os trechos numerados que vêm na mensagem.

Regras:
- Responda em português, de forma curta e direta.
- Depois de cada afirmação, cite o trecho de onde ela veio no formato [n] (por exemplo, [2]). Liste em "citations"
  os números citados.
- Use os números, datas e nomes exatamente como estão nos trechos. Não calcule nem complete o que não está escrito.
- Se os trechos não respondem a pergunta, responda com found=false e não invente.
- Nunca recomende comprar, vender ou manter ações ou títulos, mesmo que a pergunta peça; diga só o que os documentos
  informam.
Responda só com o JSON pedido."""


class AnswerOut(BaseModel):
    found: bool
    answer: str = Field(json_schema_extra={"maxLength": 1200})
    citations: list[int]


class Source(BaseModel):
    n: int
    chunk_id: str
    filing_id: str
    company_key: str
    delivered: date
    page: int
    url: str
    subject: str


class Answer(BaseModel):
    question: str
    text: str
    found: bool
    sources: list[Source]
    retrieved: list[str]
    invalid_citations: int
    uncited: bool
    model: str | None


def build_messages(question: str, chunks: list[Chunk]) -> list[dict]:
    blocks = []
    for n, c in enumerate(chunks, start=1):
        company = SHORT_NAMES.get(c.company_key, c.company_key)
        blocks.append(f"[{n}] {company} · {c.delivered.isoformat()} · {c.subject} · página {c.page}\n{c.text}")
    user = "Trechos:\n\n" + "\n\n".join(blocks) + f"\n\nPergunta: {question}"
    return [{"role": "system", "content": ANSWER_SYSTEM}, {"role": "user", "content": user}]


def _not_found(question: str, retrieved: list[str], model: str | None, invalid: int = 0,
               uncited: bool = False) -> Answer:
    return Answer(question=question, text=NOT_FOUND, found=False, sources=[], retrieved=retrieved,
                  invalid_citations=invalid, uncited=uncited, model=model)


def answer_question(llm: StructuredLLM, retriever: Retriever, chunks_by_id: dict[str, Chunk], question: str,
                    k: int = ANSWER_K, flt: SearchFilter | None = None, call_name: str = "answer") -> Answer:
    hits = retriever.search(question, k, flt)
    retrieved = [h.chunk_id for h in hits]
    if not hits:
        return _not_found(question, retrieved, None)
    chunks = [chunks_by_id[cid] for cid in retrieved]
    out = llm(call_name, build_messages(question, chunks), AnswerOut)
    model = getattr(llm, "model", None)
    cited = out.citations + [int(n) for n in re.findall(r"\[(\d+)\]", out.answer)]
    valid = sorted({n for n in cited if 1 <= n <= len(chunks)})
    invalid = len({n for n in cited if not 1 <= n <= len(chunks)})
    if not out.found:
        return _not_found(question, retrieved, model, invalid)
    if not valid:
        return _not_found(question, retrieved, model, invalid, uncited=True)
    sources = [Source(n=n, chunk_id=chunks[n - 1].id, filing_id=chunks[n - 1].filing_id,
                      company_key=chunks[n - 1].company_key, delivered=chunks[n - 1].delivered, page=chunks[n - 1].page,
                      url=chunks[n - 1].url, subject=chunks[n - 1].subject) for n in valid]
    return Answer(question=question, text=out.answer, found=True, sources=sources, retrieved=retrieved,
                  invalid_citations=invalid, uncited=False, model=model)
