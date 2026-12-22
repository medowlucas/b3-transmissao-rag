"""Questions asked from the screen: the request, the result and who answers it."""

import hashlib
from datetime import date
from typing import Literal, Protocol

import httpx
import openai
from pydantic import BaseModel, Field

from b3tx.llm.cache import CacheMiss
from b3tx.llm.client import StructuredLLM
from b3tx.rag.answer import ANSWER_K, answer_question
from b3tx.rag.chunks import SHORT_NAMES, Chunk
from b3tx.rag.search import Hit, Retriever, SearchFilter

SEARCH_ONLY_NOTICE = ("A resposta escrita precisa do modelo local ligado (LM Studio). Abaixo, os trechos que a busca "
                      "encontrou.")
# APIStatusError covers LM Studio up with no chat model loaded ("No models loaded", HTTP 400).
_OFFLINE_ERRORS = (httpx.HTTPError, openai.APIConnectionError, openai.APITimeoutError, openai.APIStatusError)
YEAR_MIN, YEAR_MAX = 1900, 2100


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    companies: list[str] = []
    start: int | None = Field(None, ge=YEAR_MIN, le=YEAR_MAX)  # year, inclusive
    end: int | None = Field(None, ge=YEAR_MIN, le=YEAR_MAX)


class SourceOut(BaseModel):
    n: int
    company: str
    delivered: date
    subject: str
    page: int
    url: str
    text: str


class AskResult(BaseModel):
    mode: Literal["answer", "search_only"]
    answer: str | None
    sources: list[SourceOut]
    notice: str | None = None


class ModelOffline(Exception):
    """The local model (LM Studio) did not answer; the API turns this into a 503."""


class Asker(Protocol):
    def ask(self, request: AskRequest) -> AskResult: ...


def call_name_for(question: str) -> str:
    """The recording's name depends only on the question, so a typed copy of a demo question replays too."""
    return "ask_" + hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]


def _filter(request: AskRequest) -> SearchFilter:
    return SearchFilter(companies=frozenset(request.companies) or None,
                        start=date(request.start, 1, 1) if request.start is not None else None,
                        end=date(request.end, 12, 31) if request.end is not None else None)


class DocumentsAsker:
    """Answers from the filings; with no recording (demo mode) it shows what the lexical search found."""

    def __init__(self, chunks: list[Chunk], retriever: Retriever, fallback: Retriever, llm: StructuredLLM,
                 k: int = ANSWER_K):
        self.by_id = {c.id: c for c in chunks}
        self.retriever, self.fallback, self.llm, self.k = retriever, fallback, llm, k

    def _source(self, n: int, chunk_id: str) -> SourceOut:
        c = self.by_id[chunk_id]
        return SourceOut(n=n, company=SHORT_NAMES.get(c.company_key, c.company_key), delivered=c.delivered,
                         subject=c.subject, page=c.page, url=c.url, text=c.text)

    def _search_only(self, hits: list[Hit]) -> AskResult:
        return AskResult(mode="search_only", answer=None, notice=SEARCH_ONLY_NOTICE,
                         sources=[self._source(i, h.chunk_id) for i, h in enumerate(hits, start=1)])

    def ask(self, request: AskRequest) -> AskResult:
        flt = _filter(request)
        try:
            try:
                hits = self.retriever.search(request.question, self.k, flt)
            except CacheMiss:
                return self._search_only(self.fallback.search(request.question, self.k, flt))
            try:
                answer = answer_question(self.llm, self.retriever, self.by_id, request.question, k=self.k, flt=flt,
                                         call_name=call_name_for(request.question))
            except CacheMiss:
                return self._search_only(hits)
        except _OFFLINE_ERRORS as e:
            raise ModelOffline(str(e)) from e
        return AskResult(mode="answer", answer=answer.text,
                         sources=[self._source(s.n, s.chunk_id) for s in answer.sources])
