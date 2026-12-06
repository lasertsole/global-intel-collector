# 测试记录（四类 + 自包含发行包冒烟）

运行环境：Linux（aarch64），Python 3.13.12，Chromium（Playwright 1.65.3 headless）。
全部数字来自本机真实执行，不是推断。上游行情在冒烟/e2e 中使用本地夹具（patch `core.get_json`），
因为本机 DNS 把 `query1.finance.yahoo.com` 解析到 `198.18.0.183`（基准测试网段），会被项目自带的
SSRF 防护判定为内网地址——这条降级路径本身也被冒烟覆盖。

## 汇总

| 类别 | 命令 | 结果 |
| --- | --- | --- |
| 1. 冒烟 | `python3 tests/smoke_kline.py` | **17 passed / 0 failed** |
| 2. 功能 | `python3 -m unittest discover -s tests -p 'test_kline.py' -v` | **Ran 32 tests — OK** |
| 3. 回归 | `python3 -m unittest discover -s tests -v` | **Ran 91 tests — OK (skipped=1)** |
| 4. e2e | `python3 tests/e2e_kline.py --record docs/e2e-record.md` | **8 passed / 0 failed（playwright 真浏览器）** |
| 5. 发行包 | `python3 scripts/build_bundle.py && python3 tests/smoke_bundle.py` | **13 passed / 0 failed（解压后在 PATH 无 python 的环境启动）** |

## 1. 冒烟测试

`tests/smoke_kline.py`：真起 `python3 tide.py web --port <空闲端口> --no-browser` 子进程，HTTP 打真实路由。

```
PASS  服务在 25 秒内启动并监听 127.0.0.1:42655
PASS  GET / 返回 200
PASS  首页含 K 线画布节点
PASS  首页加载 /kline.js
PASS  首页仍含原有导航
PASS  GET /kline.js 返回 200
PASS  K 线脚本声明 TideKline 入口
PASS  K 线脚本用 Canvas 2D 绘制
PASS  K 线脚本支持 5/15/60 秒轮询
PASS  CSP 仍然禁止内联脚本
PASS  GET /api/state 返回 200 且含 watchlist
PASS  GET /api/kline 返回 200 或 502（本机为 502 + 「信息源不能指向本机或内网地址」）
PASS  非法 interval 返回 400 + error
PASS  非法代码返回 400
PASS  非法 粒度/范围 组合返回 400
PASS  无 token 的 POST 仍被 403 拦截（回归保护）
PASS  新手教程路由未受影响
冒烟结果：17 passed, 0 failed, 共 17 项
服务退出码：-15
```

## 2. 功能测试（`tests/test_kline.py`，32 例）

覆盖：OHLCV 结构与排序/四舍五入；脏数据跳过（None、`high<low`、收盘越界、非有限、`volume=None→0`）；
空 result / chart.error / 缺 indicators → `ValueError`；参数与粒度-范围组合校验；缓存命中/未过期/过期/
强制刷新/按 key 隔离/上限 128；过期超过 6 小时后不再回退而是抛 `KlineUpstreamError`；
HTTP 路由 200 透传、400（ValueError）、502（上游失败与 HTTP 500）、refresh 透传。

```
Ran 32 tests in 4.529s
OK
```

## 3. 回归测试

原 6 个测试文件（`test_core` / `test_feishu_app` / `test_gic_integration` / `test_http` /
`test_watch` / `test_workflows`）在新增 `test_kline.py` 后仍全绿：

```
Ran 91 tests in 7.771s
OK (skipped=1)
```

## 4. e2e（真浏览器）

`tests/e2e_kline.py`：进程内起真实 `ThreadingHTTPServer`（`server.Handler`）+ 内置 Yahoo 夹具，
Playwright Chromium 打开 `/#kline`，直接读 canvas 像素、悬浮、切轮询。

```
PASS  浏览器打开 /#kline 并拿到 K 线数据  · 48 根 · canvas 940x520
PASS  canvas 真的绘制了图形（非白像素）  · painted=63355
PASS  图表标题含代码与粒度  · AAPL · 5 分钟 · 1 天 · 48 根 · USD
PASS  悬停出现十字光标提示  · tip visible=True
PASS  提示含 OHLC 字段  · 2024/12/31 16:45 · 开 185.25 · 高 185.75 · 低 185.07 · 收 185.57 · +0.17% · 量 172.5K
PASS  5 秒轮询触发自动刷新  · fetches 1 -> 2
PASS  手动刷新后状态栏更新  · 48 根 5m K 线 · NasdaqGS · 刚更新
PASS  浏览器侧确实请求了 /api/kline  · 3 次请求
e2e 结果：8 passed, 0 failed
```

降级路径同样可运行（`--http`）：本机在未安装 Chromium 内核时曾以 `http-fallback` 模式跑到 14/14，
记录见提交历史中的早期版本；现在 Chromium 已安装，默认走 playwright。

## 5. 自包含发行包冒烟

`python3 scripts/build_bundle.py` 先产出 `dist/Tide-0.4.0-gic-linux-aarch64.tar.gz`（40.9 MB，
解压后 107.7 MB，31 个文件）；随后 `tests/smoke_bundle.py` 把归档解压到全新临时目录，
**把 `PATH` 指向不存在的目录**（等价于目标机没有 python）、不设 `TIDE_HOME`，
再用本机 fixture 顶替行情上游启动：

```
归档：dist/Tide-0.4.0-gic-linux-aarch64.tar.gz  (40.9 MB)
PASS  归档解压后主程序存在且可执行  · unpacked/Tide-0.4.0-gic-linux-aarch64/tide
PASS  包内含 Python 运行时（_internal/libpython 或 python dll）  · README-BUNDLE.md, _internal, tide, tide.sh
PASS  在 PATH 无 python 的干净环境里启动成功  · port=40767
PASS  GET / 返回 200 且是潮汐首页  · status=200
PASS  首页含 K 线画布与 /kline.js
PASS  GET /kline.js 返回 200  · status=200
PASS  GET /api/state 返回 200  · status=200
PASS  包内 /api/kline 返回 200 且带 48 根 OHLCV  · status=200 count=48
PASS  OHLCV 字段齐全
PASS  保留非实时声明
PASS  非法参数返回 400  · status=400
PASS  数据默认写在解压目录（绿色版）  · ['config', 'data', 'logs', 'reports']
PASS  发行的可执行文件没有拉起系统 python  · 后代进程 0 个；无
发行包冒烟：13 passed, 0 failed, 共 13 项
```

说明：

- 包内 `_internal/libpython3.13.so.1.0` 就是自带的运行时；启动日志显示数据目录落在解压目录下，
  即「绿色版」行为。
- 打包只带 `config` 的三个公开模板（`README.md` / `gic_sources.json` / `gic_rules.json`），
  本机 `config/settings.json`、`secrets.json` 这类用户状态不会进包（构建脚本里显式白名单）。
- `TIDE_KLINE_BASE` 只允许指向 `127.0.0.1/localhost`，用于这条冒烟；对外部地址会直接报错，
  避免变成绕过 SSRF 防护的后门。

## 复现命令

```bash
# 四类测试
python3 tests/smoke_kline.py
python3 -m unittest discover -s tests -p 'test_kline.py' -v
python3 -m unittest discover -s tests -v
python3 tests/e2e_kline.py --record docs/e2e-record.md

# 自包含发行包（构建期需要：python3 -m pip install pyinstaller）
python3 scripts/build_bundle.py
python3 tests/smoke_bundle.py
```

