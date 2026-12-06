# 潮汐 Tide · 桌面壳（Tauri 2）

把本项目已有的 Python Web 服务包装成真正的跨平台桌面应用：双击图标 → 原生窗口里出现潮汐控制台，
不需要用户先用浏览器打开 `127.0.0.1:8765`。

- 壳：**Tauri 2**（Rust + 系统 WebView），窗口内加载 `http://127.0.0.1:<端口>`
- 后端：仍然是仓库里那套 **Python 3.11+ 标准库**服务，不重写、不改协议
- 范围：只做「本地能 build 出桌面应用」的最小可用；不含自动更新、代码签名、应用商店上架

> 说明：桌面壳不会把 Python 打包进去。它按 `TIDE_PYTHON` → `python3` → `python` → Windows `py -3`
> 的顺序找一个可用的解释器来启动 `tide.py web`。发布给最终用户时，请把 Python 运行时随安装包
> 一起分发（或改用 PyInstaller 打成单文件 sidecar 后用 `tauri-plugin-shell` 调起）；本仓库不包含
> 这条发布流水线，以免把「最小可用」变成「带一堆构建产物」。

## 目录结构

```
desktop/
├── package.json                  # 只用于 @tauri-apps/cli（npm 仅作为 Tauri CLI 的载体）
├── web/index.html                # 启动占位页；服务就绪后窗口导航到 127.0.0.1:<port>
└── src-tauri/
    ├── Cargo.toml                # tauri 2 / tauri-build 2
    ├── build.rs                  # tauri_build::build()
    ├── tauri.conf.json           # identifier=com.tide.global，窗口 1280×860，bundle targets=all
    ├── icons/                    # 32/128/128@2x/512 PNG（make_icon.py 纯标准库生成）
    └── src/main.rs               # 找项目根 → 选端口 → 起 Python → 等就绪 → 开窗 → 退出清理
```

## 壳做了什么

1. **找项目根**：`TIDE_HOME`（且真的含 `tide.py`）→ 可执行文件目录逐级上溯 → 当前目录逐级上溯。
   开发期 `target/debug/tide-desktop` 需要上溯 5 级才到仓库根，代码里有循环上限保护。
2. **选端口**：`TIDE_PORT`（空闲则用）→ `8765` → `8766..8785`；全被占用时仍试 8765，让 Python 报可读错误。
3. **选解释器**：`TIDE_PYTHON` → `python3` → `python`（Windows 优先 `py -3`），先 `-c "import sys"` 探活。
4. **起服务**：`python tide.py web --port <p> --no-browser`，工作目录=项目根，注入 `PYTHONUTF8=1`，
   stdout 丢弃、stderr 保留（便于排查），**不调用 webbrowser**。
5. **等就绪**：后台线程每 200ms 探测，先 TCP 连通再发一次 `GET /api/session`（带正确 Host 头）
   确认 HTTP 层可用；最多等 30 秒。
6. **开窗**：把 `label=main` 的窗口导航到本地地址并显示；失败则兜底现场创建窗口。
7. **清理**：窗口关闭 / `ExitRequested` / `Exit` 三条路径都 `kill()` + `wait()` 子进程，幂等，避免孤儿 Python。

## 各平台前置依赖

| 平台 | 需要 | 说明 |
| --- | --- | --- |
| **Linux** | `libwebkit2gtk-4.1-dev`、`libsoup-3.0-dev`、`libgtk-3-dev`、`librsvg2-dev`、`build-essential`、`pkg-config`、Rust ≥ 1.77 | Ubuntu/Debian：`sudo apt install libwebkit2gtk-4.1-dev libsoup-3.0-dev libgtk-3-dev librsvg2-dev build-essential pkg-config`。Arch：`webkit2gtk-4.1 libsoup3 gtk3 librsvg base-devel` |
| **macOS** | Xcode Command Line Tools、Rust | `xcode-select --install`。打包 `.app`/`.dmg` 需在 macOS 上原生执行 |
| **Windows** | MSVC Build Tools（C++ 工作负载）、WebView2 Runtime（Win10 1803+ 一般自带）、Rust | 打包 `.msi`/`.exe` 需在 Windows 上原生执行 |
| 全部 | Python 3.11+（运行期，用于跑后端） | 壳本身不内嵌 Python |

## 构建与运行（Linux 已验证）

```bash
# 1) 装 Tauri CLI（首次；只在这里用到 Node，项目本身仍然零前端构建）
cd desktop && npm install

# 2) 开发模式：编译 Rust 壳并起窗口（会自动拉起 Python 服务）
npx tauri dev

# 3) 只编译 Rust（不打包安装包）——CI/验证用
cd src-tauri && cargo build            # 产物：target/debug/tide-desktop

# 4) 打 Linux 安装包（.deb/.rpm/.AppImage，取决于本机工具链）
cd .. && npx tauri build
```

可选环境变量：

| 变量 | 作用 |
| --- | --- |
| `TIDE_HOME` | 指向含 `tide.py` 的项目根目录（打包后最常用） |
| `TIDE_PORT` | 指定端口，默认 8765，占用则自动顺延 |
| `TIDE_PYTHON` | 指定 Python 解释器绝对路径 |

## 当前验证状态

- ✅ Linux（Ubuntu 系，webkit2gtk-4.1 2.52.3）：`cargo build` 编译通过
- ⚠️ macOS / Windows：**未做交叉编译，也未在真机验证**。Tauri 的 WebView 依赖系统组件，
  交叉编译产物不可靠；请在对应平台原生执行 `npm install && npx tauri build`。
- ⚠️ 未做代码签名、公证、自动更新。

## 不影响原有使用方式

`python3 tide.py web`、`bash start.sh`、`启动潮汐.command`、`启动潮汐.bat` 全部保持原样；
桌面壳只是多了一个入口，Python 侧没有为它改动任何协议。
