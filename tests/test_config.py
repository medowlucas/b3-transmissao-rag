from pathlib import Path

import pytest

from b3tx.companies import COMPANIES
from b3tx.config import load_settings


def test_defaults_without_env():
    s = load_settings({})
    assert s.lmstudio_url == "http://127.0.0.1:1234/v1"
    assert s.model == "qwen3-14b"
    assert s.llm_cache_mode == "off"
    assert s.data_dir == Path("data")
    assert s.llm_cache_dir == Path("eval/llm_cache")
    assert s.langfuse_enabled is False


def test_langfuse_enabled_only_with_both_keys():
    assert load_settings({"LANGFUSE_PUBLIC_KEY": "x"}).langfuse_enabled is False
    assert load_settings({"LANGFUSE_PUBLIC_KEY": "x", "LANGFUSE_SECRET_KEY": "y"}).langfuse_enabled is True


def test_invalid_cache_mode_raises():
    with pytest.raises(ValueError, match="LLM_CACHE_MODE"):
        load_settings({"LLM_CACHE_MODE": "sometimes"})


def test_env_overrides_defaults():
    s = load_settings({"LLM_MODEL": "openai/gpt-oss-20b", "LLM_CACHE_MODE": "replay", "DATA_DIR": "x"})
    assert (s.model, s.llm_cache_mode, s.data_dir) == ("openai/gpt-oss-20b", "replay", Path("x"))


def test_companies_by_cvm_code():
    assert {c.cvm_code for c in COMPANIES.values()} == {"20257", "18376", "21490"}
    assert set(COMPANIES) == {"TAESA", "ISA", "ALUPAR"}


def test_embedding_settings():
    s = load_settings({})
    assert s.embed_model == "text-embedding-nomic-embed-text-v1.5"
    assert s.embed_cache_dir == Path("eval/embed_cache")
    s = load_settings({"EMBED_MODEL": "text-embedding-bge-m3", "EMBED_CACHE_DIR": "e"})
    assert (s.embed_model, s.embed_cache_dir) == ("text-embedding-bge-m3", Path("e"))
