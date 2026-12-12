"""Command line: ``content-loop index | detect | refresh | link``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .embeddings import make_embedder
from .gsc import DecayThresholds, SearchConsole, detect_decay, parse_rows, rolling_windows
from .llm import AnthropicLLM
from .loop import ContentLoop
from .serp import Serper
from .store import JsonStore


def _loop(args: argparse.Namespace, serp: bool = False, llm: bool = True) -> ContentLoop:
    return ContentLoop(
        content_dir=Path(args.content_dir),
        base_url=args.base_url,
        store=JsonStore(args.store),
        embedder=make_embedder(args.embedder),
        serp=Serper() if serp else None,
        llm=AnthropicLLM() if llm and not args.no_llm else None,
        link_threshold=args.threshold,
    )


def _rows(args: argparse.Namespace):  # type: ignore[no-untyped-def]
    if args.gsc_export:
        cur, prev = (json.loads(Path(p).read_text("utf-8")) for p in args.gsc_export)
        return parse_rows(cur.get("rows", cur)), parse_rows(prev.get("rows", prev))
    gsc = SearchConsole()
    cur_w, prev_w = rolling_windows(args.days, year_over_year=args.yoy)
    return gsc.query(args.site, cur_w), gsc.query(args.site, prev_w)


def cmd_index(args: argparse.Namespace) -> int:
    loop = _loop(args, llm=False)
    n = loop.index()
    loop.store.save()  # type: ignore[attr-defined]
    print(f"indexed {n} new or changed article(s); store: {args.store}")
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    cur, prev = _rows(args)
    findings = detect_decay(cur, prev, DecayThresholds())
    for f in findings:
        print(f"{f.url}\n  {f.kind}: {f.reason}")
        for q in f.queries:
            print(f"  - {q.query}: clicks {q.previous.clicks:.0f} -> {q.current.clicks:.0f}")
    print(f"\n{len(findings)} decaying URL(s)")
    return 1 if findings and args.fail_on_decay else 0


def cmd_refresh(args: argparse.Namespace) -> int:
    loop = _loop(args, serp=not args.gsc_export or args.live_serp)
    loop.index()
    cur, prev = _rows(args)
    results = loop.refresh(cur, prev, apply=args.apply)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for r in results:
        label = r.finding.url
        if r.cannibalization:
            print(f"{label}\n  ! {r.cannibalization}")
        elif r.review:
            name = (r.source.stem if r.source else "page") + ".review.md"
            (out / name).write_text(r.review, "utf-8")
            (out / name.replace(".review.md", ".patch")).write_text(r.diff, "utf-8")
            print(f"{label}\n  {len(r.edits)} edit(s), {len(r.skipped)} skipped -> {out / name}")
            for s in r.links:
                print(f"  link ({s.direction}): {s.source_url} -> {s.target_url} [{s.anchor}]")
        else:
            print(f"{label}\n  {r.note}")
    loop.store.save()  # type: ignore[attr-defined]
    return 0


def cmd_link(args: argparse.Namespace) -> int:
    loop = _loop(args)
    loop.index()
    suggestions = loop.link_file(Path(args.file))
    for s in suggestions:
        print(f"[{s.direction}] {s.source_url} -> {s.target_url}  score {s.score:.2f}")
        print(f"  - {s.before}\n  + {s.after}\n")
    if not suggestions:
        print("no link suggestions above the threshold")
    if args.apply:
        for p in loop.write_link_changes(suggestions):
            print(f"updated {p}")
    loop.store.save()  # type: ignore[attr-defined]
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="content-loop", description=__doc__)
    p.add_argument("--version", action="version", version=f"content-loop {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--content-dir", default="content", help="Markdown/MDX source folder")
        sp.add_argument("--base-url", default="", help="live site origin, e.g. https://example.com")
        sp.add_argument("--store", default=".content-loop/store.json")
        sp.add_argument("--embedder", choices=["hashing", "openai"], default="openai")
        sp.add_argument("--threshold", type=float, default=0.78, help="link cosine threshold")
        sp.add_argument("--no-llm", action="store_true", help="heuristics only, no Claude calls")

    def gsc(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--site", help="Search Console property, e.g. sc-domain:example.com")
        sp.add_argument("--days", type=int, default=30)
        sp.add_argument("--yoy", action="store_true", help="compare with the same days last year")
        sp.add_argument("--gsc-export", nargs=2, metavar=("CURRENT", "PREVIOUS"))

    s = sub.add_parser("index", help="embed every article into the vector store")
    common(s)
    s.set_defaults(fn=cmd_index)

    s = sub.add_parser("detect", help="list decaying URLs and their declining queries")
    gsc(s)
    s.add_argument("--fail-on-decay", action="store_true")
    s.set_defaults(fn=cmd_detect)

    s = sub.add_parser("refresh", help="draft surgical updates for decaying URLs")
    common(s)
    gsc(s)
    s.add_argument("--apply", action="store_true", help="write edits, then run the linking agent")
    s.add_argument("--live-serp", action="store_true", help="use Serper even with --gsc-export")
    s.add_argument("--out", default=".content-loop/review")
    s.set_defaults(fn=cmd_refresh)

    s = sub.add_parser("link", help="suggest internal links for a new or updated draft")
    common(s)
    s.add_argument("file")
    s.add_argument("--apply", action="store_true", help="write the links into the Markdown files")
    s.set_defaults(fn=cmd_link)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in ("detect", "refresh") and not (args.site or args.gsc_export):
        print("error: give --site or --gsc-export", file=sys.stderr)
        return 2
    try:
        return int(args.fn(args))
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
