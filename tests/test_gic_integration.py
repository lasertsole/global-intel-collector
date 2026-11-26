"""Offline tests for the Tide <-> gic integration."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

from app import core, global_intel, server
from gic.fetch import FetchResult

SOURCES = {
    "sources": [
        {"id": "test", "name": "Test Wire", "url": "https://example.com/feed",
         "region": "global", "lang": "en", "tier": "official", "enabled": True}
    ]
}
RULES = {
    "multi_label": False,
    "categories": [{"id": "monetary_policy", "label": "货币政策 / 利率",
                    "keywords": ["rate cut", "fed"]}],
    "impact": {"high": 4, "medium": 2, "low": 1,
               "keywords": {"high": ["rate cut"], "medium": ["fed"], "low": []},
               "source_tier_bonus": {"official": 2}},
    "weights": {"hours_decay": {"within_6h": 2, "within_24h": 1, "older": 0}},
    "severity_bands": {"critical": 8, "high": 6, "medium": 3, "low": 0},
}


def _rss(title: str) -> bytes:
    stamp = format_datetime(datetime.now(timezone.utc))
    return (f'<rss version="2.0"><channel><item><title>{title}</title>'
            f'<link>https://example.com/{abs(hash(title))}</link>'
            f'<pubDate>{stamp}</pubDate><description>Markets react</description>'
            f'</item></channel></rss>').encode("utf-8")


class GICIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(core, "HOME", Path(self.tmp.name))
        self.patcher.start()
        core.initialize()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def _write_gic_config(self):
        cfg = core.HOME / "config"
        (cfg / "gic_sources.json").write_text(json.dumps(SOURCES), encoding="utf-8")
        (cfg / "gic_rules.json").write_text(json.dumps(RULES), encoding="utf-8")

    def test_collect_global_writes_reports_and_tide_items(self):
        self._write_gic_config()
        fetched = [FetchResult("test", _rss("Fed signals rate cut"), "ok")]
        with patch.object(global_intel, "fetch_many", return_value=fetched):
            result = global_intel.collect_global(home=core.HOME, hours=48, top=5)

        self.assertEqual(result["count"], 1)
        item = result["items"][0]
        self.assertTrue(item["id"].startswith("gic:"))
        self.assertEqual(item["source"], "GIC · Test Wire")
        self.assertEqual(item["category"], "monetary_policy")
        self.assertGreaterEqual(item["score"], 6)
        self.assertIn(item["severity"], ("critical", "high"))
        self.assertTrue(Path(result["json"]).exists())
        self.assertTrue(Path(result["markdown"]).exists())
        self.assertIn("不构成投资建议", Path(result["markdown"]).read_text(encoding="utf-8"))
        self.assertTrue((core.HOME / "data" / "latest_global.json").exists())

    def test_core_collect_global_respects_settings(self):
        settings = core.config("settings")
        settings["global_intel"] = {"enabled": True, "hours": 12, "top": 3}
        core.save_config("settings", settings)
        fake = {"checked_at": core.now(), "count": 1, "top": 3, "json": "x.json",
                "markdown": "x.md", "items": [{"id": "gic:1"}], "health": []}
        with patch("app.global_intel.collect_global", return_value=fake) as call:
            result = core.collect_global()
        self.assertEqual(call.call_args.kwargs["hours"], 12)
        self.assertEqual(call.call_args.kwargs["top"], 3)
        self.assertEqual(result["count"], 1)
        pointer = core.read_json(core.HOME / "data" / "latest_global.json")
        self.assertEqual(pointer["count"], 1)
        self.assertNotIn("items", pointer)

    def test_generate_includes_global_section(self):
        settings = core.config("settings")
        settings["global_intel"] = {"enabled": True, "hours": 48, "top": 5}
        core.save_config("settings", settings)
        fake_item = {"id": "gic:abc", "source": "GIC · Test Wire",
                     "title": "Fed signals rate cut", "url": "https://example.com/a",
                     "published": core.now(), "summary": "", "symbols": [],
                     "category": "monetary_policy", "category_label": "货币政策 / 利率",
                     "severity": "high", "score": 7, "matched_keywords": ["rate cut"]}
        fake = {"checked_at": core.now(), "count": 1, "top": 5, "json": "x.json",
                "markdown": "x.md", "items": [fake_item], "health": []}
        with patch.object(core, "collect_global", return_value=fake), \
             patch.object(core, "collect_feed", return_value=[]), \
             patch.object(core, "collect_quote", side_effect=ValueError("offline")):
            report = core.generate()

        self.assertEqual(report["global"]["count"], 1)
        self.assertIn("全球情报（规则高分）", report["markdown"])
        self.assertIn("Fed signals rate cut", report["markdown"])

    def test_settings_validation(self):
        with self.assertRaises(ValueError):
            server.update_settings({"global_intel": {"enabled": True, "hours": 0, "top": 20}})
        with self.assertRaises(ValueError):
            server.update_settings({"global_intel": {"enabled": True, "hours": 48, "top": 0}})
        self.assertTrue(server.update_settings(
            {"global_intel": {"enabled": True, "hours": 24, "top": 10}})["saved"])
        self.assertEqual(core.global_settings(), {"enabled": True, "hours": 24, "top": 10})


if __name__ == "__main__":
    unittest.main()
