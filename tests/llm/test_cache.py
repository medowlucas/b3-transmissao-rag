import json

import pytest

from b3tx.llm.cache import CacheMiss, LLMCache, cache_key


def test_key_changes_with_any_input():
    base = cache_key("m", 0, [{"role": "user", "content": "a"}], {"type": "object"})
    assert base != cache_key("m", 0, [{"role": "user", "content": "b"}], {"type": "object"})
    assert base != cache_key("m", 0, [{"role": "user", "content": "a"}], {"type": "string"})
    assert base != cache_key("n", 0, [{"role": "user", "content": "a"}], {"type": "object"})
    assert base != cache_key("m", 0.5, [{"role": "user", "content": "a"}], {"type": "object"})


def test_key_ignores_dict_order():
    a = cache_key("m", 0, [{"role": "user", "content": "a"}], {"type": "object", "title": "T"})
    b = cache_key("m", 0, [{"content": "a", "role": "user"}], {"title": "T", "type": "object"})
    assert a == b and len(a) == 64


def test_record_then_replay(tmp_path):
    LLMCache(tmp_path, "record").get_or_call("extract", "k" * 64, lambda: {"x": 1})
    assert LLMCache(tmp_path, "replay").get_or_call("extract", "k" * 64, lambda: pytest.fail("called")) == {"x": 1}


def test_record_reuses_existing_recording(tmp_path):
    LLMCache(tmp_path, "record").get_or_call("extract", "k" * 64, lambda: {"x": 1})
    again = LLMCache(tmp_path, "record").get_or_call("extract", "k" * 64, lambda: pytest.fail("called"))
    assert again == {"x": 1}


def test_replay_miss_names_the_call_and_never_calls(tmp_path):
    with pytest.raises(CacheMiss, match="classify"):
        LLMCache(tmp_path, "replay").get_or_call("classify", "z" * 64, lambda: pytest.fail("network"))


def test_off_mode_writes_nothing(tmp_path):
    LLMCache(tmp_path, "off").get_or_call("extract", "k" * 64, lambda: {"x": 1})
    assert list(tmp_path.iterdir()) == []


def test_names_with_colons_make_valid_file_names(tmp_path):
    LLMCache(tmp_path, "record").get_or_call("details:ABC-v1:0", "k" * 64, lambda: {"x": 1})
    (f,) = tmp_path.iterdir()
    assert ":" not in f.name and f.name.endswith(".kkkkkkkkkkkkkkkk.json")
    record = json.loads(f.read_text(encoding="utf-8"))
    assert (record["name"], record["key"], record["response"]) == ("details:ABC-v1:0", "k" * 64, {"x": 1})
