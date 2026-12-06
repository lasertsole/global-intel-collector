'use strict';
/* 潮汐 · 实时 K 线视图
 * 原生 Canvas 绘制蜡烛图，不引入任何需要构建的图表库。
 * 数据来自本机 /api/kline（公共行情快照，非逐笔实时）。
 */
(function () {
  const COLORS = {
    up: '#d94a3d',        // 中国习惯：涨红
    down: '#2f9e6f',      // 跌绿
    flat: '#8a969c',
    grid: '#eef2f4',
    axis: '#94a1a7',
    crosshair: '#5b6b73',
    panel: '#ffffff',
    ink: '#182a32',
    lastLine: '#167c80'
  };
  const INTERVALS = ['1m', '5m', '15m', '30m', '1h', '1d'];
  const RANGE_FOR_INTERVAL = {
    '1m': ['1d', '5d'],
    '5m': ['1d', '5d', '1mo'],
    '15m': ['1d', '5d', '1mo'],
    '30m': ['1d', '5d', '1mo'],
    '1h': ['1d', '5d', '1mo', '3mo', '6mo'],
    '1d': ['1d', '5d', '1mo', '3mo', '6mo', '1y']
  };
  const RANGE_LABEL = { '1d': '1 天', '5d': '5 天', '1mo': '1 月', '3mo': '3 月', '6mo': '6 月', '1y': '1 年' };
  const INTERVAL_LABEL = { '1m': '1 分钟', '5m': '5 分钟', '15m': '15 分钟', '30m': '30 分钟', '1h': '1 小时', '1d': '1 天' };

  const el = {};
  const state = {
    symbol: '', interval: '5m', range: '1d', pollSeconds: 15,
    data: null, error: '', loading: false, fetches: 0, lastLoadedAt: null,
    active: false, hover: -1, hoverY: 0, timer: null, requestId: 0
  };

  const $ = (id) => document.getElementById(id);

  function fmtPrice(value) {
    if (value === null || value === undefined || !isFinite(value)) return '—';
    const abs = Math.abs(value);
    if (abs >= 1000) return value.toFixed(2);
    if (abs >= 10) return value.toFixed(2);
    if (abs >= 1) return value.toFixed(3);
    return value.toFixed(4);
  }

  function fmtVolume(value) {
    if (!value) return '0';
    if (value >= 1e9) return (value / 1e9).toFixed(2) + 'B';
    if (value >= 1e6) return (value / 1e6).toFixed(2) + 'M';
    if (value >= 1e3) return (value / 1e3).toFixed(1) + 'K';
    return String(value);
  }

  function timeZone() {
    return (state.data && state.data.timezone) || undefined;
  }

  function fmtTime(seconds, withDate) {
    const date = new Date(seconds * 1000);
    const options = { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: timeZone() };
    if (withDate) { options.month = '2-digit'; options.day = '2-digit'; }
    try {
      return new Intl.DateTimeFormat('zh-CN', options).format(date);
    } catch (error) {
      return date.toISOString().slice(11, 16);
    }
  }

  function fmtStamp(seconds) {
    const date = new Date(seconds * 1000);
    try {
      return new Intl.DateTimeFormat('zh-CN', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hour12: false, timeZone: timeZone()
      }).format(date);
    } catch (error) {
      return date.toISOString();
    }
  }

  function status(text, tone) {
    if (!el.status) return;
    el.status.textContent = text;
    el.status.dataset.tone = tone || '';
  }

  function readState() {
    const watchlist = (window.state && window.state.watchlist) || [];
    return watchlist;
  }

  async function loadWatchlist() {
    try {
      const response = await fetch('/api/state', { headers: { 'Accept': 'application/json' } });
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || '读取关注列表失败');
      const symbols = (value.watchlist || []).map((item) => item.symbol);
      const select = el.symbol;
      const previous = state.symbol || select.value;
      select.textContent = '';
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = symbols.length ? '我的关注' : '关注列表为空';
      select.appendChild(placeholder);
      symbols.forEach((symbol) => {
        const option = document.createElement('option');
        option.value = symbol;
        option.textContent = symbol;
        select.appendChild(option);
      });
      // 关注列表以外也允许手动输入代码，这里把上次的选择补回下拉。
      if (previous && !symbols.includes(previous)) {
        const option = document.createElement('option');
        option.value = previous;
        option.textContent = previous;
        select.appendChild(option);
      }
      select.value = previous || (symbols[0] || '');
      if (select.value) state.symbol = select.value;
    } catch (error) {
      status('关注列表读取失败：' + error.message, 'error');
    }
  }

  function syncRangeOptions() {
    const allowed = RANGE_FOR_INTERVAL[state.interval] || ['1d'];
    const select = el.range;
    select.textContent = '';
    allowed.forEach((range) => {
      const option = document.createElement('option');
      option.value = range;
      option.textContent = RANGE_LABEL[range] || range;
      select.appendChild(option);
    });
    if (!allowed.includes(state.range)) state.range = allowed[allowed.length - 1];
    select.value = state.range;
  }

  function renderLegend(candle) {
    if (!el.legend) return;
    if (!candle) { el.legend.textContent = ''; return; }
    const change = candle.open ? ((candle.close / candle.open - 1) * 100) : 0;
    el.legend.textContent = [
      fmtStamp(candle.t),
      '开 ' + fmtPrice(candle.open),
      '高 ' + fmtPrice(candle.high),
      '低 ' + fmtPrice(candle.low),
      '收 ' + fmtPrice(candle.close),
      (change >= 0 ? '+' : '') + change.toFixed(2) + '%',
      '量 ' + fmtVolume(candle.volume)
    ].join(' · ');
    el.legend.dataset.tone = change >= 0 ? 'up' : 'down';
  }

  function draw() {
    const canvas = el.canvas;
    if (!canvas) return;
    const data = state.data;
    const ratio = window.devicePixelRatio || 1;
    const cssWidth = canvas.clientWidth || 960;
    const cssHeight = canvas.clientHeight || 520;
    if (canvas.width !== Math.round(cssWidth * ratio) || canvas.height !== Math.round(cssHeight * ratio)) {
      canvas.width = Math.round(cssWidth * ratio);
      canvas.height = Math.round(cssHeight * ratio);
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);
    ctx.fillStyle = COLORS.panel;
    ctx.fillRect(0, 0, cssWidth, cssHeight);

    const candles = (data && data.candles) || [];
    if (!candles.length) {
      ctx.fillStyle = COLORS.axis;
      ctx.font = '14px -apple-system, "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(state.loading ? '正在获取 K 线…' : (state.error || '暂无 K 线数据'), cssWidth / 2, cssHeight / 2);
      state.geometry = null;
      return;
    }

    const padLeft = 10, padRight = 66, padTop = 10, padBottom = 24;
    const bottom = padBottom;
    const plotWidth = Math.max(10, cssWidth - padLeft - padRight);
    const plotHeight = cssHeight - padTop - bottom;
    const volumeHeight = Math.max(40, Math.round(plotHeight * 0.2));
    const gap = 8;
    const priceHeight = plotHeight - volumeHeight - gap;

    let low = Infinity, high = -Infinity, maxVolume = 0;
    for (const candle of candles) {
      if (candle.low < low) low = candle.low;
      if (candle.high > high) high = candle.high;
      if (candle.volume > maxVolume) maxVolume = candle.volume;
    }
    if (!isFinite(low) || !isFinite(high) || high === low) { high = low + 1; }
    const margin = (high - low) * 0.06;
    low -= margin; high += margin;

    const priceY = (price) => padTop + priceHeight - ((price - low) / (high - low)) * priceHeight;
    const step = plotWidth / candles.length;
    const bodyWidth = Math.max(1, Math.min(14, step * 0.68));
    const geometry = { padLeft, padRight, padTop, priceHeight, volumeHeight, gap, plotWidth, step, low, high, bottom, lowPrice: low, highPrice: high };
    state.geometry = geometry;

    ctx.strokeStyle = COLORS.grid;
    ctx.fillStyle = COLORS.axis;
    ctx.font = '11px -apple-system, "Microsoft YaHei", sans-serif';
    ctx.lineWidth = 1;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    for (let i = 0; i <= 4; i += 1) {
      const y = padTop + (priceHeight * i) / 4;
      const price = high - ((high - low) * i) / 4;
      ctx.beginPath();
      ctx.moveTo(padLeft, Math.round(y) + 0.5);
      ctx.lineTo(padLeft + plotWidth, Math.round(y) + 0.5);
      ctx.stroke();
      ctx.fillText(fmtPrice(price), padLeft + plotWidth + 8, y);
    }

    // 时间轴：按可用宽度均匀放 4~6 个刻度，避免重叠。
    const tickCount = Math.max(2, Math.min(6, Math.floor(plotWidth / 110)));
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (let i = 0; i < tickCount; i += 1) {
      const index = Math.round((candles.length - 1) * (i / (tickCount - 1)));
      const candle = candles[index];
      const x = padLeft + step * index + step / 2;
      ctx.fillText(fmtTime(candle.t, state.range !== '1d'), x, padTop + priceHeight + gap + volumeHeight + 6);
    }

    // 成交量
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    const volumeTop = padTop + priceHeight + gap;
    for (let i = 0; i < candles.length; i += 1) {
      const candle = candles[i];
      const ratioVolume = maxVolume ? candle.volume / maxVolume : 0;
      const height = Math.max(candle.volume ? 1 : 0, ratioVolume * volumeHeight);
      const x = padLeft + step * i + (step - bodyWidth) / 2;
      ctx.fillStyle = candle.close >= candle.open ? COLORS.up : COLORS.down;
      ctx.globalAlpha = 0.45;
      ctx.fillRect(x, volumeTop + volumeHeight - height, bodyWidth, height);
      ctx.globalAlpha = 1;
    }

    // 蜡烛：影线 + 实体
    for (let i = 0; i < candles.length; i += 1) {
      const candle = candles[i];
      const color = candle.close > candle.open ? COLORS.up : (candle.close < candle.open ? COLORS.down : COLORS.flat);
      const x = padLeft + step * i + step / 2;
      const wickTop = priceY(candle.high);
      const wickBottom = priceY(candle.low);
      const openY = priceY(candle.open);
      const closeY = priceY(candle.close);
      ctx.strokeStyle = color;
      ctx.lineWidth = Math.min(1.4, Math.max(1, step * 0.12));
      ctx.beginPath();
      ctx.moveTo(Math.round(x) + 0.5, wickTop);
      ctx.lineTo(Math.round(x) + 0.5, wickBottom);
      ctx.stroke();
      const top = Math.min(openY, closeY);
      const height = Math.max(1, Math.abs(closeY - openY));
      ctx.fillStyle = color;
      ctx.fillRect(Math.round(x - bodyWidth / 2), Math.round(top), Math.max(1, Math.round(bodyWidth)), Math.max(1, Math.round(height)));
    }

    // 最新价虚线
    const last = candles[candles.length - 1];
    const lastY = priceY(last.close);
    ctx.strokeStyle = COLORS.lastLine;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(padLeft, Math.round(lastY) + 0.5);
    ctx.lineTo(padLeft + plotWidth, Math.round(lastY) + 0.5);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = COLORS.lastLine;
    const label = fmtPrice(last.close);
    ctx.font = '11px -apple-system, "Microsoft YaHei", sans-serif';
    const labelWidth = ctx.measureText(label).width + 12;
    ctx.fillRect(padLeft + plotWidth + 2, lastY - 9, labelWidth, 18);
    ctx.fillStyle = '#ffffff';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, padLeft + plotWidth + 8, lastY);

    // 十字光标
    if (state.hover >= 0 && state.hover < candles.length) {
      const candle = candles[state.hover];
      const x = padLeft + step * state.hover + step / 2;
      const y = Math.max(padTop, Math.min(padTop + priceHeight, state.hoverY || padTop));
      ctx.fillStyle = 'rgba(22, 124, 128, 0.08)';
      ctx.fillRect(padLeft + step * state.hover, padTop, step, priceHeight);
      ctx.strokeStyle = COLORS.crosshair;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(Math.round(x) + 0.5, padTop);
      ctx.lineTo(Math.round(x) + 0.5, padTop + plotHeight);
      ctx.moveTo(padLeft, Math.round(y) + 0.5);
      ctx.lineTo(padLeft + plotWidth, Math.round(y) + 0.5);
      ctx.stroke();
      ctx.setLineDash([]);
      const price = high - ((y - padTop) / priceHeight) * (high - low);
      const priceLabel = fmtPrice(price);
      ctx.fillStyle = COLORS.crosshair;
      const width = ctx.measureText(priceLabel).width + 12;
      ctx.fillRect(padLeft + plotWidth + 2, y - 9, width, 18);
      ctx.fillStyle = '#ffffff';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(priceLabel, padLeft + plotWidth + 8, y);
      renderLegend(candle);
      showTip(candle, x, cssWidth);
    } else {
      renderLegend(last);
      hideTip();
    }

    if (el.title) {
      const currency = (data && data.currency) || '';
      el.title.textContent = (data ? data.symbol : state.symbol) + ' · ' + (INTERVAL_LABEL[state.interval] || state.interval) +
        ' · ' + (RANGE_LABEL[state.range] || state.range) + ' · ' + candles.length + ' 根' + (currency ? ' · ' + currency : '');
    }
  }

  function showTip(candle, x, cssWidth) {
    const tip = el.tip;
    if (!tip) return;
    tip.hidden = false;
    tip.textContent = '';
    const rows = [
      ['时间', fmtStamp(candle.t)],
      ['开', fmtPrice(candle.open)],
      ['高', fmtPrice(candle.high)],
      ['低', fmtPrice(candle.low)],
      ['收', fmtPrice(candle.close)],
      ['量', fmtVolume(candle.volume)]
    ];
    rows.forEach(([key, value]) => {
      const row = document.createElement('div');
      const name = document.createElement('span');
      name.textContent = key;
      const amount = document.createElement('strong');
      amount.textContent = value;
      row.appendChild(name);
      row.appendChild(amount);
      tip.appendChild(row);
    });
    const width = 168;
    const left = x + 16 + width > cssWidth ? x - width - 16 : x + 16;
    tip.style.left = Math.max(4, left) + 'px';
    tip.style.top = '54px';
  }

  function hideTip() {
    if (el.tip) el.tip.hidden = true;
  }

  async function load(options) {
    const settings = options || {};
    if (!state.symbol) {
      status('先添加一家关注公司，或手动输入代码', 'error');
      draw();
      return;
    }
    const requestId = ++state.requestId;
    state.loading = true;
    if (!settings.silent) status('正在获取 ' + state.symbol + ' 的 K 线…');
    draw();
    const query = new URLSearchParams({ symbol: state.symbol, interval: state.interval, range: state.range });
    if (settings.refresh) query.set('refresh', '1');
    try {
      const response = await fetch('/api/kline?' + query.toString(), { headers: { 'Accept': 'application/json' } });
      const value = await response.json().catch(() => ({}));
      if (requestId !== state.requestId) return;  // 旧请求直接丢弃，避免闪回
      if (!response.ok) throw new Error(value.error || ('HTTP ' + response.status));
      state.data = value;
      state.error = '';
      state.fetches += 1;
      state.lastLoadedAt = new Date();
      const cache = value.cache || {};
      const bits = [value.count + ' 根 ' + state.interval + ' K 线'];
      if (value.exchange) bits.push(value.exchange);
      bits.push(cache.hit ? '缓存 ' + Math.round(cache.age) + ' 秒' : '刚更新');
      if (value.stale) bits.push('⚠ 上游暂不可用，显示旧数据');
      status(bits.join(' · ') + ' · ' + state.lastLoadedAt.toLocaleTimeString('zh-CN'), value.stale ? 'warn' : 'ok');
      if (value.warning && !value.stale) status(value.warning, 'warn');
    } catch (error) {
      if (requestId !== state.requestId) return;
      state.error = error.message || 'K 线获取失败';
      state.data = null;
      status('K 线获取失败：' + state.error, 'error');
    } finally {
      if (requestId === state.requestId) {
        state.loading = false;
        draw();
      }
    }
  }

  function startPolling() {
    stopPolling();
    if (!state.pollSeconds) return;
    state.timer = setInterval(() => {
      if (document.hidden) return;      // 页面在后台就不打扰公共 API
      load({ silent: true });
    }, state.pollSeconds * 1000);
  }

  function stopPolling() {
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
  }

  function activate(name) {
    state.active = name === 'kline';
    if (!state.active) { stopPolling(); hideTip(); return; }
    if (!state.symbol) {
      loadWatchlist().then(() => {
        if (state.symbol) load();
        else { status('关注列表为空：先在「我的关注」添加公司，或手动输入代码', 'error'); draw(); }
      });
    } else if (!state.data) {
      load();
    }
    draw();
    startPolling();
  }

  function wire() {
    el.canvas = $('kline-canvas');
    el.tip = $('kline-tip');
    el.status = $('kline-status');
    el.legend = $('kline-legend');
    el.title = $('kline-title');
    el.symbol = $('kline-symbol');
    el.interval = $('kline-interval');
    el.range = $('kline-range');
    el.poll = $('kline-poll');
    el.manual = $('kline-manual');
    if (!el.canvas) return;

    el.interval.textContent = '';
    INTERVALS.forEach((interval) => {
      const option = document.createElement('option');
      option.value = interval;
      option.textContent = INTERVAL_LABEL[interval] || interval;
      el.interval.appendChild(option);
    });
    el.interval.value = state.interval;
    syncRangeOptions();

    const reload = () => load({ refresh: true });

    el.symbol.onchange = () => {
      state.symbol = el.symbol.value;
      if (el.manual) el.manual.value = '';
      if (state.symbol) reload();
    };
    el.interval.onchange = () => {
      state.interval = el.interval.value;
      syncRangeOptions();
      reload();
    };
    el.range.onchange = () => {
      state.range = el.range.value;
      reload();
    };
    el.poll.onchange = () => {
      state.pollSeconds = Number(el.poll.value) || 0;
      startPolling();
      status(state.pollSeconds ? '每 ' + state.pollSeconds + ' 秒自动刷新（公共快照，非逐笔）' : '已关闭自动刷新');
    };
    $('kline-reload').onclick = reload;
    if (el.manual) {
      el.manual.onkeydown = (event) => {
        if (event.key !== 'Enter') return;
        const symbol = el.manual.value.trim().toUpperCase();
        if (!symbol) return;
        state.symbol = symbol;
        el.manual.value = '';
        reload();
      };
    }

    el.canvas.addEventListener('mousemove', (event) => {
      const geometry = state.geometry;
      if (!geometry || !state.data) return;
      const rect = el.canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      const index = Math.floor((x - geometry.padLeft) / geometry.step);
      state.hover = index >= 0 && index < state.data.candles.length ? index : -1;
      state.hoverY = y;
      draw();
    });
    el.canvas.addEventListener('mouseleave', () => {
      state.hover = -1;
      draw();
    });
    new ResizeObserver(() => draw()).observe(el.canvas);
    window.addEventListener('hashchange', () => {
      if (location.hash === '#kline') activate('kline');
    });
  }

  window.TideKline = {
    activate,
    state,
    redraw: draw,
    load
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
  else wire();
})();
