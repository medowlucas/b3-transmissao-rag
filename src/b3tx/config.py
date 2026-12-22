"""Settings read from environment variables. Defaults run fully local, with no keys."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

CacheMode = Literal["off", "record", "replay"]
_CACHE_MODES = ("off", "record", "replay")
DEFAULT_EMBED_MODEL = "text-embedding-nomic-embed-text-v1.5"


@dataclass(frozen=True)
class Settings:
    lmstudio_url: str
    model: str
    llm_cache_mode: CacheMode
    llm_cache_dir: Path
    data_dir: Path
    langfuse_enabled: bool
    embed_model: str = DEFAULT_EMBED_MODEL
    embed_cache_dir: Path = Path("eval/embed_cache")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    mode = env.get("LLM_CACHE_MODE", "off")
    if mode not in _CACHE_MODES:
        raise ValueError(f"LLM_CACHE_MODE must be one of {_CACHE_MODES}, got {mode!r}")
    return Settings(
        lmstudio_url=env.get("LMSTUDIO_URL", "http://127.0.0.1:1234/v1"),
        model=env.get("LLM_MODEL", "qwen3-14b"),
        llm_cache_mode=cast(CacheMode, mode),
        llm_cache_dir=Path(env.get("LLM_CACHE_DIR", "eval/llm_cache")),
        data_dir=Path(env.get("DATA_DIR", "data")),
        langfuse_enabled=bool(env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY")),
        embed_model=env.get("EMBED_MODEL", DEFAULT_EMBED_MODEL),
        embed_cache_dir=Path(env.get("EMBED_CACHE_DIR", "eval/embed_cache")),
    )
