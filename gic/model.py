"""Core data structures for the global intelligence collector."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Item:
    """One normalized news item."""

    title: str
    url: str
    source_id: str
    source_name: str
    region: str
    lang: str
    tier: str
    published: datetime | None = None
    summary: str = ""
    category: str = "general"
    category_label: str = "其他 / 待分类"
    score: int = 0
    severity: str = "low"
    matched_keywords: list[str] = field(default_factory=list)

    def age_hours(self, now: datetime | None = None) -> float | None:
        if self.published is None:
            return None
        reference = now or datetime.now(timezone.utc)
        return (reference - self.published).total_seconds() / 3600.0

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "region": self.region,
            "lang": self.lang,
            "tier": self.tier,
            "published": self.published.isoformat() if self.published else None,
            "summary": self.summary,
            "category": self.category,
            "category_label": self.category_label,
            "score": self.score,
            "severity": self.severity,
            "matched_keywords": self.matched_keywords,
        }


@dataclass
class RunResult:
    """Aggregated outcome of one collection run."""

    started_at: datetime
    items: list[Item]
    source_stats: dict[str, dict[str, int | str]] = field(default_factory=dict)
    seen_before: int = 0
    duplicates_in_batch: int = 0

    def summary(self) -> dict:
        by_severity: dict[str, int] = {}
        by_category: dict[str, int] = {}
        for item in self.items:
            by_severity[item.severity] = by_severity.get(item.severity, 0) + 1
            by_category[item.category_label] = by_category.get(item.category_label, 0) + 1
        return {
            "started_at": self.started_at.isoformat(),
            "total": len(self.items),
            "by_severity": by_severity,
            "by_category": by_category,
            "seen_before": self.seen_before,
            "duplicates_in_batch": self.duplicates_in_batch,
            "sources": self.source_stats,
        }
