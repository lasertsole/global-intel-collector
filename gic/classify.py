"""Deterministic keyword-based classification and impact scoring. No AI/LLM."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .model import Item


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


class RuleEngine:
    def __init__(self, rules: dict):
        self.rules = rules
        self.multi_label = bool(rules.get("multi_label", False))
        self.categories = rules.get("categories", [])
        self.fallback_id = rules.get("fallback_category", "general")
        self.fallback_label = rules.get("fallback_label", "其他 / 待分类")
        impact = rules.get("impact", {})
        self.impact_values = {
            "high": int(impact.get("high", 4)),
            "medium": int(impact.get("medium", 2)),
            "low": int(impact.get("low", 1)),
        }
        self.impact_keywords = impact.get("keywords", {})
        self.tier_bonus = impact.get("source_tier_bonus", {})
        decay = rules.get("weights", {}).get("hours_decay", {})
        self.decay_6h = int(decay.get("within_6h", 2))
        self.decay_24h = int(decay.get("within_24h", 1))
        self.bands = rules.get("severity_bands", {"critical": 8, "high": 6, "medium": 3})

    def _matches(self, text: str, keywords: list[str]) -> list[str]:
        hits: list[str] = []
        for keyword in keywords:
            kw = keyword.strip()
            if not kw:
                continue
            if kw in text:
                hits.append(kw)
        return hits

    def classify(self, item: Item) -> None:
        text = _normalize(f"{item.title} {item.summary}")
        matched: list[str] = []
        chosen = None
        for category in self.categories:
            hits = self._matches(text, category.get("keywords", []))
            if hits:
                matched.extend(hits)
                if chosen is None:
                    chosen = category
                if not self.multi_label:
                    break
        if chosen is None:
            item.category = self.fallback_id
            item.category_label = self.fallback_label
        else:
            item.category = chosen["id"]
            item.category_label = chosen["label"]

        score = 0
        for level, hits in (
            ("high", self._matches(text, self.impact_keywords.get("high", []))),
            ("medium", self._matches(text, self.impact_keywords.get("medium", []))),
            ("low", self._matches(text, self.impact_keywords.get("low", []))),
        ):
            if hits:
                score += self.impact_values[level] * min(len(hits), 3)
                matched.extend(hits)

        score += int(self.tier_bonus.get(item.tier, 0))

        age = item.age_hours(datetime.now(timezone.utc))
        if age is not None:
            if age <= 6:
                score += self.decay_6h
            elif age <= 24:
                score += self.decay_24h

        item.score = score
        item.severity = self._severity(score)
        # Deduplicate matched keywords, keep first-seen order.
        item.matched_keywords = list(dict.fromkeys(matched))[:12]

    def _severity(self, score: int) -> str:
        if score >= self.bands.get("critical", 8):
            return "critical"
        if score >= self.bands.get("high", 6):
            return "high"
        if score >= self.bands.get("medium", 3):
            return "medium"
        return "low"


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
