"""Command line: ``geo-gate check | rules | track | report | import-ga4 | serve | eval | mcp``."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__

DEFAULT_DB = os.environ.get("GEO_GATE_DB", "data/geo_gate.db")
DEFAULT_CONFIG = os.environ.get("GEO_GATE_CONFIG", "config/tracker.yaml")
DRAFT_SUFFIXES = (".md", ".markdown", ".html", ".htm")
_ICON = {"error": "ERROR", "warn": "WARN ", "info": "INFO "}


def _print_report(name: str, result: dict[str, Any], min_score: int | None) -> None:
    status = "PASS" if result["passed"] else "FAIL"
    suppressed = f", {result['suppressed']} suppressed" if result.get("suppressed") else ""
    print(
        f"\n{name}  score {result['score']}/100  {status} "
        f"({result['errors']} errors, {result['warnings']} warnings{suppressed}, "
        f"{result['word_count']} words)"
    )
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
    if min_score is not None and result["score"] < min_score:
        print(f"  score {result['score']} is below the minimum of {min_score}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        level = {"error": "error", "warn": "warning", "info": "notice"}
        for f in result["findings"]:
            msg = f"{f['message']} Fix: {f.get('fix', '')}".replace("\n", " ")
            line = f",line={f['line']}" if f.get("line") else ""
            print(f"::{level[f['severity']]} file={name}{line},title={f['check']}::{msg}")


def _expand(paths: list[str]) -> list[str]:
    """Files as given; folders become every draft inside them, in a stable order."""
    out: list[str] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            out += sorted(
                str(p)
                for p in path.rglob("*")
                if p.is_file() and p.suffix.lower() in DRAFT_SUFFIXES
            )
        else:
            out.append(raw)
    return out


def cmd_check(args: argparse.Namespace) -> int:
    from . import config
    from .service import check_content

    try:
        settings = config.load(args.settings)
    except config.ConfigError as exc:
        print(f"geo-gate settings: {exc}", file=sys.stderr)
        return 2
    fail_on = args.fail_on or settings.fail_on
    min_score = args.min_score if args.min_score is not None else settings.min_score
    fmt = "json" if args.json else args.format
    to_stdout = fmt != "text" and not args.output

    targets = [("url", u) for u in args.url or []] + [("file", p) for p in _expand(args.files)]
    if not targets:
        print("Give at least one file, folder or --url.", file=sys.stderr)
        return 2
    failed = False
    results: dict[str, dict[str, Any]] = {}
    for kind, target in targets:
        try:
            if kind == "url":
                result = check_content(url=target, use_llm=args.llm, settings=settings)
            else:
                text = Path(target).read_text(encoding="utf-8")
                doc_fmt = "html" if target.lower().endswith((".html", ".htm")) else "markdown"
                result = check_content(
                    content=text, fmt=doc_fmt, use_llm=args.llm, settings=settings
                )
        except (OSError, ValueError) as exc:
            print(f"{target}: {exc}", file=sys.stderr)
            failed = True
            continue
        results[target] = result
        blocking = result["errors"] + (result["warnings"] if fail_on == "warn" else 0)
        below = min_score is not None and result["score"] < min_score
        failed = failed or blocking > 0 or below
        if not to_stdout:
            _print_report(target, result, min_score)
        if args.db:
            from .store import Store

            store = Store(args.db)
            try:
                store.log_check(result, source=target)
            finally:
                store.close()

    if fmt != "text":
        if fmt == "sarif":
            from .sarif import to_sarif

            payload: Any = to_sarif(results)
        else:
            payload = results
        text = json.dumps(payload, indent=2)
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(f"\nWrote {fmt} for {len(results)} file(s) to {args.output}")
        else:
            print(text)
    return 1 if failed else 0


def cmd_rules(args: argparse.Namespace) -> int:
    from dataclasses import asdict

    from .rules import RULES

    if args.json:
        print(json.dumps([asdict(r) for r in RULES], indent=2))
        return 0
    width = max(len(r.id) for r in RULES)
    area = ""
    for rule in RULES:
        if rule.area != area:
            area = rule.area
            print(f"\n{area}")
        print(f"  {rule.id:<{width}}  {rule.severity:<5}  {rule.summary}")
    return 0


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


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    logging.getLogger("geo_gate").setLevel(logging.INFO)  # one access-log line per request
    serve(args.host, args.port, args.db, args.config)
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .evaluation import format_report, load_cases, run_eval

    cases = load_cases(args.cases)
    if args.limit:
        cases = cases[: args.limit]
    report = run_eval(cases)
    print(json.dumps(report.to_dict(), indent=2) if args.json else format_report(report))
    if args.min_f1 is not None and report.f1 < args.min_f1:
        print(f"F1 {report.f1:.2f} is below --min-f1 {args.min_f1:.2f}", file=sys.stderr)
        return 1
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    mcp_main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="geo-gate", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="Log progress (INFO level)")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="Check drafts, folders of drafts or live pages")
    c.add_argument("files", nargs="*", help="Markdown or HTML files, or folders of them")
    c.add_argument("--url", action="append", help="Check a live page (repeatable)")
    c.add_argument("--llm", action="store_true", help="Also run the Claude claim review")
    c.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    c.add_argument("--json", action="store_true", help=argparse.SUPPRESS)  # = --format json
    c.add_argument("-o", "--output", metavar="FILE", help="Write JSON or SARIF to a file")
    c.add_argument("--settings", metavar="FILE", help="geo-gate.toml or pyproject.toml to use")
    c.add_argument(
        "--fail-on", choices=["error", "warn"], help="What fails the check (default: error)"
    )
    c.add_argument(
        "--min-score", type=int, metavar="N", help="Also fail when a page scores below N (0-100)"
    )
    c.add_argument("--db", help="Also log results to this SQLite file")
    c.set_defaults(func=cmd_check)

    ru = sub.add_parser("rules", help="List every rule with its default severity")
    ru.add_argument("--json", action="store_true")
    ru.set_defaults(func=cmd_rules)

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

    s = sub.add_parser("serve", help="Serve the Try-it page, report and API locally")
    s.add_argument("--host", default="127.0.0.1", help="Use 0.0.0.0 in a container")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--db", default=DEFAULT_DB)
    s.add_argument("--config", default=DEFAULT_CONFIG, help="Tracker config for POST /track")
    s.set_defaults(func=cmd_serve)

    e = sub.add_parser("eval", help="Measure the claim review against labelled drafts")
    e.add_argument("--cases", default="evals/claims.yaml")
    e.add_argument("--limit", type=int, help="Only run the first N cases")
    e.add_argument("--min-f1", type=float, metavar="F", help="Fail when F1 is below F (0-1)")
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=cmd_eval)

    m = sub.add_parser("mcp", help="Run the MCP server over stdio")
    m.set_defaults(func=cmd_mcp)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    status: int = args.func(args)
    return status


if __name__ == "__main__":
    sys.exit(main())
