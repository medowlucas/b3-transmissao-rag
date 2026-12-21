"""Command line: b3tx fetch-index | fetch-docs | extract."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date

import httpx

from b3tx.companies import COMPANIES
from b3tx.config import Settings, load_settings
from b3tx.cvm.documents import USER_AGENT, download_document
from b3tx.cvm.index import download_index, load_filings
from b3tx.extract.pipeline import extract_document, extract_document_v1
from b3tx.llm.client import make_llm
from b3tx.pdf import extract_pages
from b3tx.store import Store

DOWNLOAD_PAUSE_S = 1.0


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
        paths = [download_index(year, dest, client) for year in _years(args.years)]
    filings = load_filings(paths, COMPANIES)
    store = _store(settings)
    store.upsert_filings(filings)
    store.close()
    print(f"filings={len(filings)}")
    return 0


def cmd_fetch_docs(args: argparse.Namespace, settings: Settings) -> int:
    dest = settings.data_dir / "cvm" / "docs"
    store = _store(settings)
    done = store.downloaded_ok()
    downloaded = failed = 0
    with http_client() as client:
        for filing in store.filings():
            if filing.id in done:
                continue
            fresh = not (dest / f"{filing.id}.pdf").exists()
            result = download_document(filing, dest, client)
            store.save_download(result)
            if result.ok and result.path is not None:
                store.save_pages(filing.id, extract_pages(result.path))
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args, load_settings())


if __name__ == "__main__":
    sys.exit(main())
