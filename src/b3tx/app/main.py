"""`uv run demo` (recordings only, no LM Studio) and `b3tx serve` (live, with the local model)."""

import dataclasses
import json
import os
import threading
import webbrowser
from pathlib import Path

from fastapi import FastAPI

from b3tx.app.api import create_app
from b3tx.app.ask import DocumentsAsker
from b3tx.app.snapshot import APP_MODEL, load_app_snapshot
from b3tx.config import Settings, load_settings
from b3tx.rag.chunks import CHUNKS_PATH, SNAPSHOT_DIR, load_chunks
from b3tx.rag.hybrid import make_retriever
from b3tx.rag.lexical import BM25Index

DEMO_QUESTIONS_PATH = SNAPSHOT_DIR / "demo_questions.json"


def screen_settings(settings: Settings) -> Settings:
    """In record mode the screen's questions are recorded under DATA_DIR (ignored by git), not next to the code:
    what someone types on the screen must not land in the repository's recordings."""
    if settings.llm_cache_mode != "record":
        return settings
    root = settings.data_dir / "screen_cache"
    return dataclasses.replace(settings, llm_cache_dir=root / "llm", embed_cache_dir=root / "embed")


def build_asker(settings: Settings, model: str = APP_MODEL) -> DocumentsAsker:
    from b3tx.llm.client import make_llm

    chunks = load_chunks(CHUNKS_PATH)
    retriever = make_retriever(f"hybrid:{settings.embed_model}", chunks, settings)
    return DocumentsAsker(chunks, retriever, BM25Index(chunks), make_llm(settings, model))


def build_app(settings: Settings) -> FastAPI:
    questions = json.loads(Path(DEMO_QUESTIONS_PATH).read_text(encoding="utf-8"))
    return create_app(load_app_snapshot(SNAPSHOT_DIR), build_asker(settings), questions)


def run(port: int = 8000, open_browser: bool = True) -> None:
    import uvicorn

    settings = screen_settings(load_settings())
    app = build_app(settings)
    url = f"http://127.0.0.1:{port}/"
    print(f"b3tx: {url} (gravações: {settings.llm_cache_mode}); Ctrl+C para sair")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=[url]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def demo() -> None:
    """Replay only: works on a fresh clone without LM Studio and without downloading anything."""
    os.environ["LLM_CACHE_MODE"] = "replay"
    run()
