import json

from pydantic import BaseModel

from b3tx.config import Settings
from b3tx.llm.cache import cache_key
from b3tx.llm.client import TEMPERATURE, make_llm


class Answer(BaseModel):
    value: int


def settings(tmp_path, mode="replay") -> Settings:
    return Settings(
        lmstudio_url="http://127.0.0.1:9/v1",
        model="qwen3-14b",
        llm_cache_mode=mode,
        llm_cache_dir=tmp_path,
        data_dir=tmp_path,
        langfuse_enabled=False,
    )


def test_client_validates_replayed_response(tmp_path):
    messages = [{"role": "user", "content": "quanto?"}]
    key = cache_key("qwen3-14b", TEMPERATURE, messages, Answer.model_json_schema())
    record = {"name": "ask", "key": key, "response": {"value": 7}}
    (tmp_path / f"ask.{key[:16]}.json").write_text(json.dumps(record), encoding="utf-8")
    result = make_llm(settings(tmp_path))("ask", messages, Answer)
    assert result == Answer(value=7)


def test_model_override_changes_the_key(tmp_path):
    messages = [{"role": "user", "content": "quanto?"}]
    key = cache_key("openai/gpt-oss-20b", TEMPERATURE, messages, Answer.model_json_schema())
    record = {"name": "ask", "key": key, "response": {"value": 3}}
    (tmp_path / f"ask.{key[:16]}.json").write_text(json.dumps(record), encoding="utf-8")
    assert make_llm(settings(tmp_path), model="openai/gpt-oss-20b")("ask", messages, Answer).value == 3
