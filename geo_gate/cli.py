"""Command line: ``geo-gate check | track | report | import-ga4 | mcp``."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

DEFAULT_DB = os.environ.get("GEO_GATE_DB", "data/geo_gate.db")
DEFAULT_CONFIG = os.environ.get("GEO_GATE_CONFIG", "config/tracker.yaml")
_ICON = {"error": "ERROR", "warn": "WARN ", "info": "INFO "}


def _print_report(name: str, result: dict) -> None:
    status = "PASS" if result["passed"] else "FAIL"
    print(f"\n{name}  score {result['score']}/100  {status} "
          f"({result['errors']} errors, {result['warnings']} warnings, "
          f"{result['word_count']} words)")
    for f in result["findings"]:
        where = f"line {f['line']}: " if f.get("line") else ""
        print(f"  {_ICON[f['severity']]} {f['check']:<24} {where}{f['message']}")
        if f.get("fix"):
            print(f"        fix: {f['fix']}")
    review = result.get("claim_review")
    if review:
        if review.get("error"):
            print(f"  claim review did not run: {review['error']}")
        elif review.get("summary"):
            print(f"  claim review: {review['summary']}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        level = {"error": "error", "warn": "warning", "info": "notice"}
        for f in result["findings"]:
            msg = f"{f['message']} Fix: {f.get('fix', '')}".replace("\n", " ")
            line = f",line={f['line']}" if f.get("line") else ""
            print(f"::{level[f['severity']]} file={name}{line},title={f['check']}::{msg}")


def cmd_check(args: argparse.Namespace) -> int:
    from .service import check_content

    targets = [("url", u) for u in args.url or []] + [("file", p) for p in args.files]
    if not targets:
        print("Give at least one file or --url.", file=sys.stderr)
        return 2
    failed = False
    results = {}
    for kind, target in targets:
        try:
            if kind == "url":
                result = check_content(url=target, use_llm=args.llm)
            else:
                text = Path(target).read_text(encoding="utf-8")
                fmt = "html" if target.lower().endswith((".html", ".htm")) else "markdown"
                result = check_content(content=text, fmt=fmt, use_llm=args.llm)
        except (OSError, ValueError) as exc:
            print(f"{target}: {exc}", file=sys.stderr)
            failed = True
            continue
        results[target] = result
        blocking = result["errors"] + (result["warnings"] if args.fail_on == "warn" else 0)
        below = args.min_score is not None and result["score"] < args.min_score
        failed = failed or blocking > 0 or below
        if not args.json:
            _print_report(target, result)
            if below:
                print(f"  score {result['score']} is below --min-score {args.min_score}")
        if args.db:
            from .store import Store

            store = Store(args.db)
            store.log_check(result)
            store.close()
    if args.json:
        print(json.dumps(results, indent=2))
    return 1 if failed else 0


def cmd_track(args: argparse.Namespace) -> int:
    from .llm import LLMError
    from .store import Store
    from .visibility import load_config, run_tracker

    config = load_config(args.config)
    store = Store(args.db)
    try:
        run_id = run_tracker(config, store, limit=args.limit)
    except LLMError as exc:
        print(f"Tracker failed: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()
    print(f"Run {run_id} saved to {args.db}. Next: geo-gate report")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from .report import build_report, to_html, to_markdown
    from .store import Store

    store = Store(args.db)
    data = build_report(store)
    store.close()
    out = to_html(data) if args.format == "html" else to_markdown(data)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        sys.stdout.write(out)
    return 0


def cmd_import_ga4(args: argparse.Namespace) -> int:
    from . import ga4
    from .store import Store

    if bool(args.csv) == bool(args.property):
        print("Give a CSV file or --property, not both.", file=sys.stderr)
        return 2
    rows = ga4.read_csv(args.csv) if args.csv else ga4.fetch_api(args.property, args.days)
    store = Store(args.db)
    try:
        n = store.upsert_ga4(rows)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        store.close()
    print(f"Imported {n} GA4 rows into {args.db}")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    mcp_main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="geo-gate", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="Check drafts or live pages before publishing")
    c.add_argument("files", nargs="*", help="Markdown or HTML files")
    c.add_argument("--url", action="append", help="Check a live page (repeatable)")
    c.add_argument("--llm", action="store_true", help="Also run the Claude claim review")
    c.add_argument("--json", action="store_true", help="Print JSON instead of text")
    c.add_argument("--fail-on", choices=["error", "warn"], default="error")
    c.add_argument("--min-score", type=int, metavar="N",
                   help="Also fail when a page scores below N (0-100)")
    c.add_argument("--db", help="Also log results to this SQLite file")
    c.set_defaults(func=cmd_check)

    t = sub.add_parser("track", help="Ask AI search the buyer questions and store the answers")
    t.add_argument("--config", default=DEFAULT_CONFIG)
    t.add_argument("--db", default=DEFAULT_DB)
    t.add_argument("--limit", type=int, help="Only ask the first N prompts (for testing)")
    t.set_defaults(func=cmd_track)

    r = sub.add_parser("report", help="Build the weekly report")
    r.add_argument("--db", default=DEFAULT_DB)
    r.add_argument("--format", choices=["md", "html"], default="md")
    r.add_argument("--out", help="Write to a file instead of stdout")
    r.set_defaults(func=cmd_report)

    g = sub.add_parser("import-ga4", help="Load GA4 traffic from a CSV export or the Data API")
    g.add_argument("csv", nargs="?", help="GA4 CSV export")
    g.add_argument("--property", help="GA4 property ID (uses the Data API)")
    g.add_argument("--days", type=int, default=28)
    g.add_argument("--db", default=DEFAULT_DB)
    g.set_defaults(func=cmd_import_ga4)

    m = sub.add_parser("mcp", help="Run the MCP server over stdio")
    m.set_defaults(func=cmd_mcp)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
