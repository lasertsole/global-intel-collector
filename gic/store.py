"""SQLite-backed seen/duplicate store (stdlib only)."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .model import Item

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "ref", "referrer", "spm",
}


def canonical_url(url: str) -> str:
    """Strip tracking params and fragments so the same story dedupes across feeds."""
    try:
        parts = urlsplit(url.strip())
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in _TRACKING_PARAMS]
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), ""))
    except Exception:  # noqa: BLE001
        return url.strip()


def title_key(title: str) -> str:
    normalized = re.sub(r"[^\w\u4e00-\u9fff]+", " ", title.lower())
    return re.sub(r"\s+", " ", normalized).strip()


def item_fingerprint(item: Item) -> str:
    url_key = canonical_url(item.url)
    title_hash = hashlib.sha1(title_key(item.title).encode("utf-8")).hexdigest()
    url_hash = hashlib.sha1(url_key.encode("utf-8")).hexdigest() if url_key else ""
    return f"{url_hash}:{title_hash}"


class SeenStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS seen ("
                "fingerprint TEXT PRIMARY KEY, "
                "title TEXT, "
                "url TEXT, "
                "first_seen TEXT DEFAULT (datetime('now'))"
                ")"
            )
            conn.commit()

    def is_seen(self, fingerprint: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute(
                "SELECT 1 FROM seen WHERE fingerprint = ?", (fingerprint,)
            ).fetchone() is not None

    def mark_many(self, records: list[tuple[str, str, str]]) -> None:
        if not records:
            return
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO seen (fingerprint, title, url) VALUES (?, ?, ?)",
                records,
            )
            conn.commit()

    def count(self) -> int:
        with sqlite3.connect(self.db_path) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM seen").fetchone()[0])
