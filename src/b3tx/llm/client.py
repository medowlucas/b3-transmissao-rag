"""Structured LLM calls to the local LM Studio server through LangChain."""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

from b3tx.config import Settings
from b3tx.llm.cache import LLMCache, cache_key

TEMPERATURE = 0.0
# Caps a runaway answer (a model repeating itself) well before the local context is full.
MAX_TOKENS = 8000  # fits the 16k context with the longest prompt (~4.7k tokens)
M = TypeVar("M", bound=BaseModel)


class StructuredLLM(Protocol):
    model: str

    def __call__(self, name: str, messages: list[dict], schema: type[M]) -> M: ...


class LangChainLLM:
    """Calls the model with a JSON schema response format; every call goes through the cache."""

    def __init__(self, settings: Settings, model: str):
        self.settings = settings
        self.model = model
        self.cache = LLMCache(settings.llm_cache_dir, settings.llm_cache_mode)
        self._callbacks = None
        # Live seconds of all calls so far (recorded seconds when a recording is reused) and
        # how many calls had no timing (recordings made before timing existed).
        self.elapsed_s = 0.0
        self.untimed_calls = 0
        if settings.langfuse_enabled:
            from langfuse.langchain import CallbackHandler

            self._callbacks = [CallbackHandler()]

    def __call__(self, name: str, messages: list[dict], schema: type[M]) -> M:
        key = cache_key(self.model, TEMPERATURE, messages, schema.model_json_schema())

        def live() -> dict:
            from langchain_openai import ChatOpenAI

            chat = ChatOpenAI(
                base_url=self.settings.lmstudio_url,
                api_key="lm-studio",
                model=self.model,
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                timeout=600,
            )
            runnable = chat.with_structured_output(schema, method="json_schema")
            config = {"run_name": name, "callbacks": self._callbacks} if self._callbacks else {"run_name": name}
            result = runnable.invoke(messages, config=config)
            return result.model_dump(mode="json")

        response = self.cache.get_or_call(name, key, live)
        if self.cache.last_elapsed_s is None:
            self.untimed_calls += 1
        else:
            self.elapsed_s += self.cache.last_elapsed_s
        return schema.model_validate(response)


def make_llm(settings: Settings, model: str | None = None) -> StructuredLLM:
    return LangChainLLM(settings, model or settings.model)
