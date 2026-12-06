#!/usr/bin/env python3
"""生成 desktop/src-tauri/icons/icon.png（纯标准库：zlib + struct，无第三方依赖）。

用法：
    python3 desktop/src-tauri/icons/make_icon.py            # 默认 128x128
    python3 desktop/src-tauri/icons/make_icon.py 64         # 64x64

图案：深蓝底 + 三道渐变的"潮汐"波浪，圆角方形。
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _rounded_alpha(x: int, y: int, size: int, radius: float) -> float:
    """圆角方形遮罩，返回 0..1 的覆盖率（简单 1px 抗锯齿）。"""
    cx = min(max(x + 0.5, radius), size - radius)
    cy = min(max(y + 0.5, radius), size - radius)
    dx = x + 0.5 - cx
    dy = y + 0.5 - cy
    dist = (dx * dx + dy * dy) ** 0.5
    return max(0.0, min(1.0, radius + 0.5 - dist))


def _wave(x: int, y: int, size: int, phase: float, amp: float, base: float, thick: float) -> float:
    """一条正弦波带的覆盖率。"""
    import math

    t = x / max(1, size - 1)
    center = base + amp * math.sin(t * math.pi * 2.0 + phase)
    d = abs((y + 0.5) / size - center)
    return max(0.0, min(1.0, (thick - d) * size))


def build_png(size: int) -> bytes:
    bg_top = (11, 18, 32)
    bg_bottom = (23, 42, 74)
    wave_colors = [(78, 161, 255), (110, 205, 235), (168, 232, 255)]
    radius = size * 0.22

    rows = bytearray()
    for y in range(size):
        rows.append(0)  # filter type 0 (None)
        for x in range(size):
            t = y / max(1, size - 1)
            r = _lerp(bg_top[0], bg_bottom[0], t)
            g = _lerp(bg_top[1], bg_bottom[1], t)
            b = _lerp(bg_top[2], bg_bottom[2], t)

            for index, color in enumerate(wave_colors):
                coverage = _wave(
                    x,
                    y,
                    size,
                    phase=index * 1.15,
                    amp=0.055 + index * 0.012,
                    base=0.52 + index * 0.13,
                    thick=0.030,
                )
                if coverage > 0.0:
                    r = _lerp(r, color[0], coverage)
                    g = _lerp(g, color[1], coverage)
                    b = _lerp(b, color[2], coverage)

            alpha = _rounded_alpha(x, y, size, radius) * 255.0
            rows.extend(
                (
                    int(round(max(0.0, min(255.0, r)))),
                    int(round(max(0.0, min(255.0, g)))),
                    int(round(max(0.0, min(255.0, b)))),
                    int(round(max(0.0, min(255.0, alpha)))),
                )
            )

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8bit RGBA
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


def main() -> int:
    size = 128
    if len(sys.argv) > 1:
        size = int(sys.argv[1])
    if size < 16 or size > 1024:
        print("尺寸需在 16..1024 之间", file=sys.stderr)
        return 2
    target = HERE / "icon.png"
    target.write_bytes(build_png(size))
    print(f"已生成 {target}（{size}x{size}，{target.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
