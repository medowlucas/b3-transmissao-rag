"""Command line for the search and answer part: registered into `b3tx` by `b3tx.cli.build_parser`."""

from __future__ import annotations

import argparse
from pathlib import Path

from b3tx.config import Settings
from b3tx.rag.chunks import CHUNK_OVERLAP, CHUNK_SIZE, CHUNKS_PATH, build_chunks, load_chunks, write_chunks
from b3tx.store import Store


def _store(settings: Settings) -> Store:
    return Store(settings.data_dir / "b3tx.duckdb")


def cmd_chunks(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    with_pages = store.filings_with_pages()
    filings = [f for f in store.filings() if f.id in with_pages]
    chunks = build_chunks(filings, store.pages, size=args.size, overlap=args.overlap)
    store.close()
    write_chunks(Path(args.out), chunks)
    print(f"chunks={len(chunks)} filings={len(filings)} -> {args.out}")
    return 0


def cmd_embed(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.rag.embeddings import LMStudioEmbedder, save_vectors, vectors_path

    model = args.model or settings.embed_model
    chunks = load_chunks(Path(args.chunks))
    matrix = LMStudioEmbedder(settings, model).embed_documents([c.search_text for c in chunks])
    out = Path(args.out) if args.out else vectors_path(model)
    save_vectors(out, model, matrix, chunks)
    print(f"vectors={matrix.shape[0]}x{matrix.shape[1]} model={model} -> {out}")
    return 0


def cmd_questions_template(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.llm.client import make_llm
    from b3tx.rag.questions import generate_questions, sample_chunks, write_questions_template

    out = Path(args.out)
    if out.exists() and not args.force:
        raise SystemExit(f"{out} exists (it may hold a review); pass --force to replace it")
    sample = sample_chunks(load_chunks(Path(args.chunks)), n=args.n, seed=args.seed)
    questions = generate_questions(make_llm(settings, args.model), sample)
    write_questions_template(out, questions, force=args.force)
    print(f"questions={len(questions)} -> {out}")
    return 0


def register(sub) -> None:
    p = sub.add_parser("chunks", help="split the stored pages into chunks and write the snapshot")
    p.add_argument("--size", type=int, default=CHUNK_SIZE)
    p.add_argument("--overlap", type=int, default=CHUNK_OVERLAP)
    p.add_argument("--out", default=str(CHUNKS_PATH))
    p.set_defaults(func=cmd_chunks)
    p = sub.add_parser("embed", help="embed every chunk with the local embedding model (needs LM Studio)")
    p.add_argument("--model")
    p.add_argument("--chunks", default=str(CHUNKS_PATH))
    p.add_argument("--out", help="default: snapshot/vectors-<model>.npy")
    p.set_defaults(func=cmd_embed)
    p = sub.add_parser("questions-template", help="generate the evaluation questions for hand review")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=21)
    p.add_argument("--model")
    p.add_argument("--chunks", default=str(CHUNKS_PATH))
    p.add_argument("--out", default="eval/gold/questions.jsonl")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_questions_template)
