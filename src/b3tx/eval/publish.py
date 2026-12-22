"""Write a result as Markdown + JSON, and check that recomputed numbers match the published ones (CI)."""

from __future__ import annotations

import json
from pathlib import Path

TOLERANCE = 1e-9


def write_results(out_dir: Path, stem: str, markdown: str, data: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    (out_dir / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                          encoding="utf-8")


def _diff(path: str, old: object, new: object, out: list[str]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys(), key=str):
            where = f"{path}.{key}" if path else str(key)
            if key not in new:
                out.append(f"{where}: published but not recomputed")
            elif key not in old:
                out.append(f"{where}: recomputed but not published")
            else:
                _diff(where, old[key], new[key], out)
    elif isinstance(old, (int, float)) and isinstance(new, (int, float)) and not isinstance(old, bool):
        if abs(old - new) > TOLERANCE:
            out.append(f"{path}: {old} -> {new}")
    elif old != new:
        out.append(f"{path}: {old!r} -> {new!r}")


def diff_published(path: Path, data: dict) -> list[str]:
    if not path.exists():
        return [f"{path}: not published"]
    published = json.loads(path.read_text(encoding="utf-8"))
    out: list[str] = []
    _diff("", published, json.loads(json.dumps(data)), out)
    return out
