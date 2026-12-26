"""Command-line interface; started by scrape.py in the project root."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections import Counter

from .core.config import (
    CONFIG_FILE,
    DEFAULT_DOWNLOAD_DIR,
    DEFAULT_ENGINES,
    DEFAULT_LOG_DIR,
    DEFAULT_MAX_RESULTS,
    DEFAULT_TYPES,
    DOWNLOAD_BY_DEFAULT,
    DOWNLOAD_WORKERS,
    IMAGE_ENGINES,
    MAX_BATCH_QUERIES,
    PER_ENGINE,
    SEARCH_DELAY_SEC,
    SEARCH_WORKERS,
    SEARXNG_URL,
)
from .core.errors import SearxngUnavailableError
from .core.file_types import FILE_TYPES, parse_types
from .core.models import DownloadRecord, Result
from .core.runlog import logger, run_log
from .scraper import Scraper
from .search.query_loader import KEYWORD_FILE_EXTENSIONS, dedupe, load_queries_file
from .search.searxng import SearxngServer

EXAMPLES = """examples:
  python scrape.py "deep learning lecture notes"              all file types, downloaded
  python scrape.py "climate data" --types csv,excel --max 20
  python scrape.py "climate data" -t pdf --max 5 --per-engine --engines "google cse,yandex,duckduckgo"
  python scrape.py "neural networks" "data mining"            several keywords
  python scrape.py keywords.txt                               one keyword per line
  python scrape.py keywords.json                              ["keyword 1", "keyword 2"]
  python scrape.py "machine learning" --list-only             don't download

The defaults come from config.toml; options given here win for this run.
"""


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scrape.py", epilog=EXAMPLES,
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                description="Find and download files from the web by keyword.")
    p.add_argument("keywords", nargs="*", metavar="KEYWORD|FILE",
                   help="keywords (quote each one), or a .txt/.json/.csv file listing them")
    p.add_argument("-f", "--file", "--queries-file", action="append", default=[],
                   help="keyword file; same as naming it directly")
    p.add_argument("-t", "--types", default=",".join(DEFAULT_TYPES),
                   help=f"'all', or comma-separated: {','.join(FILE_TYPES)}")
    p.add_argument("-m", "--max", type=_positive_int, default=DEFAULT_MAX_RESULTS,
                   help="max results per keyword and type (default %(default)s)")
    p.add_argument("--per-engine", action=argparse.BooleanOptionalAction, default=PER_ENGINE,
                   help="take --max results from each engine instead of in total")
    p.add_argument("-w", "--workers", type=_positive_int, default=DOWNLOAD_WORKERS,
                   help="parallel downloads (default %(default)s)")
    p.add_argument("--list-only", dest="download", action="store_false", default=DOWNLOAD_BY_DEFAULT,
                   help="only list the links, don't download")
    p.add_argument("--download", action="store_true", default=DOWNLOAD_BY_DEFAULT,
                   help="download the files (on unless config.toml says otherwise)")
    p.add_argument("--list-engines", action="store_true",
                   help="show the search engine names you can use, and exit")
    p.add_argument("--max-keywords", type=_positive_int, default=MAX_BATCH_QUERIES,
                   help="run at most this many keywords (default %(default)s)")
    p.add_argument("--engines", default=DEFAULT_ENGINES,
                   help="SearXNG engines for documents, tried in order (default: %(default)s)")
    p.add_argument("--out", default=DEFAULT_DOWNLOAD_DIR, help="output folder (default: %(default)s)")
    p.add_argument("--logs", default=DEFAULT_LOG_DIR, help="log folder (default: %(default)s)")
    return p


def _collect_keywords(args: argparse.Namespace) -> list[str]:
    out: list[str] = []
    for item in args.keywords:
        if item.lower().endswith(KEYWORD_FILE_EXTENSIONS):
            out += load_queries_file(item)
        else:
            out.append(item)
    for path in args.file:
        out += load_queries_file(path)
    out = dedupe(out)
    if not out:
        raise ValueError("No keywords found. Give a keyword in quotes, or a .txt/.json/.csv file.")
    return out


def _summary(types: list[str], results: list[Result], records: list[DownloadRecord]) -> list[str]:
    saved = [r for r in records if r.saved]

    def row(name: str, n_found: object, n_saved: object) -> str:
        return f"{name:20}{n_found:>7}" + (f"{n_saved:>7}" if records else "")

    found_by, saved_by = Counter(r.type for r in results), Counter(r.type for r in saved)
    lines = ["", row("type", "found", "saved")]
    lines += [row(t, found_by[t], saved_by[t]) for t in types]
    lines.append(row("TOTAL", len(results), len(saved)))
    if results:
        found_by, saved_by = Counter(r.engine for r in results), Counter(r.engine for r in saved)
        lines += ["", row("engine", "found", "saved")]
        lines += [row(e, n, saved_by[e]) for e, n in found_by.most_common()]
    problems = Counter(r.explanation for r in records if not r.saved)
    if problems:
        lines += ["", "Files not saved:"]
        lines += [f"  {n:3} x {why}" for why, n in problems.most_common()]
    return lines


def _run(args: argparse.Namespace) -> int:
    def say(message: str) -> None:
        """Show on screen and keep in the log."""
        print(message)
        logger.info(message)

    logger.info("SETTINGS | from %s plus command line | max per keyword and type: %d | engines: %s | "
                "image engines: %s | search workers: %d, delay %ss | download: %s, workers: %d | "
                "output: %s | SearXNG: %s", CONFIG_FILE if CONFIG_FILE.exists() else "built-in defaults",
                args.max, args.engines, IMAGE_ENGINES, SEARCH_WORKERS, SEARCH_DELAY_SEC,
                args.download, args.workers, args.out, SEARXNG_URL)
    if args.list_engines:
        with SearxngServer(say) as server:
            engines = server.engines()
        for title, wanted in (("documents (engines)", "general"), ("images (image_engines)", "images")):
            print(f"\nFor {title}:")
            print("  " + ", ".join(sorted(e for e, cats in engines.items() if wanted in cats)))
        return 0

    types = parse_types(args.types)
    keywords = _collect_keywords(args)
    say(f"{len(keywords)} keyword(s), file types: {', '.join(types)}")
    if len(keywords) > args.max_keywords:
        logger.warning("Only the first %d of %d keywords will run; raise --max-keywords to run more.",
                       args.max_keywords, len(keywords))
        keywords = keywords[:args.max_keywords]

    scraper = Scraper(args.out, args.engines, args.workers, say)
    results, skipped = scraper.search(keywords, types, args.max, args.per_engine)
    if len(skipped) == len(keywords):
        print("Every keyword was refused or skipped, so nothing was searched.", file=sys.stderr)
        return 2

    records: list[DownloadRecord] = []
    if not args.download:
        for r in results:
            print(f"  [{r.type:8}] [{r.engine}] {r.title[:60]:60} {r.url}")
        scraper.record_links(results)
    elif results:
        print(f"\nDownloading {len(results)} files...")

        def show(i: int, n: int, rec: DownloadRecord) -> None:
            print(f"  ({i}/{n}) {rec.status:9} [{rec.engine}] {rec.path or f'{rec.url[:80]} - {rec.explanation}'}")

        records = scraper.download(results, show)

    for line in _summary(types, results, records):
        say(line)
    if not results:
        say("Nothing was found. Try a broader keyword; the log shows how each engine answered.")
    print(f"\nLinks:  {scraper.links_file}")
    if records:
        print(f"Files:  {args.out}{os.sep}  (details in manifest.csv)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.keywords and not args.file and not args.list_engines:
        parser.print_help()
        return 1
    # Titles contain any script or emoji; the Windows console may not be able to show them.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    console = logging.StreamHandler(sys.stdout)  # warnings are shown as they happen; errors are summarised
    console.setLevel(logging.WARNING)
    console.addFilter(lambda rec: rec.levelno == logging.WARNING and rec.threadName[:8] != "download")
    console.setFormatter(logging.Formatter("  ! %(message)s"))
    logger.addHandler(console)
    log_path = ""
    try:
        with run_log(" ".join(argv if argv is not None else sys.argv[1:]), args.logs) as log_path:
            try:
                return _run(args)
            except SearxngUnavailableError as exc:
                logger.error("%s", exc)
                print(f"\nError: {exc}", file=sys.stderr)
                return 3
            except (ValueError, OSError) as exc:
                logger.error("%s", exc, exc_info=True)
                print(f"\nError: {exc}", file=sys.stderr)
                return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    finally:
        logger.removeHandler(console)
        if log_path:
            print(f"Log:    {log_path}")
