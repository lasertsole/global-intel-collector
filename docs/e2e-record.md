# K 线端到端（e2e）运行记录

- 运行时间：2026-12-06 14:56:35 CST
- 模式：`playwright`
- Python：3.13.12
- 上游：内置 Yahoo chart 夹具（patch `core.get_json`），不依赖真实网络
- 结果：**8 passed / 0 failed**

## 明细

| 结果 | 断言 | 证据 |
| --- | --- | --- |
| ✅ | 浏览器打开 /#kline 并拿到 K 线数据 | 48 根 · canvas 940x520 |
| ✅ | canvas 真的绘制了图形（非白像素） | painted=63355 |
| ✅ | 图表标题含代码与粒度 | AAPL · 5 分钟 · 1 天 · 48 根 · USD |
| ✅ | 悬停出现十字光标提示 | tip visible=True |
| ✅ | 提示含 OHLC 字段 | 2024/12/31 16:45 · 开 185.25 · 高 185.75 · 低 185.07 · 收 185.57 · +0.17% · 量 172.5K |
| ✅ | 5 秒轮询触发自动刷新 | fetches 1 -> 2 |
| ✅ | 手动刷新后状态栏更新 | 48 根 5m K 线 · NasdaqGS · 刚更新 · 14:56:34 |
| ✅ | 浏览器侧确实请求了 /api/kline | 3 次请求 |

## 复现

```bash
python3 tests/e2e_kline.py --record docs/e2e-record.md
```
