"""Command line: b3tx fetch-index | fetch-docs | extract | fetch-treasury |
debt-review-template | spreads | gold-template | eval-extraction."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from b3tx.companies import COMPANIES
from b3tx.config import Settings, load_settings
from b3tx.cvm.documents import USER_AGENT, DownloadResult, download_document
from b3tx.cvm.index import download_index, load_filings
from b3tx.eval.gold import load_gold, select_gold_sample, write_gold_template
from b3tx.eval.report import render_report
from b3tx.eval.run_extraction import run_extraction_eval
from b3tx.eval.scoring import paired_difference
from b3tx.extract.pipeline import extract_document, extract_document_v1
from b3tx.extract.schemas import DebtIssuance
from b3tx.llm.client import make_llm
from b3tx.pdf import extract_pages
from b3tx.spread import DebtReview, SpreadPoint, debt_spreads, load_debt_reviews
from b3tx.store import Store
from b3tx.treasury import TREASURY_URL, load_ntnb

DOWNLOAD_PAUSE_S = 1.0
DEBT_REVIEW_PATH = Path("eval/gold/debt_review.jsonl")
SPREADS_PATH = Path("docs/resultados/spreads.csv")
GOLD_PATH = Path("eval/gold/extraction.jsonl")
RESULTS_DIR = Path("docs/resultados")


def http_client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT})


def _store(settings: Settings) -> Store:
    return Store(settings.data_dir / "b3tx.duckdb")


def _years(text: str) -> list[int]:
    first, _, last = text.partition("-")
    return list(range(int(first), int(last or first) + 1))


def cmd_fetch_index(args: argparse.Namespace, settings: Settings) -> int:
    dest = settings.data_dir / "cvm" / "index"
    with http_client() as client:
        this_year = date.today().year
        paths = [download_index(year, dest, client, refresh=year >= this_year) for year in _years(args.years)]
    filings = load_filings(paths, COMPANIES)
    store = _store(settings)
    store.upsert_filings(filings)
    store.close()
    print(f"filings={len(filings)}")
    return 0


def cmd_fetch_docs(args: argparse.Namespace, settings: Settings) -> int:
    dest = settings.data_dir / "cvm" / "docs"
    store = _store(settings)
    done = store.downloaded_ok() & store.filings_with_pages()
    downloaded = failed = 0
    with http_client() as client:
        for filing in store.filings():
            if filing.id in done:
                continue
            fresh = not (dest / f"{filing.id}.pdf").exists()
            result = download_document(filing, dest, client)
            pages = None
            if result.ok and result.path is not None:
                try:
                    pages = extract_pages(result.path)
                except Exception as exc:  # a body that starts like a PDF but cannot be read
                    result.path.unlink(missing_ok=True)
                    result = DownloadResult(filing_id=filing.id, path=None, ok=False,
                                            error=f"unreadable PDF: {type(exc).__name__}")
            store.save_download(result)
            if pages is not None:
                store.save_pages(filing.id, pages)
                downloaded += 1
            else:
                failed += 1
                print(f"failed {filing.id}: {result.error}")
            if fresh:
                time.sleep(DOWNLOAD_PAUSE_S)
    store.close()
    print(f"downloaded={downloaded} failed={failed}")
    return 0


def cmd_extract(args: argparse.Namespace, settings: Settings) -> int:
    model = args.model or settings.model
    llm = make_llm(settings, model)
    run = extract_document if args.schema == "v2" else extract_document_v1
    store = _store(settings)
    with_pages = store.filings_with_pages()
    already = store.extracted(model, args.schema)
    selected = [f for f in store.filings() if f.id in with_pages]
    if args.only:
        wanted = set(args.only)
        selected = [f for f in selected if f.id in wanted or f.protocol in wanted]
    else:
        selected = [f for f in selected if f.id not in already]
    ok = failed = events = 0
    for n, filing in enumerate(selected, start=1):
        started = time.monotonic()
        try:
            found = run(filing, store.pages(filing.id), llm, model)
        except Exception as exc:  # one bad document must not stop the batch
            failed += 1
            print(f"[{n}/{len(selected)}] failed {filing.id}: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        store.replace_document_events(filing.id, model, args.schema, found)
        ok += 1
        events += len(found)
        print(f"[{n}/{len(selected)}] {filing.id} events={len(found)} {time.monotonic() - started:.1f}s")
    store.close()
    print(f"extracted={ok} failed={failed} events={events}")
    return 1 if failed else 0


def _treasury_csv(settings: Settings) -> Path:
    return settings.data_dir / "tesouro" / "PrecoTaxaTesouroDireto.csv"


def cmd_fetch_treasury(args: argparse.Namespace, settings: Settings) -> int:
    path = _treasury_csv(settings)
    if path.exists() and not args.refresh:
        print(f"already downloaded: {path}")
        return 0
    with http_client() as client:
        response = client.get(TREASURY_URL, follow_redirects=True, timeout=300)
        response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    print(f"saved {path} ({len(response.content) // 1024} KiB)")
    return 0


def cmd_debt_review_template(args: argparse.Namespace, settings: Settings) -> int:
    """Write one line per extracted debt series, keeping lines already reviewed."""
    out = Path(args.out)
    existing = load_debt_reviews(out)
    store = _store(settings)
    events = store.events(model=args.model or settings.model)
    store.close()
    reviews = dict(existing)
    for ev in events:
        if isinstance(ev.details, DebtIssuance):
            for i, series in enumerate(ev.details.series):
                key = (ev.filing_id, ev.index, i)
                if key not in reviews:
                    reviews[key] = DebtReview(filing_id=ev.filing_id, event_index=ev.index, series_index=i,
                                              issue_number=ev.details.issue_number, verified=False, corrected=series)
                elif reviews[key].issue_number is None:  # older reviews: record which issue they were made for
                    reviews[key] = reviews[key].model_copy(update={"issue_number": ev.details.issue_number})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(r.model_dump_json() + "\n" for _, r in sorted(reviews.items())), encoding="utf-8")
    print(f"series={len(reviews)} new={len(reviews) - len(existing)} -> {out}")
    return 0


def cmd_spreads(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    events = store.events(model=args.model or settings.model)
    filings = {f.id: f for f in store.filings()}
    store.close()
    points = debt_spreads(events, filings, load_ntnb(_treasury_csv(settings)), load_debt_reviews(Path(args.reviews)))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(SpreadPoint.model_fields))
        writer.writeheader()
        for p in points:
            writer.writerow(p.model_dump())
    print(f"points={len(points)} verified={sum(p.verified for p in points)} -> {out}")
    return 0


def cmd_app_snapshot(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.app.snapshot import AppData, ntnb_monthly, read_spreads, timeline_events, write_app_snapshot

    store = _store(settings)
    events = timeline_events(store.events(model=args.model), {f.id: f for f in store.filings()}, args.model)
    store.close()
    data = AppData(events=events, ntnb=ntnb_monthly(load_ntnb(_treasury_csv(settings))),
                   spreads=read_spreads(Path(args.spreads)))
    write_app_snapshot(Path(args.out), data)
    print(f"events={len(data.events)} ntnb_months={len(data.ntnb)} spreads={len(data.spreads)} -> {args.out}")
    return 0


def cmd_serve(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.app.main import run

    run(port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_mcp(args: argparse.Namespace, settings: Settings) -> int:
    from b3tx.app.mcp_server import create_server
    from b3tx.app.snapshot import load_app_snapshot
    from b3tx.rag.chunks import CHUNKS_PATH, SNAPSHOT_DIR, load_chunks

    create_server(load_app_snapshot(SNAPSHOT_DIR), load_chunks(CHUNKS_PATH)).run("stdio")
    return 0


def cmd_gold_template(args: argparse.Namespace, settings: Settings) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"{out} already exists and may hold a hand review; use --force to replace it")
        return 1
    store = _store(settings)
    with_pages = store.filings_with_pages()
    sample = select_gold_sample([f for f in store.filings() if f.id in with_pages], n=args.n, seed=args.seed)
    events: dict[str, list] = {}
    for ev in store.events(model=args.model or settings.model):
        events.setdefault(ev.filing_id, []).append(ev)
    store.close()
    write_gold_template(sample, events, out)
    print(f"documents={len(sample)} prefilled={sum(f.id in events for f in sample)} -> {out}")
    return 0


def cmd_eval_extraction(args: argparse.Namespace, settings: Settings) -> int:
    """The first model runs every schema asked for (the v1 x v2 comparison); the others run v2 only."""
    gold = load_gold(Path(args.gold), allow_unreviewed=args.allow_unreviewed)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    schemas = [s.strip() for s in args.schemas.split(",") if s.strip()]
    store = _store(settings)
    filings = {f.id: f for f in store.filings()}
    timed = settings.llm_cache_mode != "replay"
    results = []
    for i, model in enumerate(models):
        results += run_extraction_eval(store, gold, filings, lambda m: make_llm(settings, m), [model],
                                       schemas if i == 0 else ["v2"], timed=timed)
    store.close()
    by_label = {r.label: r for r in results}
    main_v1, main_v2 = by_label.get(f"{models[0]} · v1"), by_label.get(f"{models[0]} · v2")
    comparison = paired_difference(main_v1.scores, main_v2.scores, "field_accuracy") if main_v1 and main_v2 else None
    latency = {r.label: r.latency_s for r in results if r.latency_s is not None}
    report = render_report({r.label: r.summary for r in results}, comparison, latency, n_docs=len(gold),
                           comparison_model=models[0])
    if args.allow_unreviewed:
        report = report.replace("\n", "\n\n> Prévia: gabarito ainda não revisado à mão.\n", 1)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "extracao.md").write_text(report, encoding="utf-8")
    data = {
        "n_docs": len(gold),
        "reviewed": not args.allow_unreviewed,
        "comparison": comparison.model_dump() if comparison else None,
        "runs": {r.label: {"summary": {k: v.model_dump() for k, v in r.summary.items()}, "latency_s": r.latency_s,
                           "failures": r.failures} for r in results},
    }
    (out / "extracao.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if settings.langfuse_enabled and not args.no_langfuse:
        from langfuse import Langfuse

        from b3tx.eval.langfuse_push import push_to_langfuse

        push_to_langfuse(Langfuse(), gold, results)
        print("sent to Langfuse")
    for r in results:
        print(f"{r.label}: field_accuracy={r.summary['field_accuracy'].value:.2f} failures={len(r.failures)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="b3tx", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("fetch-index", help="download the CVM IPE index and keep the target filings")
    p.add_argument("--years", default=f"2019-{date.today().year}")
    p.set_defaults(func=cmd_fetch_index)
    p = sub.add_parser("fetch-docs", help="download each filing's PDF and store its text")
    p.set_defaults(func=cmd_fetch_docs)
    p = sub.add_parser("extract", help="extract events with the local model")
    p.add_argument("--model")
    p.add_argument("--schema", choices=["v1", "v2"], default="v2")
    p.add_argument("--only", nargs="+", help="filing ids or protocols (runs them again)")
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("fetch-treasury", help="download the Tesouro Direto rates CSV")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=cmd_fetch_treasury)
    p = sub.add_parser("debt-review-template", help="write the debt series for hand review")
    p.add_argument("--model")
    p.add_argument("--out", default=str(DEBT_REVIEW_PATH))
    p.set_defaults(func=cmd_debt_review_template)
    p = sub.add_parser("spreads", help="debt rate of each series against the nearest NTN-B")
    p.add_argument("--model")
    p.add_argument("--reviews", default=str(DEBT_REVIEW_PATH))
    p.add_argument("--out", default=str(SPREADS_PATH))
    p.set_defaults(func=cmd_spreads)
    p = sub.add_parser("app-snapshot", help="freeze the screen data (events, monthly NTN-B, spreads) into snapshot/")
    p.add_argument("--model", default="qwen3-14b")
    p.add_argument("--spreads", default=str(SPREADS_PATH))
    p.add_argument("--out", default="snapshot")
    p.set_defaults(func=cmd_app_snapshot)
    p = sub.add_parser("serve", help="open the screen with the local model (LLM_CACHE_MODE decides the recordings)")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(func=cmd_serve)
    p = sub.add_parser("mcp", help="MCP server on stdio: search_documents, list_events, debt_spread")
    p.set_defaults(func=cmd_mcp)
    p = sub.add_parser("gold-template", help="write the gold-set sample, pre-filled with the model's events")
    p.add_argument("--model")
    p.add_argument("--n", type=int, default=40)
    p.add_argument("--seed", type=int, default=21)
    p.add_argument("--out", default=str(GOLD_PATH))
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_gold_template)
    p = sub.add_parser("eval-extraction", help="score the extraction against the gold set and write the report")
    p.add_argument("--models", default="qwen3-14b,openai/gpt-oss-20b")
    p.add_argument("--schemas", default="v1,v2")
    p.add_argument("--gold", default=str(GOLD_PATH))
    p.add_argument("--out-dir", default=str(RESULTS_DIR))
    p.add_argument("--allow-unreviewed", action="store_true", help="preview run before the gold set is reviewed")
    p.add_argument("--no-langfuse", action="store_true")
    p.set_defaults(func=cmd_eval_extraction)
    from b3tx.rag.cli import register

    register(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args, load_settings())


if __name__ == "__main__":
    sys.exit(main())
