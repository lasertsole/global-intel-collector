# 虚拟币 K 线支持计划

> 创建日期：2026-12-07
> 目标：在「实时 K 线」页提供常用虚拟币的快速选择，无需手动输入代码即可查看 BTC/ETH 等币种的蜡烛图。

## 一、现状评估

通过阅读代码确认的事实（不臆测）：

1. **K 线页面已存在**：`app/web/index.html` 有「实时 K 线」页，`app/web/kline.js` 用原生 Canvas 画蜡烛图。
2. **数据链路已通**：`/api/kline`（`app/server.py:271`）→ `core.kline()`（`app/core.py`，`kline()` 函数）→ Yahoo Finance 公共 chart 接口 `query1.finance.yahoo.com/v8/finance/chart/<symbol>`。
3. **代码校验已兼容虚拟币**：`KLINE_SYMBOL_RE = re.compile(r"[A-Z0-9^][A-Z0-9.\-=^]{0,14}")`（`core.py:469`）允许 `-`，所以 `BTC-USD`、`ETH-USD` 这类 Yahoo 交易对代码**已经能通过校验**并被 Yahoo 接受。
4. **UI 仅依赖 watchlist**：`kline.js` 的「公司」下拉只从 `/api/state` 的 `watchlist` 填充，外加一个「手动代码」输入框。没有任何虚拟币预置列表，也没有币种分类。
5. **未做币种适配**：`parse_kline` 只取 OHLCV，价格精度固定 4 位小数（`round(open_price, 4)`）。对 BTC（几万美元）4 位小数够用，但对低价币会显得过细；非阻塞问题。
6. **无逐币实时行情保证**：AGENTS.md 明确「不声称做过行情验证」；Yahoo 是延迟快照，仅作走势参考。

**结论**：后端无需改动即可支持虚拟币 K 线；工作集中在 UI 层增加常用币种入口 + 文案说明，并补充对应测试。

## 二、方案

最小改动原则：**只在 K 线页加一组「常用虚拟币」预设**，复用现有 `/api/kline` 与校验逻辑，不新增后端接口、不新增依赖。

### 2.1 前端改动（`app/web/index.html` + `app/web/kline.js`）

- 在「公司」下拉里，watchlist 选项之后增加一个 `optgroup`「常用虚拟币」，预置：
  - BTC-USD（比特币）
  - ETH-USD（以太坊）
  - BNB-USD
  - SOL-USD
  - XRP-USD
  - DOGE-USD
  - ADA-USD
  - （后续可在 `kline.js` 顶部常量里增减，不必动后端）
- 页面 `intro` 文案补充一句：虚拟币为 Yahoo 上的 `-USD` 交易对，24 小时交易，延迟数分钟，非逐笔实时，不构成投资建议。
- `kline.js` 顶部新增 `CRYPTO_PRESETS` 常量；`loadWatchlist()` 渲染下拉时拼上该 optgroup。
- 选币种后行为与股票一致：走 `state.symbol` → `/api/kline`，无需特判。

### 2.2 后端改动（`app/core.py`）

- **不修改校验/解析/缓存逻辑**。`KLINE_SYMBOL_RE` 已兼容 `-USD`。
- 仅在 `kline()` 返回的 `note` 字段里，对 `-USD` 结尾的 symbol 追加「虚拟币 24h 交易，可能延迟数分钟」提示（可选，纯文案）。

### 2.3 测试（`tests/test_kline.py`）

- 新增用例：`BTC-USD` 经 `_kline_arguments` 校验通过（验证正则不误拒）。
- 新增用例：用 `YAHOO_PAYLOAD` 构造一份 BTC 价格量级（如 65000）的响应，`parse_kline` 正确解析且 `currency` 字段透传。
- 不新增对 Yahoo 真实网络的测试（项目一贯不依赖外网）。

### 2.4 不做的事

- ❌ 不接币安/欧易等交易所专用 API（超出「Yahoo 快照」范围，且涉及外部依赖与合规）。
- ❌ 不做币安实时逐笔、不保证 24h 连续行情。
- ❌ 不在 watchlist 里硬塞币种（保持关注列表由用户管理）。
- ❌ 不改价格精度算法（保持现状，避免引入回归）。

## 三、步骤清单

- [ ] 1. `app/web/kline.js`：新增 `CRYPTO_PRESETS` 常量，`loadWatchlist()` 拼接虚拟币 optgroup。
- [ ] 2. `app/web/index.html`：更新 K 线页 `intro` 文案，说明虚拟币来源与延迟。
- [ ] 3. `app/core.py`（可选）：`kline()` 返回 note 中对 `-USD` symbol 追加虚拟币提示文案。
- [ ] 4. `tests/test_kline.py`：新增 BTC-USD 校验 + 解析用例。
- [ ] 5. `python3 -m unittest discover -s tests -v` 全量回归（在干净临时 TIDE_HOME 下）。
- [ ] 6. 本地启动服务，K 线页选 BTC-USD 肉眼确认能出图（截图存 `.local-work/`，不进 handoff 目录）。

## 四、风险与边界

- **Yahoo 可能不返回某些币种**：若某 `-USD` 代码在 Yahoo 无对应，`parse_kline` 会抛「行情源没有返回数据」，前端按现有错误提示展示即可，不特殊处理。
- **Yahoo 接口变更/限流**：已有 `KlineUpstreamError` + 旧缓存回退机制覆盖，虚拟币走同一通道，无需额外容错。
- **合规文案**：所有虚拟币相关文案保持「非投资建议、延迟快照」基调，与现有股票 K 线一致。
- **不违反 AGENTS.md**：标准库实现、无 CDN/构建、无外部依赖新增、不在 docs/ 留开发笔记。

## 五、验收标准

1. K 线页下拉出现「常用虚拟币」分组，包含至少 6 个币种。
2. 选择 BTC-USD 能正常渲染蜡烛图（依赖 Yahoo 可达；离线时回退旧缓存或提示上游不可用，不崩页）。
3. `test_kline.py` 全部通过，且新增用例覆盖虚拟币代码校验与解析。
4. `python3 -m unittest discover -s tests -v` 全绿。
