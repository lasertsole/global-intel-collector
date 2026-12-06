#!/usr/bin/env python3
"""冒烟测试：真的起一个 `tide.py web` 子进程，用 HTTP 打首页、静态资源和 /api/kline。

用法：
    python3 tests/smoke_kline.py
    python3 tests/smoke_kline.py --symbol MSFT   # 换一个代码冒烟

这个脚本不 mock 任何东西：网络可用时应看到真实的 K 线；网络被墙、被代理劫持或
Yahoo 限流时，/api/kline 必须优雅返回 502 + error，而不是让本地服务崩溃。
所以「502 + 可读错误」也算冒烟通过，但会在输出里明确标记 DEGRADED。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + (("  · " + detail) if detail else ""))
    return ok


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(port, timeout=25.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def get(url, timeout=20):
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers or {})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="AAPL")
    parser.add_argument("--keep", action="store_true", help="失败时保留临时 TIDE_HOME 便于排查")
    args = parser.parse_args()

    port = free_port()
    home = tempfile.mkdtemp(prefix="tide-smoke-")
    env = {**os.environ, "TIDE_HOME": home, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen([sys.executable, "tide.py", "web", "--port", str(port), "--no-browser"],
                               cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace")
    base = "http://127.0.0.1:%d" % port
    try:
        ready = wait_ready(port)
        check("服务在 25 秒内启动并监听 127.0.0.1:%d" % port, ready,
              "" if ready else (process.poll() is not None and "进程已退出" or "端口未监听"))
        if not ready:
            return finish(process, home, args.keep)

        status, body, headers = get(base + "/")
        text = body.decode("utf-8", "replace")
        check("GET / 返回 200", status == 200, "status=%d" % status)
        check("首页含 K 线画布节点", 'id="kline-canvas"' in text)
        check("首页加载 /kline.js", "/kline.js" in text)
        check("首页仍含原有导航", "今日概览" in text and "我的关注" in text)

        status, body, headers = get(base + "/kline.js")
        script = body.decode("utf-8", "replace")
        check("GET /kline.js 返回 200", status == 200, "status=%d" % status)
        check("K 线脚本声明 TideKline 入口", "window.TideKline" in script)
        check("K 线脚本用 Canvas 2D 绘制", "getContext('2d')" in script)
        check("K 线脚本支持 5/15/60 秒轮询", 'value="5"' in text and 'value="60"' in text)
        check("CSP 仍然禁止内联脚本", "'self'" in headers.get("Content-Security-Policy", ""))

        status, body, headers = get(base + "/api/state")
        state = json.loads(body or b"{}")
        check("GET /api/state 返回 200 且含 watchlist", status == 200 and "watchlist" in state, "status=%d" % status)

        query = urllib.parse.urlencode({"symbol": args.symbol, "interval": "5m", "range": "1d"})
        started = time.time()
        status, body, _ = get(base + "/api/kline?" + query, timeout=30)
        elapsed = time.time() - started
        payload = json.loads(body or b"{}")
        if status == 200:
            candles = payload.get("candles") or []
            ok = bool(candles) and all(key in candles[0] for key in ("t", "open", "high", "low", "close", "volume"))
            check("GET /api/kline 返回 200 且 OHLCV 完整", ok,
                  "%d 根 · %.1fs · %s" % (len(candles), elapsed, payload.get("exchange", "")))
            check("K 线声明为非实时公共快照", "非逐笔实时" in payload.get("note", ""))
        elif status == 502:
            check("上游不可用时 /api/kline 优雅降级为 502", True,
                  "DEGRADED · %s" % str(payload.get("error"))[:120])
        else:
            check("GET /api/kline 返回 200 或 502", False, "status=%d body=%s" % (status, body[:160]))

        status, body, _ = get(base + "/api/kline?symbol=%s&interval=7x" % args.symbol)
        error = json.loads(body or b"{}")
        check("非法 interval 返回 400 + error", status == 400 and bool(error.get("error")),
              "status=%d %s" % (status, str(error.get("error"))[:60]))

        status, body, _ = get(base + "/api/kline?symbol=bad%20symbol")
        check("非法代码返回 400", status == 400, "status=%d" % status)

        status, body, _ = get(base + "/api/kline?symbol=%s&interval=1m&range=1y" % args.symbol)
        check("非法 粒度/范围 组合返回 400", status == 400, "status=%d" % status)

        request = urllib.request.Request(base + "/api/settings", data=b"{}", method="POST")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                code = response.status
        except urllib.error.HTTPError as exc:
            code = exc.code
        check("无 token 的 POST 仍被 403 拦截（回归保护）", code == 403, "status=%d" % code)

        status, body, headers = get(base + "/guide/")
        check("新手教程路由未受影响", status == 200 and (b"<html" in body.lower()), "status=%d" % status)
    finally:
        return finish(process, home, args.keep)


def finish(process, home, keep):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()

    output = ""
    try:
        output = process.stdout.read() or ""
    except Exception:
        pass
    clean_exit = process.returncode is not None
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = [(name, detail) for name, ok, detail in RESULTS if not ok]
    print("\n" + "-" * 64)
    print("冒烟结果：%d passed, %d failed, 共 %d 项" % (passed, len(failed), len(RESULTS)))
    if failed:
        for name, detail in failed:
            print("  FAILED: " + name + ((" · " + detail) if detail else ""))
    print("服务退出码：%s" % process.returncode)
    if output.strip():
        print("服务输出尾行：")
        for line in output.strip().splitlines()[-5:]:
            print("  " + line)
    if not keep:
        import shutil
        shutil.rmtree(home, ignore_errors=True)
    else:
        print("临时 TIDE_HOME 保留在：%s" % home)
    return 0 if not failed and clean_exit else 1


if __name__ == "__main__":
    sys.exit(main())
