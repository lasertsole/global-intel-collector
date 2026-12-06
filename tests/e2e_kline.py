#!/usr/bin/env python3
"""端到端测试：真实 HTTP 服务 + 真实前端资源，验证 K 线页能画、能刷新。

两种模式，自动选择：
  A. playwright 模式：真开 Chromium，打开 /#kline，断言 canvas 真的画出了非白像素、
     悬浮出现 OHLC 提示、把轮询改成 5 秒后确实发生第二次请求。
  B. 降级模式：没有 playwright（或没有浏览器内核）时，用 Python 标准库驱动本地
     HTTP 服务做 request/response 端到端断言（静态资源 + API 契约 + 缓存命中），
     并用 node --check 做 JS 语法门禁（node 不存在则跳过）。

无论哪种模式，上游行情都由本脚本内置的 Yahoo 响应夹具提供（patch core.get_json），
因此结果是确定性的，不依赖网络。

用法：
    python3 tests/e2e_kline.py             # 自动选择模式
    python3 tests/e2e_kline.py --http      # 强制降级模式
    python3 tests/e2e_kline.py --record docs/e2e-record.md
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import core, server  # noqa: E402

RESULTS = []
CALLS = {"count": 0}
BASE = ""


def check(name, ok, detail=""):
    RESULTS.append({"name": name, "passed": bool(ok), "detail": detail})
    print(("PASS  " if ok else "FAIL  ") + name + (("  · " + detail) if detail else ""))
    return ok


def fixture_payload(symbol="AAPL", bars=48):
    """稳定的 5 分钟 OHLCV 夹具：缓慢上行 + 两根阴线，便于肉眼确认红绿。"""
    start = 1735689600 - bars * 300
    stamps, opens, highs, lows, closes, volumes = [], [], [], [], [], []
    for index in range(bars):
        open_price = 180 + index * 0.25
        close_price = open_price + (0.32 if index % 5 else -0.28)
        high_price = max(open_price, close_price) + 0.18
        low_price = min(open_price, close_price) - 0.18
        stamps.append(start + index * 300)
        opens.append(round(open_price, 4))
        highs.append(round(high_price, 4))
        lows.append(round(low_price, 4))
        closes.append(round(close_price, 4))
        volumes.append(120000 + index * 2500)
    return {"chart": {"result": [{
        "meta": {"currency": "USD", "symbol": symbol, "regularMarketPrice": closes[-1],
                 "chartPreviousClose": opens[0], "fullExchangeName": "NasdaqGS",
                 "exchangeTimezoneName": "America/New_York"},
        "timestamp": stamps,
        "indicators": {"quote": [{"open": opens, "high": highs, "low": lows,
                                  "close": closes, "volume": volumes}]},
    }], "error": None}}


def fake_get_json(url, **kwargs):
    if "/v8/finance/chart/" in url:
        CALLS["count"] += 1
        symbol = url.split("/v8/finance/chart/")[1].split("?")[0].upper()
        return fixture_payload(symbol)
    raise AssertionError("端到端测试不应访问其它网络地址：" + url)


def start_server():
    core.initialize()
    core.write_json(core.HOME / "config" / "watchlist.json",
                    [{"symbol": "AAPL", "name": "Apple Inc.", "cik": "0000320193", "feeds": []},
                     {"symbol": "NVDA", "name": "NVIDIA Corp.", "cik": "0001045810", "feeds": []}])
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, "http://127.0.0.1:%d" % httpd.server_port


def http_get(url, timeout=20):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "*/*"}), timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def has_playwright():
    if importlib.util.find_spec("playwright") is None:
        return False, "python 包 playwright 未安装（ModuleNotFoundError: No module named 'playwright'）"
    return True, ""


def chromium_available():
    """playwright 装了不代表浏览器内核下载过。"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - 环境相关
        return False, "import playwright.sync_api 失败：%s" % exc
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True, args=["--no-sandbox"])
            browser.close()
        return True, ""
    except Exception as exc:
        return False, "Chromium 内核不可用：%s" % str(exc).splitlines()[0][:300]


def run_playwright(base):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "/api/kline" in request.url else None)
        page.goto(base + "/#kline", wait_until="load")
        page.wait_for_function("() => window.TideKline && window.TideKline.state.data", timeout=15000)
        page.wait_for_timeout(600)
        info = page.evaluate("""() => {
            const canvas = document.getElementById('kline-canvas');
            const ctx = canvas.getContext('2d');
            const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
            let painted = 0;
            for (let i = 0; i < pixels.length; i += 4) {
                if (pixels[i + 3] > 0 && (pixels[i] < 245 || pixels[i + 1] < 245 || pixels[i + 2] < 245)) painted++;
            }
            return {painted: painted, width: canvas.width, height: canvas.height,
                    candles: window.TideKline.state.data.candles.length,
                    fetches: window.TideKline.state.fetches,
                    title: document.getElementById('kline-title').textContent};
        }""")
        check("浏览器打开 /#kline 并拿到 K 线数据", info["candles"] == 48,
              "%d 根 · canvas %dx%d" % (info["candles"], info["width"], info["height"]))
        check("canvas 真的绘制了图形（非白像素）", info["painted"] > 5000, "painted=%d" % info["painted"])
        check("图表标题含代码与粒度", "AAPL" in info["title"] and "5 分钟" in info["title"], info["title"])

        page.hover("#kline-canvas", position={"x": 400, "y": 200})
        page.wait_for_timeout(250)
        tip_visible = page.evaluate("() => !document.getElementById('kline-tip').hidden")
        legend = page.inner_text("#kline-legend")
        check("悬停出现十字光标提示", tip_visible, "tip visible=%s" % tip_visible)
        check("提示含 OHLC 字段", all(token in legend for token in ("开", "高", "低", "收", "量")), legend[:80])

        page.select_option("#kline-poll", "5")
        before = page.evaluate("() => window.TideKline.state.fetches")
        page.wait_for_timeout(6500)
        after = page.evaluate("() => window.TideKline.state.fetches")
        check("5 秒轮询触发自动刷新", after > before, "fetches %d -> %d" % (before, after))

        page.click("#kline-reload")
        page.wait_for_timeout(800)
        status_text = page.inner_text("#kline-status")
        check("手动刷新后状态栏更新", "5m" in status_text or "根" in status_text, status_text[:90])
        check("浏览器侧确实请求了 /api/kline", len(requests) >= 2, "%d 次请求" % len(requests))
        browser.close()


def run_http_fallback(base):
    status, body = http_get(base + "/")
    html = body.decode("utf-8", "replace")
    check("GET / 返回 200", status == 200, "status=%d" % status)
    check("首页包含 canvas 与 kline.js", 'id="kline-canvas"' in html and "/kline.js" in html)
    check("导航里有「实时 K 线」入口", "实时 K 线" in html)

    status, body = http_get(base + "/kline.js")
    script = body.decode("utf-8", "replace")
    check("GET /kline.js 返回 200", status == 200, "status=%d" % status)
    check("脚本含蜡烛绘制与十字光标逻辑",
          "fillRect" in script and "crosshair" in script and "state.hover" in script)
    check("脚本含 5/15/60 秒轮询配置", 'value="5"' in html and 'value="60"' in html)

    status, body = http_get(base + "/api/kline?symbol=AAPL&interval=5m&range=1d")
    payload = json.loads(body)
    candles = payload.get("candles") or []
    check("GET /api/kline 返回 200 + 48 根夹具数据", status == 200 and len(candles) == 48,
          "status=%d count=%d" % (status, len(candles)))
    check("首根蜡烛 OHLCV 字段齐全且有序",
          all(key in candles[0] for key in ("t", "open", "high", "low", "close", "volume"))
          and candles == sorted(candles, key=lambda candle: candle["t"]))
    check("响应含非实时声明", "非逐笔实时" in payload.get("note", ""), payload.get("note", "")[:50])

    status, body = http_get(base + "/api/kline?symbol=AAPL&interval=5m&range=1d")
    second = json.loads(body)
    check("第二次请求命中缓存（少打公共 API）", second.get("cache", {}).get("hit") is True,
          "cache=%s" % second.get("cache"))
    check("上游只被请求了 1 次", CALLS["count"] == 1, "calls=%d" % CALLS["count"])

    status, body = http_get(base + "/api/kline?symbol=AAPL&interval=1m&range=1y")
    check("非法粒度/范围组合返回 400", status == 400, "status=%d" % status)

    node = shutil.which("node")
    if node:
        import subprocess
        for name in ("app/web/kline.js", "app/web/app.js"):
            result = subprocess.run([node, "--check", str(ROOT / name)], capture_output=True, text=True)
            check("node --check %s 语法通过" % name, result.returncode == 0,
                  (result.stderr or "OK").strip().splitlines()[-1][:100])
    else:
        print("SKIP  node 不存在，跳过 JS 语法门禁")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true", help="强制使用标准库降级模式")
    parser.add_argument("--record", default="docs/e2e-record.md")
    args = parser.parse_args()

    global BASE
    temp = tempfile.TemporaryDirectory(prefix="tide-e2e-")
    home_patch = patch.object(core, "HOME", Path(temp.name))
    clock_patch = patch.object(core, "_kline_clock", side_effect=lambda: time.monotonic())
    home_patch.start()
    clock_patch.start()
    httpd, thread, BASE = start_server()
    mode, reason = "http-fallback", ""
    try:
        with patch.object(core, "get_json", side_effect=fake_get_json):
            if not args.http:
                installed, why = has_playwright()
                if installed:
                    ready, why = chromium_available()
                    if ready:
                        mode, reason = "playwright", ""
                    else:
                        reason = why
                else:
                    reason = why
            if mode == "playwright":
                try:
                    run_playwright(BASE)
                except Exception as exc:
                    check("playwright 端到端运行", False, "%s: %s" % (type(exc).__name__, str(exc)[:200]))
            if mode == "http-fallback":
                if not args.http:
                    print("DEGRADED  playwright 不可用，降级为标准库 HTTP 端到端")
                    print("原因：" + (reason or "未知"))
                else:
                    print("手动指定 --http，使用标准库 HTTP 端到端")
                run_http_fallback(BASE)
    finally:
        clock_patch.stop()
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
        home_patch.stop()
        temp.cleanup()

    passed = sum(1 for item in RESULTS if item["passed"])
    failed = [item for item in RESULTS if not item["passed"]]
    print("\n" + "-" * 64)
    print("e2e 模式：%s%s" % (mode, ("（降级原因：" + reason + "）") if reason else ""))
    print("e2e 结果：%d passed, %d failed, 共 %d 项" % (passed, len(failed), len(RESULTS)))
    for item in failed:
        print("  FAILED: " + item["name"] + (" · " + item["detail"] if item["detail"] else ""))

    if args.record:
        write_record(Path(args.record), mode, reason, passed, failed)
    return 0 if not failed else 1


def write_record(path, mode, reason, passed, failed):
    path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# K 线端到端（e2e）运行记录", "",
             "- 运行时间：%s" % datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
             "- 模式：`%s`" % mode,
             "- Python：%s" % sys.version.split()[0],
             "- 上游：内置 Yahoo chart 夹具（patch `core.get_json`），不依赖真实网络",
             "- 结果：**%d passed / %d failed**" % (passed, len(failed)), ""]
    if reason:
        lines += ["## 降级原因", "", "```", reason, "```", ""]
    lines += ["## 明细", "", "| 结果 | 断言 | 证据 |", "| --- | --- | --- |"]
    for item in RESULTS:
        detail = str(item["detail"]).replace("|", "\\|")[:160]
        lines.append("| %s | %s | %s |" % ("✅" if item["passed"] else "❌", item["name"], detail))
    lines += ["", "## 复现", "", "```bash", "python3 tests/e2e_kline.py --record docs/e2e-record.md", "```", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    print("记录已写入：%s" % path.relative_to(ROOT))


if __name__ == "__main__":
    sys.exit(main())
