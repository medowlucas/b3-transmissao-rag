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


def default_retrievers(model: str) -> str:
    """The set busca.json publishes: lexical, vector and their fusion."""
    return f"bm25,vector:{model},hybrid:{model}"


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
    names = args.retrievers or default_retrievers(settings.embed_model)
    runs = run_retrieval_eval(_retrievers(names, chunks, settings, args.vectors_dir), questions,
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
    if settings.langfuse_enabled and not args.no_langfuse:
        from langfuse import Langfuse

        from b3tx.eval.langfuse_rag import push_experiments
        from b3tx.eval.retrieval import rr_values

        scored = scored_questions(questions)
        items = {q.id: {"question": q.question} for q in scored}
        expected = {q.id: {"filing_id": q.filing_id, "page": q.page} for q in scored}
        push_experiments(Langfuse(), "retrieval-questions", items, expected, {
            r.label: {qid: ({"rank": rank}, {"hit_at_5": hit_values(r)[qid], "reciprocal_rank": rr_values(r)[qid]})
                      for qid, rank in r.ranks.items()} for r in runs})
        print("sent to Langfuse")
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


def _answer_setup(args: argparse.Namespace, settings: Settings):
    from b3tx.rag.questions import load_questions

    chunks = load_chunks(Path(args.chunks))
    questions = [q for q in load_questions(Path(args.questions), allow_unreviewed=args.allow_unreviewed)
                 if q.split == args.split]
    [retriever] = _retrievers(args.retriever or f"hybrid:{settings.embed_model}", chunks, settings, args.vectors_dir)
    return {c.id: c for c in chunks}, questions, retriever


def cmd_eval_answers(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.eval import judge as judge_mod
    from b3tx.eval.publish import diff_published, write_results
    from b3tx.eval.run_answers import answer_metrics, faithful_values, render_answer_report, run_answer_eval
    from b3tx.eval.stats import paired_mean_difference
    from b3tx.llm import client

    by_id, questions, retriever = _answer_setup(args, settings)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    judge = None if args.no_judge else client.make_llm(settings, args.judge)
    runs = run_answer_eval(questions, [client.make_llm(settings, m) for m in models], judge, retriever, by_id)
    metrics = {r.model: answer_metrics(r, questions) for r in runs}
    agreement = None
    labels_path = Path(args.labels)
    if judge is not None and labels_path.exists():
        ran = {(qid, r.model) for r in runs for qid in r.answers}
        labels = [x for x in judge_mod.labels_for_runs(judge_mod.load_judge_labels(labels_path, allow_unreviewed=True),
                                                       ran) if x.reviewed and x.faithful is not None]
        verdicts = {(qid, r.model): (judge_mod.answer_hash(r.answers[qid]), v)
                    for r in runs for qid, v in r.verdicts.items()}
        if labels:
            summary, ignored = judge_mod.agreement(labels, verdicts)
            agreement = {**summary, "n_labels": len(labels) - ignored, "ignored": ignored}
    comparison = label = None
    if judge is not None and len(runs) >= 2:
        comparison = paired_mean_difference(faithful_values(runs[0]), faithful_values(runs[1]), "faithful")
        label = f"{runs[1].model} − {runs[0].model}"
    n = len([q for q in questions if not q.exclude])
    data = {
        "split": args.split, "n": n, "retriever": retriever.name, "judge": None if judge is None else args.judge,
        "agreement": None if agreement is None else {k: (v.model_dump() if hasattr(v, "model_dump") else v)
                                                     for k, v in agreement.items()},
        "comparison": {"label": label, **comparison.model_dump()} if comparison else None,
        "runs": {m: {k: v.model_dump() for k, v in ms.items()} for m, ms in metrics.items()},
        "failures": {r.model: r.failures for r in runs},
        "answers": {r.model: {qid: {"found": a.found, "faithful": r.verdicts[qid].faithful if qid in r.verdicts
                                    else None} for qid, a in r.answers.items()} for r in runs},
    }
    out = Path(args.out_dir)
    if args.check:
        diffs = diff_published(out / "respostas.json", data)
        for d in diffs:
            print(d)
        print("respostas: published numbers match" if not diffs else f"respostas: {len(diffs)} differences")
        return 1 if diffs else 0
    failed = {r.model: len(r.failures) for r in runs}
    for model, count in failed.items():
        print(f"{model}: {count} failed")
    if any(failed.values()) and not args.allow_failures:
        print("nothing published: a model failed on some questions (rerun, or pass --allow-failures)")
        return 1
    report = render_answer_report(metrics, agreement, comparison, label, n, args.split,
                                  None if judge is None else args.judge, retriever.name, failed)
    write_results(out, "respostas", report, data)
    if settings.langfuse_enabled and not args.no_langfuse:
        from langfuse import Langfuse

        from b3tx.eval.langfuse_rag import push_experiments

        items = {q.id: {"question": q.question, "kind": q.kind} for q in questions if not q.exclude}
        expected = {q.id: q.reference_answer for q in questions}
        push_experiments(Langfuse(), "answer-questions", items, expected, {
            r.model: {qid: (a.model_dump(mode="json"),
                            {"found": float(a.found)}
                            | ({"faithful": float(r.verdicts[qid].faithful)} if qid in r.verdicts else {}))
                      for qid, a in r.answers.items()} for r in runs})
        print("sent to Langfuse")
    for m, ms in metrics.items():
        print(m + ": " + " ".join(f"{k}={v.value:.2f}" for k, v in ms.items()))
    return 0


def cmd_judge_template(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.eval.judge import write_judge_template
    from b3tx.eval.run_answers import run_answer_eval
    from b3tx.llm import client

    by_id, questions, retriever = _answer_setup(args, settings)
    [run] = run_answer_eval(questions, [client.make_llm(settings, args.model)], None, retriever, by_id)
    write_judge_template(Path(args.out), list(run.answers.items()), by_id, n=args.n, seed=args.seed, force=args.force)
    print(f"labels={min(args.n, sum(a.found for a in run.answers.values()))} -> {args.out}")
    return 0


def _answer_args(p) -> None:
    p.add_argument("--retriever", help="default: hybrid:<EMBED_MODEL>")
    p.add_argument("--split", choices=["dev", "test"], default="test")
    p.add_argument("--chunks", default=str(CHUNKS_PATH))
    p.add_argument("--questions", default="eval/gold/questions.jsonl")
    p.add_argument("--vectors-dir")
    p.add_argument("--allow-unreviewed", action="store_true")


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
    p.add_argument("--retrievers", default=None, help="comma-separated; default bm25, vector and hybrid")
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
    p = sub.add_parser("eval-answers", help="answer the questions, judge the answers and write the report")
    _answer_args(p)
    p.add_argument("--models", default="qwen3-14b,openai/gpt-oss-20b")
    p.add_argument("--judge", default="mistral-small-3.2-24b-instruct-2506")
    p.add_argument("--allow-failures", action="store_true", help="publish even if some questions failed")
    p.add_argument("--no-judge", action="store_true", help="record the answers only (one model on the GPU at a time)")
    p.add_argument("--labels", default="eval/gold/judge_labels.jsonl")
    p.add_argument("--out-dir", default="docs/resultados")
    p.add_argument("--check", action="store_true", help="recompute and compare with the published respostas.json")
    p.add_argument("--no-langfuse", action="store_true")
    p.set_defaults(func=cmd_eval_answers)
    p = sub.add_parser("judge-template", help="sample answers for the hand labels that calibrate the judge")
    _answer_args(p)
    p.add_argument("--model", default="qwen3-14b")
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--seed", type=int, default=21)
    p.add_argument("--out", default="eval/gold/judge_labels.jsonl")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_judge_template)
