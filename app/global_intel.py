"""Bridge between Tide and the pure-script Global Intel Collector (gic).

Keeps Tide's local-page/Hermes structure intact while adding rule-based,
no-AI RSS/Atom collection for market-moving global events.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gic.classify import RuleEngine
from gic.fetch import fetch_many
from gic.model import RunResult
from gic.parse import parse_feed
from gic.report import write_markdown
from gic.store import canonical_url, item_fingerprint

ROOT = Path(__file__).resolve().parents[1]
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _load_json(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads("\n".join(line for line in text.splitlines() if not line.strip().startswith("//")))


def _config_path(home: Path, filename: str) -> Path:
    user_path = home / "config" / filename
    return user_path if user_path.exists() else ROOT / "config" / filename


def gic_item_id(item) -> str:
    """Stable Tide item id; canonical URL hash keeps duplicates out of Tide history."""
    return "gic:" + (canonical_url(item.url) or item.title)


def collect_global(
    *,
    home: Path,
    hours: float = 48,
    top: int = 20,
    timeout: float = 20.0,
    workers: int = 8,
    retries: int = 2,
    progress=lambda value: None,
) -> dict:
    """Fetch, classify and dedupe global headlines; return Tide-shaped items."""
    sources_path = _config_path(home, "gic_sources.json")
    rules_path = _config_path(home, "gic_rules.json")
    sources = [s for s in _load_json(sources_path).get("sources", []) if s.get("enabled", True)]
    engine = RuleEngine(_load_json(rules_path))

    progress(f"全球情报：抓取 {len(sources)} 个来源")
    results = fetch_many(sources, timeout=timeout, workers=workers, retries=retries)

    started = datetime.now(timezone.utc)
    cutoff = started - timedelta(hours=hours) if hours else None
    pairs = []
    health = []
    stats = {}
    seen = set()

    for source, fetched in zip(sources, results):
        source_id = source["id"]
        if fetched.status != "ok" or not fetched.body:
            note = fetched.error or fetched.status
            stats[source_id] = {"status": fetched.status, "count": 0, "note": note}
            health.append({"name": "全球 · " + source["name"], "status": "failed", "count": 0, "error": note})
            progress(f"全球情报：{source['name']} 失败 · {note}")
            continue

        parsed = parse_feed(fetched.body, source)
        kept = 0
        for item in parsed:
            if cutoff and item.published and item.published < cutoff:
                continue
            engine.classify(item)
            fingerprint = item_fingerprint(item)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            tide_item = {
                "id": gic_item_id(item),
                "source": "GIC · " + item.source_name,
                "title": item.title,
                "url": item.url,
                "published": item.published.isoformat() if item.published else None,
                "summary": item.summary,
                "symbols": [],
                "category": item.category,
                "category_label": item.category_label,
                "severity": item.severity,
                "score": item.score,
                "matched_keywords": item.matched_keywords,
                "tier": item.tier,
                "region": item.region,
            }
            pairs.append((item, tide_item))
            kept += 1

        stats[source_id] = {"status": "ok", "count": kept, "note": f"parsed {len(parsed)}"}
        health.append({"name": "全球 · " + source["name"],
                       "status": "ok" if kept else "empty", "count": kept,
                       "note": f"parsed {len(parsed)}"})
        progress(f"全球情报：{source['name']} {kept} 条")

    pairs.sort(key=lambda pair: (SEVERITY_ORDER.get(pair[1]["severity"], 9), -pair[1]["score"]))
    gic_items = [pair[0] for pair in pairs]
    items = [pair[1] for pair in pairs]

    reports = home / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%d_%H%M%S")
    json_path = reports / f"gic_{stamp}.json"
    md_path = reports / f"gic_{stamp}.md"

    run = RunResult(started_at=started, items=gic_items, source_stats=stats)
    write_markdown(run, md_path, top=top)
    payload = {
        "started_at": started.isoformat(),
        "total": len(items),
        "top": top,
        "health": health,
        "items": items[:top],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {"checked_at": started.isoformat(), "count": len(items), "top": top,
              "json": str(json_path), "markdown": str(md_path), "items": items, "health": health}
    data_dir = home / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "latest_global.json").write_text(
        json.dumps({k: v for k, v in result.items() if k != "items"}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    progress(f"全球情报：完成，{len(items)} 条（展示前 {top} 条）")
    return result
