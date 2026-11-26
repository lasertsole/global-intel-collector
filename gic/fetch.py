"""Concurrent HTTP fetcher using only the Python standard library."""

from __future__ import annotations

import gzip
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
    "GlobalIntelCollector/1.0 (+personal research; RSS headlines only)"
)


@dataclass
class FetchResult:
    source_id: str
    body: bytes | None
    status: str
    error: str = ""


_RETRYABLE_HTTP = {429, 500, 502, 503, 504}


def fetch_one(
    source_id: str,
    url: str,
    *,
    timeout: float = 20.0,
    use_proxy: bool = True,
    retries: int = 2,
    retry_delay: float = 0.6,
) -> FetchResult:
    """Fetch a single URL with bounded retries. Returns a FetchResult, never raises."""
    ctx = ssl.create_default_context()
    handlers: list[urllib.request.BaseHandler] = [urllib.request.HTTPSHandler(context=ctx)]
    if not use_proxy:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
            "Accept-Encoding": "gzip, identity",
        },
    )

    last: FetchResult | None = None
    for attempt in range(retries + 1):
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return FetchResult(source_id, raw, "ok")
        except urllib.error.HTTPError as exc:
            last = FetchResult(source_id, None, "http_error", f"HTTP {exc.code}")
            if exc.code not in _RETRYABLE_HTTP or attempt >= retries:
                return last
        except Exception as exc:  # noqa: BLE001 - network diversity, report and continue
            last = FetchResult(source_id, None, "error", f"{type(exc).__name__}: {exc}"[:200])
            if attempt >= retries:
                return last

        time.sleep(retry_delay * (2 ** attempt))

    return last or FetchResult(source_id, None, "error", "unknown fetch failure")


def fetch_many(
    sources: list[dict],
    *,
    timeout: float = 20.0,
    workers: int = 8,
    use_proxy: bool = True,
    retries: int = 2,
    retry_delay: float = 0.6,
) -> list[FetchResult]:
    """Fetch all sources concurrently, preserving input order."""
    results: dict[str, FetchResult] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                fetch_one,
                s["id"],
                s["url"],
                timeout=timeout,
                use_proxy=use_proxy,
                retries=retries,
                retry_delay=retry_delay,
            ): s["id"]
            for s in sources
        }
        for future in as_completed(futures):
            result = future.result()
            results[result.source_id] = result
    return [results[s["id"]] for s in sources]
