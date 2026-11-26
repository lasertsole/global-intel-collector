# 潮汐 Tide · 全球情报版

**给你的第一位 Agent，一份真正有用的工作：关注美股公司，也关注全球市场正在发生的大事。**

本仓库是 [Easton-Mei/tide-community](https://github.com/Easton-Mei/tide-community) 的 fork。在保留原潮汐本地网页、Python 情报工具与可选 Hermes Agent 的基础上，整合了纯脚本全球情报采集器 `gic`：12 个公开 RSS/Atom 源、关键词规则分类与影响打分、SQLite 去重、JSON/Markdown 报告。**全球采集器不调用 AI、不需要模型密钥、无第三方 Python 依赖。**

中文界面、无需前端构建、基础功能零第三方 Python 依赖。与作者私人使用的潮汐系统完全独立。

![潮汐控制台](docs/images/overview.png)

## 从这里开始

第一次接触 Agent？先看 [新手教程](docs/新手教程.md)：理解采集与 AI 的分工，并获取可复制给 TRAE、CodeBuddy、Qoder 等本地 AI 工具的安装提示词。

1. 安装 **Python 3.11 或更新版本**：[Python 官网](https://www.python.org/downloads/)。Hermes 安装器会单独准备 Python 3.14。
2. 下载 [最新发布包](https://github.com/Easton-Mei/tide-community/releases)，**解压到一个新文件夹**。
3. macOS 双击 `启动潮汐.command`；Windows 双击 `启动潮汐.bat`；Linux 执行 `bash start.sh`。
4. 浏览器打开 `http://127.0.0.1:8765`，点击 **体验演示简报**。演示无需联网和密钥。
5. 在「我的关注」添加公司，在首页点击 **采集并生成**。真实源需要网络。

如果 macOS 不允许直接启动，在终端进入文件夹执行 `bash 启动潮汐.command`。Windows 安装 Python 时勾选加入 PATH。首次启动可能需要允许浏览器打开本地地址。

> 下载源码就能运行基础版。发布包不含 Python、Hermes 本体或 API 额度；Hermes 是后续可选安装项。基础版并非一个完全离线的新闻服务，只有演示是离线的。

## 能做什么

- **公司关注**：内置 15 家常见公司的身份映射；其中部分附带官方 RSS。其他代码通过 SEC 公司目录验证，需填写 SEC 联系标识。
- **公开情报**：RSS/Atom、SEC 申报文件元数据、Yahoo 公共行情快照。
- **来源接入**：粘贴 RSS 或官网地址 → 发现订阅 → 预览 → 验证后保存。
- **报告**：规则报告无需模型；配置 OpenAI 兼容 API 后，AI 写成结论先行、简短好读的简报，原始底稿另存可查。
- **持续运行**：每天 1～2 个定时简报、历史去重、来源健康、可选飞书推送（自定义机器人 Webhook，或飞书应用 `config/feishu.env`）。
- **突发提醒**：每 5～60 分钟检查一次关注公司的官方新闻和 SEC 公告，发现新消息后可选推送飞书；可选股价异动提醒。平时检查不调用模型；可选「AI 复核」，只在出现新消息时让模型判断轻重，只推重要的。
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

## 开源与隐私

MIT License。欢迎提交问题与改进。请勿在 issue 中粘贴密钥、Webhook、完整个人数据库或 Agent 会话。

模型费用由所选服务商收取。潮汐不会把你的配置发送给作者；启用 AI 时材料发给你配置的模型服务商，启用推送时报告发到你配置的飞书机器人。终端 Agent 使用你的系统用户权限，独立数据目录不等于安全沙箱。

新闻、市场数据及 Hermes 等第三方组件的使用边界见 [第三方说明](THIRD_PARTY_NOTICES.md)。
