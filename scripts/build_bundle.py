#!/usr/bin/env python3
"""构建「下载解压即可运行」的自包含发行包。

做法：用 PyInstaller 的 **onedir** 模式把 CPython 运行时、项目代码和静态资源
一起打进一个目录，再把该目录封装成平台归档：

    dist/Tide-<version>-<platform>-<arch>.tar.gz   (Linux / macOS)
    dist/Tide-<version>-<platform>-<arch>.zip      (Windows)
    dist/SHA256SUMS.txt

为什么是 onedir 而不是 onefile：onefile 每次启动都要把整个运行时解压到临时目录，
首屏要多等 1~3 秒，而且杀毒软件更容易误报。onedir 解压即用，启动快。

**构建期**需要 PyInstaller（`python3 -m pip install pyinstaller`）；
**运行时**不需要用户安装 Python、不需要 pip、不需要任何第三方包——
这正是本项目「零第三方运行时依赖」的延伸。

平台：PyInstaller 不做交叉编译。在 Linux 上只能产出 Linux 包；Windows / macOS
包必须在对应系统上执行同一命令（或使用 .github/workflows/release-bundles.yml）。

用法：
    python3 scripts/build_bundle.py
    python3 scripts/build_bundle.py --output dist --name Tide-custom
    python3 scripts/build_bundle.py --no-archive      # 只留目录，便于排查
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core import VERSION  # noqa: E402  (导入即读取版本，避免两处版本号漂移)

# (源, 归档内路径)：只读资源，冻结后从 sys._MEIPASS 读取。
# 注意：config/ 只放公开模板。本机 config/*.json 可能含用户设置甚至密钥，
# 绝不能整目录打进发行包（.gitignore 里它们也是被忽略的）。
DATA_FILES = (
    ("app/web", "app/web"),
    ("docs", "docs"),
    ("examples", "examples"),
    ("config/README.md", "config"),
    ("config/gic_sources.json", "config"),
    ("config/gic_rules.json", "config"),
    ("README.md", "."),
    ("LICENSE", "."),
    ("THIRD_PARTY_NOTICES.md", "."),
)

# 惰性导入的模块不会被静态分析发现，需要显式声明。
HIDDEN_IMPORTS = (
    "app.server", "app.agent_bridge", "app.global_intel",
    "gic", "gic.cli", "gic.store", "gic.report", "gic.classify",
    "gic.fetch", "gic.parse", "gic.model",
)

BUNDLE_README = """# 潮汐 Tide · 自包含发行包

这个目录里已经包含了**运行所需的全部内容**（CPython 运行时 + 项目代码 + 静态资源）。
目标机器**不需要安装 Python、不需要 pip、不需要联网安装任何依赖**。

## 启动

| 平台 | 命令 |
| --- | --- |
| Linux / macOS | `./tide web` |
| Windows | `tide.exe web` |

不带参数直接双击（或 `./tide`）等价于 `./tide web`，会自动打开浏览器访问
<http://127.0.0.1:8765>。

常用参数：

```bash
./tide web --port 9000        # 换端口（被占用时不会自动顺延，建议换一个）
./tide web --no-browser       # 不自动开浏览器（服务器/远程用）
TIDE_PORT=9000 ./tide web     # 用环境变量预设端口
```

## 数据放在哪

默认就在**本目录**下（`config/` `data/` `reports/` `logs/`），整个文件夹拷走即「绿色版」，
删除文件夹即卸载。想换位置：

```bash
TIDE_HOME="$HOME/.tide" ./tide web
```

## 常见问题

- **命令行窗口不能关**：它就是服务本身，关掉即停止。网页关掉不影响。
- **首次启动慢一两秒**：onedir 模式在预热文件缓存，属正常。
- **端口被占用**：`--port 9001` 换一个。
- **K 线是延迟快照**：来自公开行情接口，非逐笔实时，不构成投资建议。
- **macOS 提示「无法验证开发者」**：右键 → 打开，或 `xattr -dr com.apple.quarantine <目录>`；
  未做代码签名是本项目的既定范围。
- **Windows SmartScreen 提示**：选择「更多信息 → 仍要运行」；同样未做签名。

## 校验

发布目录里的 `SHA256SUMS.txt` 可用来校验归档完整性：

```bash
sha256sum -c SHA256SUMS.txt
```
"""


def platform_tag():
    system = {"linux": "linux", "darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    machine = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "arm64"}.get(machine, machine)
    return f"{system}-{machine}"


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        raise SystemExit(
            "缺少构建期依赖 PyInstaller。请先执行：\n"
            "    python3 -m pip install pyinstaller\n"
            "（只有构建需要它；用户运行发行包时不需要 Python，也不需要 pip。）"
        )


def run_pyinstaller(work: Path, dist: Path, name: str, clean: bool):
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir",
               "--console", "--name", name,
               "--distpath", str(dist), "--workpath", str(work / "build"),
               "--specpath", str(work)]
    if clean:
        command.append("--clean")
    for source, target in DATA_FILES:
        separator = ";" if os.name == "nt" else ":"
        command.extend(["--add-data", f"{ROOT / source}{separator}{target}"])
    for module in HIDDEN_IMPORTS:
        command.extend(["--hidden-import", module])
    command.append(str(ROOT / "scripts" / "bundle_entry.py"))
    print("$ " + " ".join(command), flush=True)
    subprocess.run(command, check=True, cwd=str(ROOT))


def assemble(bundle: Path, dist_root: Path):
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    built = dist_root / "tide"
    if not built.is_dir():
        raise SystemExit(f"PyInstaller 没有产出预期目录：{built}")
    for item in built.iterdir():
        target = bundle / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
    # 启动脚本：Linux/macOS 用 tide.sh，Windows 用 启动潮汐.bat（双击即可）。
    executable = "tide.exe" if os.name == "nt" else "tide"
    if os.name == "nt":
        (bundle / "启动潮汐.bat").write_text(
            "@echo off\r\ncd /d \"%~dp0\"\r\nset PYTHONUTF8=1\r\ntide.exe web\r\npause\r\n", encoding="utf-8")
    else:
        launcher = bundle / "tide.sh"
        launcher.write_text('#!/bin/sh\ncd "$(dirname "$0")" || exit 1\nexport PYTHONUTF8=1\nexec ./'
                            + executable + ' web "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    (bundle / "README-BUNDLE.md").write_text(BUNDLE_README, encoding="utf-8")
    return bundle


def archive(bundle: Path, dist_root: Path) -> Path:
    if os.name == "nt":
        target = dist_root / f"{bundle.name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    output.write(path, arcname=f"{bundle.name}/{path.relative_to(bundle).as_posix()}")
    else:
        target = dist_root / f"{bundle.name}.tar.gz"
        with tarfile.open(target, "w:gz", compresslevel=6) as output:
            output.add(bundle, arcname=bundle.name)
    return target


def main():
    parser = argparse.ArgumentParser(description="构建自包含发行包（内含 Python 运行时）")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--name", help="归档与顶层目录名前缀，默认 Tide-<version>-<platform>")
    parser.add_argument("--no-archive", action="store_true", help="只保留解压目录，不生成归档")
    parser.add_argument("--no-clean", action="store_true", help="复用 PyInstaller 缓存（更快）")
    args = parser.parse_args()

    ensure_pyinstaller()
    tag = platform_tag()
    name = args.name or f"Tide-{VERSION}-{tag}"
    output = args.output.resolve()
    work = ROOT / "build" / "bundle"
    pyinstaller_dist = output / "_pyinstaller"
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    run_pyinstaller(work, pyinstaller_dist, "tide", clean=not args.no_clean)
    bundle = assemble(output / name, pyinstaller_dist)
    size_bytes = sum(p.stat().st_size for p in bundle.rglob("*") if p.is_file())

    result = {"bundle": str(bundle), "version": VERSION, "platform": tag,
              "files": sum(1 for p in bundle.rglob("*") if p.is_file()),
              "size_mb": round(size_bytes / 1024 / 1024, 1)}
    if not args.no_archive:
        target = archive(bundle, output)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        (output / "SHA256SUMS.txt").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
        result.update({"archive": str(target), "sha256": digest,
                       "archive_mb": round(target.stat().st_size / 1024 / 1024, 1)})
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
