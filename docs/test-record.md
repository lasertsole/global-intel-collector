# 测试记录（四类 + 桌面壳冒烟）

运行环境：Linux（aarch64），Python 3.13.12，Rust 1.98.0，Chromium（Playwright 1.65.3 headless）。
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
| 附加. 桌面壳 | `python3 /tmp/desk_smoke.py`（Xvfb + 真实二进制） | **2 / 2 PASS** |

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

## 5. 附加：桌面壳 Linux 构建（cargo build）

```console
$ cd desktop/src-tauri && cargo build
   Compiling tide-desktop v0.4.0 (/home/honor/Desktop/project/global-intel-collector/desktop/src-tauri)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 2m 14s
$ echo $?
0
```

增量重编（改完 main.rs 的 SIGTERM 转发 + TIDE_EXIT_AFTER_MS 钩子后）：

```console
$ cargo build
   Compiling tide-desktop v0.4.0 (/home/honor/Desktop/project/global-intel-collector/desktop/src-tauri)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 19.20s
$ echo $?
0
```

产物：`desktop/src-tauri/target/debug/tide-desktop`（196 MB，debug 带符号）。
构建期只出现过 2 个 `function_casts_as_integer` 警告（`signal()` 的 handler 转型），
已改为 `as *const () as libc::sighandler_t` 后消除，最终为 0 警告。

## 6. 附加：桌面壳启动/停止冒烟（Xvfb）

编译产物 `desktop/src-tauri/target/debug/tide-desktop`，在 Xvfb 虚拟显示里真跑：

```
[1] 启动: HTTP=200 python_child=['15706']
[1] 正常退出: app_exit=0 残留python=none -> PASS
[2] SIGTERM: HTTP=200 python_child=['16169'] 残留python=none -> PASS
```

即：壳能拉起 Python 服务并让 `GET /` 返回 200；窗口正常退出与 `kill`（SIGTERM）两条路径都不会留下孤儿进程。

### 6.1 窗口确实被创建（X11 层验证）

```
$ python3 /tmp/desk_window_check.py
HTTP=200 窗口id=['62914563'] 可见窗口数=5 标题='潮汐 Tide · 全球情报版'
PASS
```

即壳不只是「起了个 HTTP 服务」：X11 下确实存在标题为 `潮汐 Tide · 全球情报版` 的原生窗口（xdotool 查得），
且该窗口运行时本地服务返回 200。

## 复现命令

```bash
python3 tests/smoke_kline.py
python3 -m unittest discover -s tests -p 'test_kline.py' -v
python3 -m unittest discover -s tests -v
python3 tests/e2e_kline.py --record docs/e2e-record.md
cd desktop/src-tauri && cargo build
```
