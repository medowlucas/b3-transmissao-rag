"""Questions asked from the screen: the request, the result and who answers it."""

from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    companies: list[str] = []
    start: int | None = None  # year, inclusive
    end: int | None = None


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
