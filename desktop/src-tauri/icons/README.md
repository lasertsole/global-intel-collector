# 图标（icons）

## 当前状态：已生成 PNG 图标

| 文件 | 尺寸 | 用途 |
| --- | --- | --- |
| `icon.png` | 512×512 | 主图标（`npx tauri icon` 的输入） |
| `128x128@2x.png` | 128×128 | Windows / 高 DPI |
| `128x128.png` | 128×128 | 通用 |
| `32x32.png` | 32×32 | 托盘 / 任务栏小图标 |
| `icon-256.png` | 256×256 | 备用 |

`tauri.conf.json` 的 `bundle.icon` 已指向上面四张 PNG，Linux 打包可直接使用。

## 重新生成

纯标准库脚本，无第三方依赖：

```bash
python3 desktop/src-tauri/icons/make_icon.py 512   # 写 icon.png
python3 desktop/src-tauri/icons/make_icon.py 128 && cp icon.png 128x128.png
python3 desktop/src-tauri/icons/make_icon.py 32   && cp icon.png 32x32.png
```

图案：深蓝渐变底 + 三道「潮汐」波浪，圆角方形，RGBA。

## Windows / macOS 打包前

`.ico` 与 `.icns` 不是手写能稳定产出的，用 Tauri 官方命令从 PNG 派生（需要 Node）：

```bash
cd desktop
npx tauri icon src-tauri/icons/icon.png
```

该命令会在 `src-tauri/icons/` 下补齐 `icon.icns`、`icon.ico` 与各尺寸 PNG。
本仓库只验证了 Linux 构建，Windows/macOS 的原生打包需在对应平台执行上面的命令。
