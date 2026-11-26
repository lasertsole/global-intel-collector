"""RSS 2.0 / Atom parser using xml.etree.ElementTree (stdlib only)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

from .model import Item

_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "rss": "http://purl.org/rss/1.0/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "media": "http://search.yahoo.com/mrss/",
}


def _text(element: ET.Element | None) -> str:
    if element is None or element.text is None:
        return ""
    return html.unescape(element.text).strip()


def _first(element: ET.Element, paths: list[str]) -> str:
    for path in paths:
        found = element.find(path, _NS)
        if found is not None and found.text:
            return _text(found)
    return ""


def parse_date(value: str) -> datetime | None:
    """Best-effort parse of common RSS/Atom date formats. Always UTC-aware."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(value.replace("Z", "+0000"), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _clean_html(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()[:600]


def parse_feed(body: bytes, source: dict) -> list[Item]:
    """Parse one RSS/Atom document into normalized Items."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return []

    items: list[Item] = []
    if root.tag.endswith("feed"):  # Atom
        entries = root.findall("atom:entry", _NS)
        for entry in entries:
            title = _first(entry, ["atom:title", "title"])
            if not title:
                continue
            link_el = entry.find("atom:link", _NS)
            url = link_el.get("href", "") if link_el is not None else ""
            published = parse_date(
                _first(entry, ["atom:published", "atom:updated", "published", "updated"])
            )
            summary = _clean_html(_first(entry, ["atom:summary", "atom:content", "summary"]))
            items.append(_build_item(source, title, url, published, summary))
        return items

    # RSS 2.0 / RSS 1.0
    entries = root.findall(".//item")
    for entry in entries:
        title = _first(entry, ["title", "rss:title"])
        if not title:
            continue
        url = _first(entry, ["link", "rss:link", "guid"])
        published = parse_date(
            _first(entry, ["pubDate", "dc:date", "published", "updated", "lastBuildDate"])
        )
        summary = _clean_html(
            _first(entry, ["description", "content:encoded", "dc:description", "media:description"])
        )
        items.append(_build_item(source, title, url, published, summary))
    return items


def _build_item(
    source: dict,
    title: str,
    url: str,
    published: datetime | None,
    summary: str,
) -> Item:
    return Item(
        title=title.strip(),
        url=url.strip(),
        source_id=source["id"],
        source_name=source["name"],
        region=source.get("region", "global"),
        lang=source.get("lang", "en"),
        tier=source.get("tier", "aggregator"),
        published=published,
        summary=summary,
    )
