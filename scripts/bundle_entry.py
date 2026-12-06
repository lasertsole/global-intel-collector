#!/usr/bin/env python3
"""自包含发行包的入口脚本（PyInstaller 会以它作为程序入口）。

对外行为与 `python tide.py web --port N --no-browser` 保持一致，另外：

* 不带参数双击运行时，等价于 `web`，并自动打开浏览器；
* `--port` 可用环境变量 `TIDE_PORT` 预设（打包后的启动脚本会用到）；
* 冻结模式下的数据目录由 `app.core` 决定：默认就在可执行文件旁边，
  整个目录拷走即可当「绿色版」使用（可用 `TIDE_HOME` 覆盖）。

支持的命令与 tide.py 相同的关键参数，其余子命令仍可用源码方式运行；
发行包只暴露最常用的 `web`，避免把 CLI 变成两套不一致的实现。
"""
from __future__ import annotations

import argparse
import os
import sys


def build_parser():
    parser = argparse.ArgumentParser(prog="tide", description="潮汐 Tide · 全球情报版（自包含发行包）")
    sub = parser.add_subparsers(dest="command")
    web = sub.add_parser("web", help="启动本地控制台（默认命令）")
    web.add_argument("--port", type=int, default=int(os.environ.get("TIDE_PORT", "8765")))
    web.add_argument("--no-browser", action="store_true", help="不自动打开浏览器（服务器/冒烟用）")
    return parser


def main(argv=None):
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)
    if args.command not in (None, "web"):
        parser.error("发行包只提供 web 命令；其它命令请用源码运行：python tide.py ...")
    if unknown:
        parser.error("无法识别的参数：" + " ".join(unknown))

    from app import core
    from app.server import serve

    core.initialize()
    port = getattr(args, "port", int(os.environ.get("TIDE_PORT", "8765")))
    browser = not getattr(args, "no_browser", False)
    print(f"潮汐（自包含发行包）v{core.VERSION} · 数据目录 {core.HOME}", flush=True)
    serve(port, browser)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
