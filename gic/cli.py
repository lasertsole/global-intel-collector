"""Command-line entry point for the global intelligence collector."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .classify import RuleEngine, SEVERITY_ORDER
from .fetch import fetch_many, fetch_one
from .model import Item, RunResult
from .parse import parse_feed
from .report import write_json, write_markdown
from .store import SeenStore, item_fingerprint

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "config" / "sources.json"
RULES_PATH = ROOT / "config" / "rules.json"
DATA_DIR = ROOT / "data"


def _load_json(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads("\n".join(line for line in text.splitlines() if not line.strip().startswith("//")))


def load_sources(path: Path = SOURCES_PATH) -> list[dict]:
    data = _load_json(path)
    return [s for s in data.get("sources", []) if s.get("enabled", True)]


def load_rules(path: Path = RULES_PATH) -> RuleEngine:
    return RuleEngine(_load_json(path))


def collect(args: argparse.Namespace) -> int:
    sources = load_sources(Path(args.sources) if args.sources else SOURCES_PATH)
    rules = load_rules(Path(args.rules) if args.rules else RULES_PATH)
    if args.only:
        wanted = {s.strip() for s in args.only.split(",")}
        sources = [s for s in sources if s["id"] in wanted]
    if not sources:
        print("[gic] no enabled sources selected", file=sys.stderr)
        return 2

    print(f"[gic] fetching {len(sources)} sources ...", flush=True)
    results = fetch_many(
        sources,
        timeout=args.timeout,
        workers=args.workers,
        use_proxy=not args.no_proxy,
        retries=args.retries,
        retry_delay=args.retry_delay,
    )

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.hours) if args.hours else None
    store = SeenStore(DATA_DIR / "seen.sqlite3")

    items: list[Item] = []
    stats: dict[str, dict[str, int | str]] = {}
    seen_before = 0
    fingerprints_in_batch: set[str] = set()
    duplicates_in_batch = 0

    for source, fetched in zip(sources, results):
        if fetched.status != "ok" or not fetched.body:
            stats[source["id"]] = {
                "status": fetched.status,
                "count": 0,
                "note": fetched.error,
            }
            print(f"[gic] ! {source['id']}: {fetched.status} {fetched.error}", flush=True)
            continue

        parsed = parse_feed(fetched.body, source)
        kept = 0
        for item in parsed:
            if cutoff and item.published and item.published < cutoff:
                continue
            rules.classify(item)
            fingerprint = item_fingerprint(item)
            if fingerprint in fingerprints_in_batch:
                duplicates_in_batch += 1
                continue
            fingerprints_in_batch.add(fingerprint)
            if args.skip_seen and store.is_seen(fingerprint):
                seen_before += 1
                continue
            items.append(item)
            kept += 1
        stats[source["id"]] = {"status": "ok", "count": kept, "note": f"parsed {len(parsed)}"}
        print(f"[gic]   {source['id']}: {kept} new / {len(parsed)} parsed", flush=True)

    run = RunResult(
        started_at=now,
        items=items,
        source_stats=stats,
        seen_before=seen_before,
        duplicates_in_batch=duplicates_in_batch,
    )

    stamp = now.strftime("%Y%m%d_%H%M")
    json_path = Path(args.output_dir) / f"intel_{stamp}.json" if args.output_dir else DATA_DIR / f"intel_{stamp}.json"
    md_path = json_path.with_suffix(".md")
    write_json(run, json_path)
    write_markdown(run, md_path, top=args.top)

    if not args.skip_seen:
        store.mark_many([(item_fingerprint(i), i.title, i.url) for i in items])

    items_sorted = sorted(
        items,
        key=lambda i: (SEVERITY_ORDER.get(i.severity, 9), -i.score),
    )
    print(f"\n[gic] collected {len(items)} items; seen-before {seen_before}; in-batch dupes {duplicates_in_batch}")
    for item in items_sorted[: args.show]:
        print(f"  [{item.severity:8s} {item.score:2d}] {item.title[:100]}  ({item.source_id})")
    print(f"[gic] JSON: {json_path}")
    print(f"[gic] MD:   {md_path}")
    return 0


def check_sources(args: argparse.Namespace) -> int:
    sources = load_sources(Path(args.sources) if args.sources else SOURCES_PATH)
    failed = 0
    for source in sources:
        result = fetch_one(
            source["id"],
            source["url"],
            timeout=args.timeout,
            use_proxy=not args.no_proxy,
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
        parsed = len(parse_feed(result.body, source)) if result.body else 0
        print(f"{source['id']:20s} {result.status:10s} items={parsed:3d} {source['name']}")
        if result.status != "ok" or parsed == 0:
            failed += 1
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gic",
        description="Global Intel Collector — rule-based, no AI, RSS headlines only.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    collect_p = sub.add_parser("collect", help="fetch, classify, dedupe and write reports")
    collect_p.add_argument("--hours", type=float, default=48, help="only keep items published within N hours (0 = all)")
    collect_p.add_argument("--only", help="comma-separated source ids")
    collect_p.add_argument("--timeout", type=float, default=20.0)
    collect_p.add_argument("--retries", type=int, default=2, help="extra attempts for transient HTTP/network errors")
    collect_p.add_argument("--retry-delay", type=float, default=0.6, help="base backoff seconds; doubled per retry")
    collect_p.add_argument("--workers", type=int, default=8)
    collect_p.add_argument("--top", type=int, default=0, help="max items in the Markdown report (0 = all)")
    collect_p.add_argument("--show", type=int, default=10, help="max items printed to stdout")
    collect_p.add_argument("--output-dir", help="directory for JSON/MD reports (default: data/)")
    collect_p.add_argument("--sources", help="override sources.json path")
    collect_p.add_argument("--rules", help="override rules.json path")
    collect_p.add_argument("--no-proxy", action="store_true", help="bypass HTTP(S) proxy env vars")
    collect_p.add_argument(
        "--skip-seen",
        action="store_true",
        help="report only items not already in the SQLite history; history is not updated in this mode",
    )
    collect_p.set_defaults(func=collect)

    check_p = sub.add_parser("sources", help="check reachability of all configured sources")
    check_p.add_argument("--sources", help="override sources.json path")
    check_p.add_argument("--timeout", type=float, default=15.0)
    check_p.add_argument("--retries", type=int, default=2)
    check_p.add_argument("--retry-delay", type=float, default=0.6)
    check_p.add_argument("--no-proxy", action="store_true")
    check_p.set_defaults(func=check_sources)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
