"""Record/replay cache for LLM calls.

Every call is keyed by a hash of everything that shapes its answer (model, temperature,
messages and output schema). In "record" mode answers are saved as JSON next to the code,
so tests and CI can "replay" them without a model or network. A missing recording in
replay mode is an error, never a silent live call.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

CacheMode = Literal["off", "record", "replay"]


class CacheMiss(Exception):
    """Raised in replay mode when a call has no recording."""


def cache_key(model: str, temperature: float, messages: list[dict], schema: dict) -> str:
    payload = {"model": model, "temperature": temperature, "messages": messages, "schema": schema}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


class LLMCache:
    def __init__(self, dir: Path, mode: CacheMode):
        self.dir = Path(dir)
        self.mode = mode

    def path_for(self, name: str, key: str) -> Path:
        return self.dir / f"{_safe(name)}.{key[:16]}.json"

    def get_or_call(self, name: str, key: str, call: Callable[[], dict]) -> dict:
        if self.mode == "off":
            return call()
        path = self.path_for(name, key)
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("key") == key:
                return record["response"]
        if self.mode == "replay":
            raise CacheMiss(f"no recording for LLM call {name!r} (key {key[:16]}) in {self.dir}")
        response = call()
        self.dir.mkdir(parents=True, exist_ok=True)
        record = {"name": name, "key": key, "response": response}
        path.write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        return response
