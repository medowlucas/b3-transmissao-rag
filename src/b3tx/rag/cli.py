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


def _retrievers(names: str, chunks, settings: Settings, vectors_dir: str | None):
    from b3tx.rag.embeddings import vectors_path
    from b3tx.rag.hybrid import make_retriever

    out = []
    for name in [n.strip() for n in names.split(",") if n.strip()]:
        model = name.partition(":")[2]
        vectors = Path(vectors_dir) / vectors_path(model).name if vectors_dir and model else None
        out.append(make_retriever(name, chunks, settings, vectors))
    return out


def cmd_eval_retrieval(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.eval.publish import diff_published, write_results
    from b3tx.eval.retrieval import (
        hit_values,
        render_retrieval_report,
        retrieval_metrics,
        run_retrieval_eval,
        scored_questions,
    )
    from b3tx.eval.stats import paired_mean_difference
    from b3tx.rag.questions import load_questions

    chunks = load_chunks(Path(args.chunks))
    questions = [q for q in load_questions(Path(args.questions), allow_unreviewed=args.allow_unreviewed)
                 if q.split == args.split]
    runs = run_retrieval_eval(_retrievers(args.retrievers, chunks, settings, args.vectors_dir), questions,
                              {c.id: c for c in chunks})
    by_label = {r.label: r for r in runs}
    hybrid = next((r for r in runs if r.label.startswith("hybrid:")), None)
    comparison = label = None
    if hybrid and "bm25" in by_label:
        comparison = paired_mean_difference(hit_values(by_label["bm25"]), hit_values(hybrid), "hit_at_5")
        label = f"{hybrid.label} × bm25"
    n = len(scored_questions(questions))
    data = {
        "split": args.split, "n": n, "reviewed": not args.allow_unreviewed,
        "comparison": {"label": label, **comparison.model_dump()} if comparison else None,
        "runs": {r.label: {k: v.model_dump() for k, v in retrieval_metrics(r).items()} for r in runs},
        "ranks": {r.label: r.ranks for r in runs},
    }
    out = Path(args.out_dir)
    if args.check:
        diffs = diff_published(out / "busca.json", data)
        for d in diffs:
            print(d)
        print("busca: published numbers match" if not diffs else f"busca: {len(diffs)} differences")
        return 1 if diffs else 0
    report = render_retrieval_report(runs, comparison, label, n, args.split)
    if args.allow_unreviewed:
        report = report.replace("\n", "\n\n> Prévia: perguntas ainda não revisadas.\n", 1)
    write_results(out, "busca", report, data)
    for r in runs:
        m = retrieval_metrics(r)
        print(f"{r.label}: hit_at_5={m['hit_at_5'].value:.2f} mrr_at_10={m['mrr_at_10'].value:.2f}")
    return 0


def cmd_ask(args: argparse.Namespace, settings: Settings) -> int:
    from datetime import date

    from b3tx.llm.client import make_llm
    from b3tx.rag.answer import answer_question
    from b3tx.rag.search import SearchFilter

    chunks = load_chunks(Path(args.chunks))
    [retriever] = _retrievers(args.retriever or f"hybrid:{settings.embed_model}", chunks, settings, None)
    flt = SearchFilter(companies=frozenset(args.company) if args.company else None,
                       start=date.fromisoformat(args.start) if args.start else None,
                       end=date.fromisoformat(args.end) if args.end else None)
    answer = answer_question(make_llm(settings, args.model), retriever, {c.id: c for c in chunks}, args.question,
                             flt=flt)
    print(answer.text)
    for s in answer.sources:
        print(f"[{s.n}] {s.company_key} {s.delivered} {s.subject} (página {s.page}) {s.url}")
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
    p = sub.add_parser("eval-retrieval", help="score the searches on the reviewed questions and write the report")
    p.add_argument("--retrievers", default="bm25")
    p.add_argument("--split", choices=["dev", "test"], default="test")
    p.add_argument("--chunks", default=str(CHUNKS_PATH))
    p.add_argument("--questions", default="eval/gold/questions.jsonl")
    p.add_argument("--vectors-dir", help="where the vectors-<model>.npy files are (default: snapshot/)")
    p.add_argument("--out-dir", default="docs/resultados")
    p.add_argument("--allow-unreviewed", action="store_true")
    p.add_argument("--check", action="store_true", help="recompute and compare with the published busca.json")
    p.add_argument("--no-langfuse", action="store_true")
    p.set_defaults(func=cmd_eval_retrieval)
    p = sub.add_parser("ask", help="answer a question from the filings, citing document and page")
    p.add_argument("question")
    p.add_argument("--company", action="append", choices=["TAESA", "ISA", "ALUPAR"])
    p.add_argument("--from", dest="start", help="AAAA-MM-DD")
    p.add_argument("--to", dest="end", help="AAAA-MM-DD")
    p.add_argument("--retriever", help="default: hybrid:<EMBED_MODEL>")
    p.add_argument("--model")
    p.add_argument("--chunks", default=str(CHUNKS_PATH))
    p.set_defaults(func=cmd_ask)
