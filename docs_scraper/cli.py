"""Command-line interface.

Example:
    python -m docs_scraper.cli "machine learning lecture notes" --types pdf,image,ppt --max 10 --download
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

from .config import DEFAULT_DOWNLOAD_DIR, DEFAULT_ENGINES, FILE_TYPES
from .downloader import Downloader
from .query_loader import MAX_BATCH_QUERIES, load_queries_file
from .search import BlockedQueryError, Result, search, search_queries


def _save_results(results: list[Result], out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    rows = [r.to_dict() for r in results]
    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    with open(os.path.join(out_dir, "results.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(Result.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Search the web for files by keyword.")
    p.add_argument("keyword", nargs="?", default="",
                   help="what to search for, e.g. \"neural networks\"")
    p.add_argument("--queries-file",
                   help="JSON/CSV of queries from query_forge.py (batch mode); "
                        f"at most {MAX_BATCH_QUERIES} are run")
    p.add_argument("--types", default="pdf",
                   help=f"comma-separated: {','.join(FILE_TYPES)} or 'all' (default: pdf)")
    p.add_argument("--max", type=int, default=20, help="max results per type (default 20)")
    p.add_argument("--engines", default=DEFAULT_ENGINES, help="SearXNG engines for documents")
    p.add_argument("--download", action="store_true", help="download the files found")
    p.add_argument("--out", default=DEFAULT_DOWNLOAD_DIR, help="output folder")
    args = p.parse_args(argv)

    types = list(FILE_TYPES) if args.types == "all" else [t.strip() for t in args.types.split(",") if t.strip()]

    if not args.keyword and not args.queries_file:
        print("Error: give a keyword or --queries-file.", file=sys.stderr)
        return 1

    try:
        if args.queries_file:
            queries = load_queries_file(args.queries_file)
            capped = queries[:MAX_BATCH_QUERIES]
            print(f"Loaded {len(queries)} queries from {args.queries_file}; "
                  f"running {len(capped)} (cap {MAX_BATCH_QUERIES}).")
            results, skipped = search_queries(capped, types, args.max, args.engines)
            for msg in skipped:
                print(f"  Skipped {msg}")
        else:
            results = search(args.keyword, types, args.max, args.engines)
    except BlockedQueryError as exc:
        print(f"Blocked: {exc}", file=sys.stderr)
        return 2
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"\nFound {len(results)} results:")
    for r in results:
        print(f"  [{r.type:7}] {r.title[:60]:60} {r.url}")
    _save_results(results, args.out)
    print(f"Saved result lists to {os.path.join(args.out, 'results.json')} and results.csv")

    if args.download and results:
        print("\nDownloading...")

        def show(i: int, n: int, rec) -> None:
            detail = rec.path or rec.error or ""
            print(f"  ({i}/{n}) {rec.status:9} {detail}")

        records = Downloader(args.out).download_many(results, show)
        saved = sum(r.status == "saved" for r in records)
        print(f"Saved {saved} of {len(records)} files to {args.out}/ (see manifest.csv)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
