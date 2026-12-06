# 潮汐 Tide · 全球情报版

**给你的第一位 Agent，一份真正有用的工作：关注美股公司，也关注全球市场正在发生的大事。**

本仓库是 [Easton-Mei/tide-community](https://github.com/Easton-Mei/tide-community) 的 fork。在保留原潮汐本地网页、Python 情报工具与可选 Hermes Agent 的基础上，整合了纯脚本全球情报采集器 `gic`：12 个公开 RSS/Atom 源、关键词规则分类与影响打分、SQLite 去重、JSON/Markdown 报告。**全球采集器不调用 AI、不需要模型密钥、无第三方 Python 依赖。**

中文界面、无需前端构建、基础功能零第三方 Python 依赖。与作者私人使用的潮汐系统完全独立。

![潮汐控制台](docs/images/overview.png)

## 从这里开始

第一次接触 Agent？先看 [新手教程](docs/新手教程.md)：理解采集与 AI 的分工，并获取可复制给 TRAE、CodeBuddy、Qoder 等本地 AI 工具的安装提示词。

1. 安装 **Python 3.11 或更新版本**：[Python 官网](https://www.python.org/downloads/)。Hermes 安装器会单独准备 Python 3.14。
   不想装 Python？用下面的 **自包含发行包**，解压即用。
2. 下载 [最新发布包](https://github.com/Easton-Mei/tide-community/releases)，**解压到一个新文件夹**。
3. macOS 双击 `启动潮汐.command`；Windows 双击 `启动潮汐.bat`；Linux 执行 `bash start.sh`。
4. 浏览器打开 `http://127.0.0.1:8765`，点击 **体验演示简报**。演示无需联网和密钥。
5. 在「我的关注」添加公司，在首页点击 **采集并生成**。真实源需要网络。

如果 macOS 不允许直接启动，在终端进入文件夹执行 `bash 启动潮汐.command`。Windows 安装 Python 时勾选加入 PATH。首次启动可能需要允许浏览器打开本地地址。

> 下载源码就能运行基础版。源码发布包不含 Python；想要「不用装 Python」的版本，用下面的自包含发行包。Hermes 是后续可选安装项，两者都不含 API 额度。基础版并非一个完全离线的新闻服务，只有演示是离线的。

## 自包含发行包（不用装 Python）

给最终用户的那份：**下载 → 解压 → 双击/运行，里面已经含了 Python 运行时和全部资源**，目标机器不需要装 Python、不需要 pip、不需要联网装依赖。

```bash
# Linux / macOS
tar -xzf Tide-0.4.0-gic-linux-x86_64.tar.gz
cd Tide-0.4.0-gic-linux-x86_64
./tide web            # 自动打开 http://127.0.0.1:8765
```

```bat
:: Windows：解压后双击 启动潮汐.bat，或
tide.exe web
```

### 产物长什么样

| 文件 | 说明 |
| --- | --- |
| `dist/Tide-<版本>-<平台>-<架构>.tar.gz` | Linux / macOS（保留可执行权限） |
| `dist/Tide-<版本>-<平台>-<架构>.zip` | Windows |
| `dist/SHA256SUMS.txt` | 归档校验值，`sha256sum -c` 可用 |

解压后是一个自包含目录：

```
Tide-0.4.0-gic-linux-x86_64/
├── tide                  ← 主程序（PyInstaller bootloader）
├── tide.sh               ← 启动脚本（Linux/macOS）
├── 启动潮汐.bat           ← 启动脚本（Windows）
├── README-BUNDLE.md      ← 给最终用户的说明
└── _internal/            ← CPython 运行时 + 项目代码 + 静态资源
    ├── libpython3.13.so.1.0
    ├── app/web/  docs/  examples/  config/（只有公开模板）
    └── ...
```

数据默认写在**解压目录**里（`config/` `data/` `reports/` `logs/`），整个文件夹拷走就是绿色版；
想放别处用 `TIDE_HOME="$HOME/.tide" ./tide web`。

### 怎么构建

构建期需要 PyInstaller（仅构建期！运行时零依赖）：

```bash
python3 -m pip install pyinstaller
python3 scripts/build_bundle.py            # 产出 dist/Tide-<ver>-<platform>-<arch>.{tar.gz,zip}
python3 tests/smoke_bundle.py              # 可选：解压后在「没有 python 的环境」里冒烟
```

脚本做的事：PyInstaller `--onedir` 打包（内含 CPython）→ 只挑公开资源（`app/web`、`docs`、
`examples`、`config` 的三个公开模板）→ 补启动脚本与 `README-BUNDLE.md` → 打归档 + 写 SHA256。

> 为什么用 onedir 而不是 onefile：onefile 每次启动都要把整个运行时解压到临时目录，首屏慢
> 1~3 秒，也更容易被杀毒软件误报。onedir 解压即用。

### 三个平台

| 平台 | 命令 | 产物 |
| --- | --- | --- |
| Linux | `python3 scripts/build_bundle.py` | `.tar.gz` |
| macOS | `python3 scripts/build_bundle.py` | `.tar.gz`（`tide` 可执行；未做 `.app` 包） |
| Windows | `python scripts\build_bundle.py` | `.zip`（含 `启动潮汐.bat`） |

**PyInstaller 不能交叉编译**：Linux 上只能产出 Linux 包，macOS/Windows 包必须在对应系统上
构建。仓库已提供 `.github/workflows/release-bundles.yml`，用 ubuntu/macos/windows 三个原生
runner 各出一个包并跑冒烟，手动触发或打 `v*` tag 时运行。

### 实测（本仓库当前状态）

Linux aarch64、Python 3.13：产物目录 107.7 MB、归档 40.9 MB；把归档解压到全新临时目录，
把 `PATH` 设为不存在的路径（等于「机器上没有 python」）后启动成功，首页 200、
`GET /api/kline` 返回 48 根 OHLCV、非法参数 400、数据目录就地创建、进程无 python 后代——
**13/13 通过**（详见 [docs/test-record.md](docs/test-record.md)）。

### 边界

- **未做代码签名**：macOS 首次打开需右键→打开（或 `xattr -dr com.apple.quarantine <目录>`），
  Windows SmartScreen 需「更多信息→仍要运行」。
- 包体较大（解压后约 100 MB）：这是把 CPython 一起带上的代价。
- 不含自动更新；升级方式是下载新包、把 `TIDE_HOME`/数据目录指向旧数据即可。
- 发行包只暴露 `web` 命令；`report` / `global` / `agent` 等仍用源码方式运行。
- 行情仍是延迟公共快照，非逐笔实时。

## 能做什么

- **公司关注**：内置 15 家常见公司的身份映射；其中部分附带官方 RSS。其他代码通过 SEC 公司目录验证，需填写 SEC 联系标识。
- **公开情报**：RSS/Atom、SEC 申报文件元数据、Yahoo 公共行情快照。
- **来源接入**：粘贴 RSS 或官网地址 → 发现订阅 → 预览 → 验证后保存。
- **报告**：规则报告无需模型；配置 OpenAI 兼容 API 后，AI 写成结论先行、简短好读的简报，原始底稿另存可查。
- **持续运行**：每天 1～2 个定时简报、历史去重、来源健康、可选飞书推送（自定义机器人 Webhook，或飞书应用 `config/feishu.env`）。
- **突发提醒**：每 5～60 分钟检查一次关注公司的官方新闻和 SEC 公告，发现新消息后可选推送飞书；可选股价异动提醒。平时检查不调用模型；可选「AI 复核」，只在出现新消息时让模型判断轻重，只推重要的。
- **K 线图**：网页「实时 K 线」页用公开行情快照画蜡烛图（含成交量、十字光标），支持 6 种粒度、6 种范围与 5/15/60 秒自动刷新；对应只读接口 `GET /api/kline`，详见 [K 线接口](#k-线接口get-apikline)。
- **Agent**：Hermes 独立数据环境，通过相同 CLI 添加公司、查找订阅、接入来源、排查采集。

**边界明确：** 非实时行情保证；不自动交易；不接入券商；ETF 暂不按公司支持；任意网页自动生成采集器不在当前版本的交付范围；突发提醒只在程序运行、电脑醒着时工作。公司新闻源可能覆盖整家公司而非只限财务新闻。

## 全球情报采集器（本 fork 新增）

保留潮汐结构的同时，新增一条纯规则情报管线：

```bash
# 单独运行全球采集器
python3 tide.py global --hours 48 --top 20

# 在网页首页点「采集全球情报」，或让「采集并生成」一起采集
python3 tide.py web
```

- **12 个公开源**：Google News（商业/世界/市场/A股/中国宏观）、Federal Reserve、ECB、SEC、MarketWatch、Investing.com、OilPrice、CoinDesk。
- **纯规则分类**：货币政策、地缘政治、能源/大宗、财报/公司、科技/AI、加密资产、灾害/卫生、市场结构。
- **影响打分**：关键词命中权重 + 来源权重（官方 2 / 媒体 1 / 聚合 0）+ 时效权重；输出 P0/P1/P2/P3。
- **去重**：URL 指纹忽略 utm 参数与 hash；复用潮汐自己的 SQLite `items` 历史。
- **报告**：`reports/gic_YYYYMMDD_HHMMSS.json` 与 `.md`，并在潮汐简报中增加「全球情报（规则高分）」小节。
- **配置**：`config/gic_sources.json`、`config/gic_rules.json`，或在设置页调整开关、时间窗和展示条数。

全球采集器与 AI 完全解耦：即使不配置模型、不安装 Hermes，也能独立运行。AI 只负责把已采集材料写得更顺读，不参与分类与打分。

## 开启 AI 与 Agent

**只需 AI 报告：** 在设置里填写服务商 Base URL、模型 ID、API Key，保存后勾选「AI 整理」。默认输入框是可修改的 DeepSeek 接口示例，不包含免费额度。

**需要 Agent 执行任务：** 运行 `安装 Hermes.command`，或 `python3 scripts/install_hermes.py`。安装器将锁定版本放到本项目 `.tools/`，不会修改其他 Hermes 配置。填写模型后开启「允许 Agent 使用终端与文件工具」，在 Agent 页提交任务。

Windows 的基础版可直接运行；Hermes 增强层请在 WSL 内使用同一项目。详细步骤见 [Agent 安装](docs/Agent安装.md)。

## 文件夹怎么理解

```text
Tide/
├── README.md              ← 先看这里
├── 启动潮汐.command/.bat  ← 双击启动
├── config/                ← 我的设置，首次启动自动生成
│   ├── gic_sources.json   ← 全球采集器数据源
│   └── gic_rules.json     ← 全球采集器规则与权重
├── reports/               ← 我的报告，首次运行生成
├── data/                  ← 历史、密钥、Agent 数据，自动管理
├── logs/                  ← 预留运行日志目录
├── agent/                 ← 潮汐的工作说明和技能
├── app/                   ← 程序本体，日常不用改
│   └── global_intel.py    ← 潮汐与 gic 之间的适配层
├── gic/                   ← 纯脚本全球情报采集器（无 AI）
├── docs/                  ← 中文教程与常见问题
├── examples/              ← 默认配置和明确标记的虚构示例
├── scripts/               ← 安装和打包工具
└── tests/                 ← 开发验证
```

**日常只需：用网页操作，到 reports 看报告。分享时使用原始发布包，不要直接压缩已经使用过的目录。**

## 教程

- [新手教程](docs/新手教程.md)：简明原理、五步上手和 AI 辅助安装提示词。

网页设置中可打开完整教程；也可离线双击 `docs/开始阅读.html`，不需要 Markdown 阅读器。

- [快速开始](docs/快速开始.md)：从下载到第一份真实报告。
- [常用操作](docs/常用操作.md)：添加公司、添加来源、定时运行和飞书推送。
- [Agent 安装](docs/Agent安装.md)：Hermes 独立安装、模型配置和任务执行。
- [常见问题](docs/常见问题.md)：安装、网络、来源、时区、模型与数据备份。

## 给进阶用户

```bash
python3 tide.py web
python3 tide.py global --hours 48 --top 20
python3 tide.py report --demo
python3 tide.py add-symbol AAPL
python3 tide.py discover https://blogs.microsoft.com/feed/
python3 tide.py report
python3 -m unittest discover -s tests -v
```

用 `TIDE_HOME` 指定独立运行数据目录。网页默认只监听本机，不是公网服务；不建议通过端口转发或反向代理公开暴露。

定时任务只在程序运行、电脑醒着时执行。每天到指定时间执行一次，过点启动会补当天一次，失败需手动重试。休市日可能出现旧行情，报告会标记时间和过期状态。该定时器按日历日运行，并非交易日历。

## K 线接口（`GET /api/kline`）

网页「实时 K 线」页用的就是这个只读接口。它把 Yahoo Finance chart 公共接口的响应整理成 OHLCV 蜡烛列表，**只用于看清走向**，不接券商、不做交易。

```bash
curl 'http://127.0.0.1:8765/api/kline?symbol=AAPL&interval=5m&range=1d'
```

### 请求参数

| 参数 | 必填 | 默认 | 取值 |
| --- | --- | --- | --- |
| `symbol` | 是 | — | 大写代码，正则 `[A-Z0-9^][A-Z0-9.\-=^]{0,14}`，如 `AAPL`、`BRK-B`、`^GSPC` |
| `interval` | 否 | `5m` | `1m` `5m` `15m` `30m` `1h` `1d` |
| `range` | 否 | `1d` | `1d` `5d` `1mo` `3mo` `6mo` `1y` |
| `refresh` | 否 | 关 | `1` / `true` / `yes` 时跳过缓存强制回源 |

`interval` 与 `range` 不是任意组合——上游对分钟级历史长度有限制，越界直接 400：

| interval | 允许的 range |
| --- | --- |
| `1m` | `1d` `5d` |
| `5m` / `15m` / `30m` | `1d` `5d` `1mo` |
| `1h` | `1d` `5d` `1mo` `3mo` `6mo` |
| `1d` | 全部 |

### 响应

```json
{
  "symbol": "AAPL", "interval": "5m", "range": "1d",
  "currency": "USD", "exchange": "NasdaqGS", "timezone": "America/New_York",
  "count": 78, "skipped": 0,
  "market_price": 231.4, "previous_close": 229.87,
  "candles": [
    {"t": 1730000000, "time": "2024-10-27T13:33:20+00:00",
     "open": 230.1, "high": 230.9, "low": 229.8, "close": 230.6, "volume": 120345}
  ],
  "cache": {"hit": true, "age": 12.4, "ttl": 30, "fetched_at": "2024-10-27T13:33:41+00:00"},
  "note": "公共行情快照（Yahoo Finance chart），可能延迟数分钟；非逐笔实时行情，不构成投资建议"
}
```

- `candles` 按时间升序，`t` 为 UTC 秒级时间戳，`time` 为对应 ISO 8601；价格保留 4 位小数，`volume` 为整数。
- `count` 是返回根数，`skipped` 是被丢弃的坏数据根数。
- `cache.hit` 表示命中本地缓存，`age` 为缓存年龄（秒），`ttl` 为该粒度的缓存有效期。
- 上游失败但本地有 6 小时内的旧缓存时，响应会带 `"stale": true` 和 `warning` 字段，页面显示旧图并提示。

### 行为与容错

- **缓存**：按 `(symbol, interval, range)` 缓存，TTL 随粒度变化——`1m`/`5m` 30 秒、`15m`/`30m` 60 秒、`1h` 5 分钟、`1d` 15 分钟。缓存上限 128 条，超出淘汰最旧的。
- **节流**：两次上游请求之间至少间隔 1 秒（全局），避免把公共接口打爆。
- **坏数据跳过而非整体报错**：时间戳非有限数、OHLC 缺失/非正数、或 `high < low`、开收盘价落在高低区间之外的蜡烛会被丢弃并计入 `skipped`；重复时间戳保留最后一根；最多返回 1200 根。
- **上游失败回退**：网络/限流/接口变更时，若本地有 6 小时内的缓存就返回旧数据（`stale: true`），否则返回 502。
- **状态码**：参数不合法 → `400`；上游不可用且无可用缓存 → `502`；成功 → `200`。
- **鉴权**：只读 GET，不要求 `X-Tide-Token`（否则页面里的 K 线永远 403），但只接受本机来源——`Host` 必须是 `127.0.0.1:<port>` 或 `localhost:<port>`，且 `Sec-Fetch-Site` 不能是 `cross-site`，否则 `403`。

### 前端轮询配置

「实时 K 线」页的自动刷新由 `app/web/kline.js` 控制，默认 **15 秒**，下拉框可选 `5 秒` / `15 秒` / `60 秒` / `关闭`（`0`）。切换粒度、范围、公司或点「刷新 ↻」时会带 `refresh=1` 强制回源；轮询请求不带 `refresh`，因此多数轮询会命中服务端缓存。页面切到后台（`document.hidden`）时跳过该次轮询，离开 K 线页即停止定时器。

### 实时性边界（重要）

**这不是实时行情。** 数据来自 Yahoo Finance chart 公共接口的延迟快照，可能延迟数分钟；`includePrePost=false`，不含盘前盘后。它适合看趋势和形态，不适合做交易决策依据。本项目不接券商、不自动交易、不保证行情准确性或连续性，也不构成投资建议。休市、停牌或该时段无成交时可能返回旧数据或空数据。

## 开源与隐私

MIT License。欢迎提交问题与改进。请勿在 issue 中粘贴密钥、Webhook、完整个人数据库或 Agent 会话。

模型费用由所选服务商收取。潮汐不会把你的配置发送给作者；启用 AI 时材料发给你配置的模型服务商，启用推送时报告发到你配置的飞书机器人。终端 Agent 使用你的系统用户权限，独立数据目录不等于安全沙箱。

新闻、市场数据及 Hermes 等第三方组件的使用边界见 [第三方说明](THIRD_PARTY_NOTICES.md)。
