"""Record/replay cache for LLM calls.

Every call is keyed by a hash of everything that shapes its answer (model, temperature,
messages and output schema). In "record" mode answers are saved as JSON next to the code,
so tests and CI can "replay" them without a model or network. A missing recording in
replay mode is an error, never a silent live call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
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
        # Seconds the live call took, for the last get_or_call (from the recording when reused).
        self.last_elapsed_s: float | None = None

    def path_for(self, name: str, key: str) -> Path:
        return self.dir / f"{_safe(name)}.{key[:16]}.json"

    def get_or_call(self, name: str, key: str, call: Callable[[], dict]) -> dict:
        self.last_elapsed_s = None
        if self.mode == "off":
            return self._timed(call)
        path = self.path_for(name, key)
        record = self._read(path)
        if record is not None and record.get("key") == key:
            self.last_elapsed_s = record.get("elapsed_s")
            return record["response"]
        if self.mode == "replay":
            raise CacheMiss(f"no recording for LLM call {name!r} (key {key[:16]}) in {self.dir}")
        response = self._timed(call)
        self.dir.mkdir(parents=True, exist_ok=True)
        record = {"name": name, "key": key, "response": response, "elapsed_s": round(self.last_elapsed_s, 2)}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)  # atomic: an interrupted run never leaves half a recording
        return response

    def _timed(self, call: Callable[[], dict]) -> dict:
        started = time.monotonic()
        response = call()
        self.last_elapsed_s = time.monotonic() - started
        return response

    @staticmethod
    def _read(path: Path) -> dict | None:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None  # a broken recording is treated as missing
