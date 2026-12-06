#!/usr/bin/env python3
"""自包含发行包冒烟：解压 → 在「没有 python」的环境里启动 → 验证 Web GUI 与 K 线接口。

关键点：
* PATH 被设成不存在的目录，确保启动过程**不会**偷偷调用系统 python/pip；
* TIDE_HOME 不设置，验证默认「数据就在解压目录里」的绿色版行为；
* 行情上游用本机 fixture 顶替（TIDE_KLINE_BASE，仅允许 127.0.0.1），
  这样 /api/kline 能拿到确定性的 48 根 K 线，而不是依赖公网。

用法：
    python3 scripts/build_bundle.py
    python3 tests/smoke_bundle.py                       # 自动找 dist 下最新归档
    python3 tests/smoke_bundle.py --archive dist/xxx.tar.gz
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = []


def check(name, ok, detail=""):
    detail = "" if detail is None else str(detail)
    RESULTS.append({"name": name, "passed": bool(ok), "detail": detail})
    print(("PASS  " if ok else "FAIL  ") + name + (("  · " + detail) if detail else ""))
    return ok


def fixture_payload(symbol="AAPL", bars=48):
    start = 1735689600 - bars * 300
    stamps, opens, highs, lows, closes, volumes = [], [], [], [], [], []
    for index in range(bars):
        open_price = 180 + index * 0.25
        close_price = open_price + (0.32 if index % 5 else -0.28)
        stamps.append(start + index * 300)
        opens.append(round(open_price, 4))
        highs.append(round(max(open_price, close_price) + 0.18, 4))
        lows.append(round(min(open_price, close_price) - 0.18, 4))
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


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_GET(self):
        if "/v8/finance/chart/" in self.path:
            symbol = self.path.split("/v8/finance/chart/")[1].split("?")[0].upper()
            body = json.dumps(fixture_payload(symbol)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def find_archive(explicit):
    if explicit:
        path = Path(explicit)
        if not path.exists():
            raise SystemExit(f"归档不存在：{path}")
        return path
    candidates = sorted((ROOT / "dist").glob("Tide-*/Tide-*.tar.gz")) + \
        sorted((ROOT / "dist").glob("Tide-*/Tide-*.zip")) + \
        sorted((ROOT / "dist").glob("Tide-*.tar.gz")) + sorted((ROOT / "dist").glob("Tide-*.zip"))
    if not candidates:
        raise SystemExit("dist/ 下没有发行包，请先运行：python3 scripts/build_bundle.py")
    return candidates[-1]


def extract(archive, destination):
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as source:
            source.extractall(destination)
    else:
        with tarfile.open(archive) as source:
            # 3.12+ 默认会过滤危险条目；显式指定，避免 DeprecationWarning。
            if hasattr(tarfile, "data_filter"):
                source.extractall(destination, filter="data")
            else:  # pragma: no cover - 3.11 及更早
                source.extractall(destination)
    children = [item for item in Path(destination).iterdir() if item.is_dir()]
    if len(children) != 1:
        raise SystemExit(f"归档里应只有一个顶层目录，实际：{[c.name for c in children]}")
    return children[0]


def wait_ready(port, process, timeout=40.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def get(url, timeout=20):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "*/*"}), timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def descendants(pid):
    """列出某个进程的全部后代（读 /proc/<pid>/task/<pid>/children）。"""
    found = []
    stack = [pid]
    while stack:
        current = stack.pop()
        try:
            children = Path(f"/proc/{current}/task/{current}/children").read_text().split()
        except OSError:
            children = []
        for child in children:
            if child not in found:
                found.append(child)
                stack.append(int(child))
    return found


def cmdline(pid):
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def main():
    parser = argparse.ArgumentParser(description="自包含发行包冒烟")
    parser.add_argument("--archive", help="指定某个归档；默认取 dist/ 下最新的")
    parser.add_argument("--keep", action="store_true", help="保留解压目录便于排查")
    args = parser.parse_args()

    archive = find_archive(args.archive)
    print(f"归档：{archive}  ({archive.stat().st_size / 1024 / 1024:.1f} MB)")
    work = Path(tempfile.mkdtemp(prefix="tide-bundle-smoke-"))
    bundle = extract(archive, work / "unpacked")
    executable = bundle / ("tide.exe" if os.name == "nt" else "tide")
    check("归档解压后主程序存在且可执行", executable.is_file() and os.access(executable, os.X_OK),
          str(executable.relative_to(work)))
    internals = [p.name for p in bundle.iterdir()]
    check("包内含 Python 运行时（_internal/libpython 或 python dll）",
          any("python" in name.lower() for name in internals) or (bundle / "_internal").is_dir(),
          ", ".join(sorted(internals)[:6]))

    fixture = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    threading.Thread(target=fixture.serve_forever, daemon=True).start()
    fixture_url = "http://127.0.0.1:%d" % fixture.server_port
    port = free_port()
    env = {
        # 故意不给 PATH：如果启动过程要靠系统 python，这里立刻就会失败。
        "PATH": "/nonexistent-bin",
        "HOME": str(work / "fakehome"),
        "PYTHONUTF8": "1",
        "TIDE_PORT": str(port),
        "TIDE_KLINE_BASE": fixture_url,
    }
    if os.name == "nt":
        # Windows 上没有 SystemRoot/TEMP 连进程都起不来；这些与 python 无关。
        env.update({key: os.environ[key] for key in ("SystemRoot", "TEMP", "TMP", "USERPROFILE", "COMSPEC")
                    if key in os.environ})
    (work / "fakehome").mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen([str(executable), "web", "--port", str(port), "--no-browser"],
                               cwd=str(bundle), env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        ready = wait_ready(port, process)
        check("在 PATH 无 python 的干净环境里启动成功", ready, "port=%d" % port)
        if not ready:
            output = ""
            if process.poll() is not None:
                output = (process.stdout.read() or "").strip().splitlines()[-4:]
            for line in output:
                print("  服务输出: " + line)
            return finish(process, fixture, work, bundle, args.keep)

        base = "http://127.0.0.1:%d" % port
        status, body = get(base + "/")
        html = body.decode("utf-8", "replace")
        check("GET / 返回 200 且是潮汐首页", status == 200 and "潮汐" in html, "status=%d" % status)
        check("首页含 K 线画布与 /kline.js", 'id="kline-canvas"' in html and "/kline.js" in html)
        status, body = get(base + "/kline.js")
        check("GET /kline.js 返回 200", status == 200, "status=%d" % status)
        status, body = get(base + "/api/state")
        state = json.loads(body or b"{}")
        check("GET /api/state 返回 200", status == 200 and "watchlist" in state, "status=%d" % status)

        status, body = get(base + "/api/kline?symbol=AAPL&interval=5m&range=1d")
        payload = json.loads(body or b"{}")
        candles = payload.get("candles") or []
        check("包内 /api/kline 返回 200 且带 48 根 OHLCV", status == 200 and len(candles) == 48,
              "status=%d count=%d" % (status, len(candles)))
        check("OHLCV 字段齐全", bool(candles) and all(k in candles[0] for k in ("t", "open", "high", "low", "close", "volume")))
        check("保留非实时声明", "非逐笔实时" in payload.get("note", ""))

        status, body = get(base + "/api/kline?symbol=AAPL&interval=7x")
        check("非法参数返回 400", status == 400, "status=%d" % status)

        data_dir = bundle / "data"
        check("数据默认写在解压目录（绿色版）", (bundle / "config").is_dir() and data_dir.is_dir(),
              [p.name for p in bundle.iterdir() if p.name in ("config", "data", "logs", "reports")])
        # 只检查「本次启动的进程的后代」，避免把用户自己开着的开发服务误判成泄漏。
        spawned = [cmdline(pid) for pid in descendants(process.pid)]
        leaked = [command for command in spawned if "python" in command.lower() or "tide.py" in command]
        check("发行的可执行文件没有拉起系统 python", not leaked,
              ("后代进程 %d 个；" % len(spawned)) + ("; ".join(leaked)[:120] if leaked else "无"))
    except Exception as exc:  # 不能让 finally 里的 return 把真实异常吞掉
        check("冒烟过程未抛异常", False, f"{type(exc).__name__}: {exc}")
    finally:
        code = finish(process, fixture, work, bundle, args.keep)
    return code


def finish(process, fixture, work, bundle, keep):
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
    fixture.shutdown()
    fixture.server_close()
    passed = sum(1 for item in RESULTS if item["passed"])
    failed = [item for item in RESULTS if not item["passed"]]
    print("\n" + "-" * 64)
    print("发行包冒烟：%d passed, %d failed, 共 %d 项" % (passed, len(failed), len(RESULTS)))
    for item in failed:
        print("  FAILED: " + item["name"] + ((" · " + item["detail"]) if item["detail"] else ""))
    print("（包名：%s）" % bundle.name)
    if keep:
        print("解压目录保留在：%s" % work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
