const state = { dashboard: null, selected: null, chart: null, period: '1d', chartWindow: null,
  colorConvention: localStorage.getItem('argus-color-convention') || 'redUp', graph: null,
  chartDrag: null, strategyFocus:null, factorFocus:null, realtimeBusy:false, _chartLoading:false, _lastRealtimeChartAt:0 };
const $ = (selector) => document.querySelector(selector);
const money = (value, digits = 2) => Number(value).toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
const pct = (value) => `${Number(value) >= 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
const safe = (value) => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const chartThemeColor = (name,fallback) => typeof getComputedStyle==='function' ? getComputedStyle(document.documentElement).getPropertyValue(name).trim()||fallback : fallback;
const chartTrendColor = value => Number(value)>=0?(state.colorConvention==='redUp'?chartThemeColor('--red','#c83144'):chartThemeColor('--green','#087e5c')):(state.colorConvention==='redUp'?chartThemeColor('--green','#087e5c'):chartThemeColor('--red','#c83144'));

/* ---------- Full-UI Dimmed Loading Overlay & Per-View AbortController ---------- */
const _rtViewAbortSlots = new Map();
function beginViewAbort(slot) {
  const prev = _rtViewAbortSlots.get(slot);
  if (prev) {
    try { prev.abort(); } catch (_) {}
  }
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  if (ctrl) _rtViewAbortSlots.set(slot, ctrl);
  return ctrl;
}
function abortViewSlot(slot) {
  const prev = _rtViewAbortSlots.get(slot);
  if (prev) {
    _rtViewAbortSlots.delete(slot);
    try { prev.abort(); } catch (_) {}
  }
}
function abortViewRequests(route) {
  if (!route) return;
  if (route === 'overview') {
    abortViewSlot('overviewChart');
    for (const k of Array.from(_rtViewAbortSlots.keys())) {
      if (k === 'overviewStrategyChart' || k.startsWith('overviewStrategyChart:')) {
        abortViewSlot(k);
      }
    }
  } else if (route === 'marketquote') {
    abortViewSlot('marketQuote');
  } else if (route === 'graphs') {
    abortViewSlot('eventGraph');
    abortViewSlot('eventGraphList');
  } else if (route === 'strategyrefs') {
    abortViewSlot('strategyrefs');
  } else if (route === 'reports') {
    abortViewSlot('reports');
  } else if (route === 'models' || route === 'strategy') {
    abortViewSlot('backtest');
  } else if (route === 'skills') {
    abortViewSlot('skills');
  }
}

const RoofTopUiLoading = (() => {
  let seq = 0;
  const active = new Map(); // token -> { view, key, label, sublabel, timer }

  function ensureOverlayEl() {
    if (typeof document === 'undefined' || !document.body) return null;
    let el = document.getElementById('rtFullUiLoadingOverlay');
    if (!el) {
      el = document.createElement('div');
      el.id = 'rtFullUiLoadingOverlay';
      el.className = 'rt-fullui-loading-overlay';
      el.setAttribute('role', 'progressbar');
      el.setAttribute('aria-busy', 'true');
      el.setAttribute('aria-live', 'polite');
      el.hidden = true;
      el.innerHTML = '<div class="rt-fullui-loading-card"><div class="rt-fullui-spinner" aria-hidden="true"></div><div id="rtFullUiLoadingLabel" class="rt-fullui-loading-label"></div><div id="rtFullUiLoadingSub" class="rt-fullui-loading-sub" hidden></div></div>';
      document.body.appendChild(el);
    }
    return el;
  }

  function isViewCurrentlyActive(view) {
    if (!view) return true;
    if (state.currentView) return state.currentView === view;
    const viewEl = typeof document !== 'undefined' ? document.getElementById(view + 'View') : null;
    return Boolean(viewEl && viewEl.classList?.contains('active'));
  }

  function syncDom() {
    const el = ensureOverlayEl();
    if (!el) return;
    let latest = null;
    for (const entry of active.values()) {
      if (isViewCurrentlyActive(entry.view)) latest = entry;
    }
    if (latest) {
      const lbl = document.getElementById('rtFullUiLoadingLabel');
      const sub = document.getElementById('rtFullUiLoadingSub');
      const isEn = Boolean(window.RoofTopI18n?.isEn?.());
      if (lbl) lbl.textContent = latest.label || (isEn ? 'Loading complete historical data…' : '正在加载完整历史数据…');
      if (sub) {
        if (latest.sublabel) {
          sub.textContent = latest.sublabel;
          sub.hidden = false;
        } else {
          sub.textContent = '';
          sub.hidden = true;
        }
      }
      el.hidden = false;
      el.classList.add('is-visible');
      document.body?.classList?.add('rt-ui-loading-dimmed');
    } else {
      el.classList.remove('is-visible');
      el.hidden = true;
      document.body?.classList?.remove('rt-ui-loading-dimmed');
    }
  }

  function begin(opts = {}) {
    const token = ++seq;
    const view = opts.view || '';
    const maxMs = Number(opts.maxMs) > 0 ? Number(opts.maxMs) : 28000;
    const entry = {
      view,
      key: opts.key || String(token),
      label: opts.label || '',
      sublabel: opts.sublabel || '',
      timer: typeof window !== 'undefined' && typeof window.setTimeout === 'function'
        ? window.setTimeout(() => end(token), maxMs)
        : null,
    };
    active.set(token, entry);
    syncDom();
    return token;
  }

  function end(token) {
    if (!token) return;
    const entry = active.get(token);
    if (!entry) return;
    if (entry.timer != null) clearTimeout(entry.timer);
    active.delete(token);
    syncDom();
  }

  function clearView(view) {
    if (!view) return;
    let changed = false;
    for (const [tok, entry] of active.entries()) {
      if (entry.view === view) {
        if (entry.timer != null) clearTimeout(entry.timer);
        active.delete(tok);
        changed = true;
      }
    }
    if (changed) syncDom();
  }

  function track(view, promise, opts = {}) {
    if (!promise || typeof promise.finally !== 'function') return promise;
    const tok = begin({ view, ...opts });
    return promise.finally(() => end(tok));
  }

  return { begin, end, track, clearView, syncDom, activeCount: () => active.size };
})();
if (typeof window !== 'undefined') {
  window.RoofTopUiLoading = RoofTopUiLoading;
  window.RoofTopViewAbort = { begin: beginViewAbort, abort: abortViewSlot, abortView: abortViewRequests };
}

async function request(url, options, timeoutMs = 0) {
  const extSignal = options?.signal || null;
  const needCtrl = Boolean(timeoutMs || extSignal);
  const controller = needCtrl && typeof AbortController === 'function' ? new AbortController() : null;
  let onExtAbort = null;
  if (controller && extSignal) {
    if (extSignal.aborted) {
      controller.abort();
    } else {
      onExtAbort = () => controller.abort();
      extSignal.addEventListener('abort', onExtAbort, { once: true });
    }
  }
  const timer = controller && timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const fetchOpts = controller ? { ...(options || {}), signal: controller.signal } : options;
    const response = await fetch(url, fetchOpts);
    let payload;
    try { payload = await response.json(); }
    catch (_) { throw new Error(response.status === 404 ? '当前后台不支持此接口，请重启项目服务' : `后台返回了无法读取的结果（HTTP ${response.status}），请检查服务状态`); }
    if (!response.ok) { const error = new Error(payload.error || `HTTP ${response.status}`); error.payload = payload; throw error; }
    return payload;
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (extSignal && onExtAbort) extSignal.removeEventListener('abort', onExtAbort);
  }
}

function normalizeChartPayload(payload, requestedPeriod) {
  if (Array.isArray(payload.periods) && Array.isArray(payload.series)) return payload;
  // Compatibility with a Python process started before chart API v2.
  if (Array.isArray(payload.prices)) {
    const series = payload.prices.map((point, index, rows) => {
      const closes = rows.slice(Math.max(0, index - 4), index + 1).map(row => Number(row.close));
      return {...point, time:point.trade_date, amount:point.amount ?? null,
        ma5:closes.length === 5 ? closes.reduce((sum, value) => sum + value, 0) / 5 : null};
    });
    return {...payload, quote:payload.quote || null, periods:[{key:'1d', label:'日K（旧后台）'}],
      period:'1d', period_label:'日K', chart_type:'candlestick', series,
      supports_ma5:true, legacy_backend:true, requested_period:requestedPeriod};
  }
  throw new Error('图表接口响应不完整：缺少 periods/series，请重启本地后台');
}

function normalizeDashboard(payload) {
  const portfolio = payload.portfolio || {};
  return {...payload, meta:payload.meta || {}, markets:Array.isArray(payload.markets) ? payload.markets : [],
    bond_yields:Array.isArray(payload.bond_yields)?payload.bond_yields:[],
    analysis_assets:Array.isArray(payload.analysis_assets)?payload.analysis_assets:[],
    evidence:Array.isArray(payload.evidence) ? payload.evidence : [],
    risk_policies:Array.isArray(payload.risk_policies) ? payload.risk_policies : [],
    strategy_lab:{...(payload.strategy_lab||{}),
      strategies:Array.isArray(payload.strategy_lab?.strategies) ? payload.strategy_lab.strategies : [],
      factors:Array.isArray(payload.strategy_lab?.factors) ? payload.strategy_lab.factors : [],
      backtests:Array.isArray(payload.strategy_lab?.backtests) ? payload.strategy_lab.backtests : []},
    intelligence_sources:Array.isArray(payload.intelligence_sources) ? payload.intelligence_sources : [],
    source_health:Array.isArray(payload.source_health) ? payload.source_health : [],
    portfolio:{...portfolio, positions:Array.isArray(portfolio.positions) ? portfolio.positions : [],
      market_value:Number.isFinite(portfolio.market_value)?portfolio.market_value:null,
      unrealized_pnl:Number.isFinite(portfolio.unrealized_pnl)?portfolio.unrealized_pnl:null}};
}

function showToast(message) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.add('show');
  window.setTimeout(() => toast.classList.remove('show'), 2600);
}
if (typeof window !== 'undefined') window.showToast = showToast;

const GLOBAL_MARKET_GROUPS = [
  ['A股', [['000001.SH', '上证指数'], ['399001.SZ', '深证成指'], ['399006.SZ', '创业板指'], ['000688.SH', '科创50'], ['BJSE.899050', '北证50']]],
  ['港股', [['HKI.HSI', '恒生指数'], ['HKI.HSTECH', '恒生科技']]],
  ['美股', [['USI.DJI', '道琼斯'], ['USI.GSPC', '标普500'], ['USI.IXIC', '纳斯达克']]],
  ['数字资产', [['CRYPTO.BTCUSD', '比特币 BTC'], ['CRYPTO.ETHUSD', '以太坊 ETH']]],
];
const MARKET_SOURCE_NAMES = {
  emquant: '东财量化', sina_overview: '新浪', tencent: '腾讯', eastmoney: '东方财富',
  yahoo_chart: 'Yahoo', sina_us: '新浪', sina_hk: '新浪', chinabond: '中债', treasury: '美国财政部', pool_coinbase: 'Coinbase',
};

function collectSelectableQuoteAssets() {
  const globalList = GLOBAL_MARKET_GROUPS.flatMap(([grp, members]) =>
    members.map(([s, n]) => ({ symbol: s, name: n, group: grp, category: 'global' }))
  );
  const posRaw = [
    ...(state.dashboard?.portfolio?.positions || []),
    ...(typeof window !== 'undefined' ? (window.OverviewStrategies?.getWatchedHoldingsSnapshot?.()?.positions || []) : []),
  ];
  const posSeen = new Set();
  const holdingList = [];
  for (const p of posRaw) {
    if (!p?.symbol || posSeen.has(p.symbol)) continue;
    posSeen.add(p.symbol);
    holdingList.push({ symbol: p.symbol, name: p.name || p.symbol, group: '当前持仓', category: 'holding' });
  }
  const poolSeen = new Set([...globalList.map(x => x.symbol), ...holdingList.map(x => x.symbol)]);
  const poolList = [];
  for (const a of (state.dashboard?.analysis_assets || [])) {
    if (!a?.symbol || poolSeen.has(a.symbol)) continue;
    poolSeen.add(a.symbol);
    const kindLabel = a.asset_type === 'ETF' ? 'ETF基金' : a.asset_type === 'INDEX' ? '指数' : a.market === 'US' ? '美股' : a.market === 'HK' ? '港股' : 'A股/研究池';
    poolList.push({ symbol: a.symbol, name: a.name || a.symbol, group: kindLabel, category: 'pool' });
  }
  return { globalList, holdingList, poolList, all: [...globalList, ...holdingList, ...poolList] };
}

function resolveMarketQuoteSymbolInput(rawInput) {
  const q = String(rawInput || '').trim();
  if (!q) return '';
  const up = q.toUpperCase();
  const aliases = {
    HSI: 'HKI.HSI', '恒生': 'HKI.HSI', '恒指': 'HKI.HSI', '恒生指数': 'HKI.HSI',
    HSTECH: 'HKI.HSTECH', '恒生科技': 'HKI.HSTECH', '恒科': 'HKI.HSTECH',
    IXIC: 'USI.IXIC', '纳指': 'USI.IXIC', '纳斯达克': 'USI.IXIC',
    DJI: 'USI.DJI', '道指': 'USI.DJI', '道琼斯': 'USI.DJI',
    GSPC: 'USI.GSPC', SPX: 'USI.GSPC', '标普': 'USI.GSPC', '标普500': 'USI.GSPC',
    BTC: 'CRYPTO.BTCUSD', BTCUSD: 'CRYPTO.BTCUSD', '比特币': 'CRYPTO.BTCUSD',
    ETH: 'CRYPTO.ETHUSD', ETHUSD: 'CRYPTO.ETHUSD', '以太坊': 'CRYPTO.ETHUSD',
  };
  if (aliases[up]) return aliases[up];
  if (aliases[q]) return aliases[q];
  const { all } = collectSelectableQuoteAssets();
  const exact = all.find(item => item.symbol.toUpperCase() === up || item.name === q);
  if (exact) return exact.symbol;
  const partial = all.find(item => item.symbol.toUpperCase().includes(up) || item.name.toUpperCase().includes(up));
  if (partial) return partial.symbol;
  if (/^[A-Z0-9.^_-]{1,32}$/.test(up)) return up;
  return '';
}

function findMarketGroupInfo(symbol) {
  for (const [groupName, members] of GLOBAL_MARKET_GROUPS) {
    const found = members.find(([s]) => s === symbol);
    if (found) return { groupName, symbol: found[0], name: found[1] };
  }
  const { all } = collectSelectableQuoteAssets();
  const matched = all.find(item => item.symbol === symbol);
  if (matched) return { groupName: matched.group || '研究池标的', symbol: matched.symbol, name: matched.name };
  const up = String(symbol || '').toUpperCase();
  if (up.startsWith('HKI.') || up.startsWith('HK.')) return { groupName: '港股行情', symbol, name: symbol };
  if (up.startsWith('USI.') || up.startsWith('US.')) return { groupName: '美股行情', symbol, name: symbol };
  if (up.startsWith('CRYPTO.')) return { groupName: '数字资产', symbol, name: symbol };
  return { groupName: '标的行情', symbol, name: symbol };
}

function formatMarketStamp(item) {
  const source = MARKET_SOURCE_NAMES[item?.source] || item?.source || '';
  const time = item?.trade_date ? String(item.trade_date).slice(5, 19).replace('T', ' ') : '待更新';
  return `${source}${source ? ' · ' : ''}${item?.frequency === 'daily' ? '日终 · ' : ''}${time}`;
}

/* ===================== Dedicated Live Market Quote K-Line Page (#marketquoteView) ===================== */
const marketQuoteState = {
  symbol: '000001.SH',
  period: '1d',
  chart: null,
  chartState: { period: '1d', chartWindow: null },
  reqSeq: 0,
  lastWidth: 0,
  baseDocTitle: typeof document !== 'undefined' ? (document.title || 'RoofTop Lab') : 'RoofTop Lab',
};

function setDocTitle(zhTitle) {
  if (typeof document === 'undefined') return;
  const raw = String(zhTitle || marketQuoteState.baseDocTitle || 'RoofTop Lab');
  document._i18nTitleZh = raw;
  const next = window.RoofTopI18n?.isEn?.() && typeof window.RoofTopI18n.translateText === 'function'
    ? window.RoofTopI18n.translateText(raw)
    : raw;
  document._i18nTitleOut = next;
  if (document.title !== next) document.title = next;
}

function formatQuotePrice(symbol, priceVal, assetObj = null) {
  if (!Number.isFinite(Number(priceVal))) return '—';
  const v = Number(priceVal);
  const digits = v >= 1000 ? 2 : 3;
  if (symbol.startsWith('CRYPTO.') || assetObj?.currency === 'USD') return `US$ ${money(v, digits)}`;
  if (assetObj?.currency === 'HKD' && assetObj?.asset_type !== 'INDEX') return `HK$ ${money(v, digits)}`;
  if (assetObj?.asset_type === 'INDEX' || symbol.startsWith('USI.') || symbol.startsWith('HKI.') || symbol.startsWith('BJSE.') || symbol.endsWith('.SH') || symbol.endsWith('.SZ')) {
    return `${money(v, 2)} 点`;
  }
  return `¥ ${money(v, digits)}`;
}

function marketQuoteChartContext(rootEl = null) {
  const root = rootEl || $('#marketquoteView');
  if (!root) return null;
  return {
    root,
    prefix: 'mq_',
    state: marketQuoteState.chartState,
    query: sel => {
      if (sel === '#chart') return root.querySelector('#mq_chart');
      if (sel.startsWith('#')) return root.querySelector(sel) || root.querySelector('#mq_' + sel.slice(1));
      return root.querySelector(sel);
    },
  };
}

function refreshMarketQuoteLiveHeader(marketsList) {
  const root = $('#marketquoteView');
  if (!root || !root.classList.contains('active')) return;
  const sym = marketQuoteState.symbol;
  const item = (marketsList || state.dashboard?.markets || []).find(m => m.symbol === sym);
  if (!item) return;
  const pxEl = root.querySelector('#mqLivePrice');
  const chgEl = root.querySelector('#mqLiveChange');
  const prevEl = root.querySelector('#mqPrevClose');
  const sessEl = root.querySelector('#mqSessionStatus');
  const srcEl = root.querySelector('#mqSourceStamp');
  if (pxEl && Number.isFinite(item.price)) pxEl.textContent = formatQuotePrice(sym, item.price, marketQuoteState.chart?.asset);
  if (chgEl && Number.isFinite(item.change_pct)) {
    chgEl.textContent = `${pct(item.change_pct)}${item.change_basis === '24h' ? ' · 24h' : ''}`;
    chgEl.style.color = chartTrendColor(item.change_pct);
  }
  if (prevEl && Number.isFinite(item.previous_close)) prevEl.textContent = formatQuotePrice(sym, item.previous_close, marketQuoteState.chart?.asset);
  if (sessEl) sessEl.textContent = item.session?.label || '实时同步';
  if (srcEl) srcEl.textContent = formatMarketStamp(item);
}

async function openMarketQuoteDetailPage(context = {}) {
  const root = $('#marketquoteView');
  if (!root) return;
  const sym = context.asset || marketQuoteState.symbol || '000001.SH';
  const period = context.period || (sym === marketQuoteState.symbol ? marketQuoteState.period : '1d') || '1d';
  const symbolChanged = sym !== marketQuoteState.symbol;
  marketQuoteState.symbol = sym;
  marketQuoteState.period = period;
  if (symbolChanged) {
    marketQuoteState.chart = null;
    marketQuoteState.chartState.chartWindow = null;
  }

  const info = findMarketGroupInfo(sym);
  const liveItem = (state.dashboard?.markets || []).find(m => m.symbol === sym) || {};
  const displayName = liveItem.name || info.name || sym;
  if (typeof document !== 'undefined') {
    setDocTitle(`${displayName} (${sym}) K线 | ${marketQuoteState.baseDocTitle}`);
  }

  const switcherHtml = GLOBAL_MARKET_GROUPS.flatMap(([grp, members]) =>
    members.map(([s, n]) => `<a class="mq-switch-pill" href="./?view=marketquote&asset=${encodeURIComponent(s)}&period=${encodeURIComponent(period)}" ${s === sym ? 'aria-current="page"' : ''}><span>${safe(grp)}</span><strong>${safe(n)}</strong></a>`)
  ).join('');

  const { globalList, holdingList, poolList, all } = collectSelectableQuoteAssets();
  const hasCurrentInAll = all.some(x => x.symbol === sym);
  const renderOpt = item => `<option value="${safe(item.symbol)}" ${item.symbol === sym ? 'selected' : ''}>${safe(item.name)} (${safe(item.symbol)})</option>`;
  const selectGroupsHtml = [
    !hasCurrentInAll ? `<optgroup label="当前查看标的"><option value="${safe(sym)}" selected>${safe(displayName)} (${safe(sym)})</option></optgroup>` : '',
    globalList.length ? `<optgroup label="全球核心指数与数字资产">${globalList.map(renderOpt).join('')}</optgroup>` : '',
    holdingList.length ? `<optgroup label="当前持仓标的">${holdingList.map(renderOpt).join('')}</optgroup>` : '',
    poolList.length ? `<optgroup label="研究池与自选标的（股票 / ETF / 指数）">${poolList.map(renderOpt).join('')}</optgroup>` : '',
  ].filter(Boolean).join('');
  const datalistHtml = all.map(item => `<option value="${safe(item.symbol)}">${safe(item.name)} · ${safe(item.group)}</option>`).join('');

  root.innerHTML = `<section class="panel market-quote-page">
    <header class="mq-topbar">
      <div class="mq-topbar-left">
        <button type="button" id="mqBackBtn" class="secondary-button mq-back-btn" aria-label="返回市场与持仓总览">← 返回总览</button>
        <div class="mq-title-block">
          <span class="mq-market-badge" id="mqMarketBadge">${safe(info.groupName)}</span>
          <h2 id="mqDisplayTitle">${safe(displayName)}</h2>
          <span class="mq-symbol-code">${safe(sym)}</span>
          <span class="mq-coverage-badge" id="mqCoverageBadge">正在同步多时间尺度数据…</span>
        </div>
      </div>
      <div class="mq-topbar-actions">
        <label class="mq-asset-picker-wrap">
          <span>其他标的</span>
          <select id="mqAssetSelect" aria-label="选择其他标的查看近3年多粒度K线">${selectGroupsHtml}</select>
        </label>
        <form id="mqJumpForm" class="mq-jump-form">
          <input id="mqSymbolInput" list="mqSymbolDatalist" placeholder="输入代码或名称（如 HKI.HSI / 600519）" aria-label="输入代码或名称切换K线标的">
          <datalist id="mqSymbolDatalist">${datalistHtml}</datalist>
          <button type="submit" class="secondary-button">切换</button>
        </form>
        <button type="button" id="mqRefreshBtn" class="secondary-button">↻ 刷新 K 线</button>
      </div>
    </header>
    <nav class="mq-switcher" aria-label="全球实时行情快速切换">${switcherHtml}</nav>
    <section class="mq-kpi-strip" aria-label="实时报价概览">
      <div class="mq-kpi-item">
        <span>最新报价</span>
        <strong id="mqLivePrice">${Number.isFinite(liveItem.price) ? safe(formatQuotePrice(sym, liveItem.price)) : '加载中…'}</strong>
      </div>
      <div class="mq-kpi-item">
        <span>涨跌幅${liveItem.change_basis === '24h' ? '（24h）' : ''}</span>
        <strong id="mqLiveChange" style="color:${Number.isFinite(liveItem.change_pct) ? chartTrendColor(liveItem.change_pct) : 'var(--text)'}">${Number.isFinite(liveItem.change_pct) ? safe(pct(liveItem.change_pct)) : '—'}</strong>
      </div>
      <div class="mq-kpi-item">
        <span>前收 / 参考价</span>
        <strong id="mqPrevClose">${Number.isFinite(liveItem.previous_close) ? safe(formatQuotePrice(sym, liveItem.previous_close)) : '—'}</strong>
      </div>
      <div class="mq-kpi-item">
        <span>交易状态与来源</span>
        <strong id="mqSessionStatus" style="font-size:14.5px">${safe(liveItem.session?.label || '实时同步')}</strong>
        <small id="mqSourceStamp" style="color:var(--muted);font-size:11.5px">${safe(formatMarketStamp(liveItem))}</small>
      </div>
    </section>
    <section class="mq-chart-card">
      <div class="chart-toolbar">
        <div id="mqPeriodSelector" class="period-selector" role="group" aria-label="K线周期"></div>
      </div>
      <div id="mq_chart" class="chart" role="img" aria-label="${safe(displayName)} 多周期 K 线图">
        <div class="empty-state">正在加载 ${safe(displayName)}（${safe(sym)}）K 线数据…</div>
      </div>
      <p class="chart-help">滚轮缩放 · 拖拽平移 · 移动指针查看对应时刻筹码分布</p>
    </section>
  </section>`;

  const backBtn = root.querySelector('#mqBackBtn');
  if (backBtn) {
    backBtn.onclick = () => {
      if (typeof document !== 'undefined') setDocTitle(marketQuoteState.baseDocTitle);
      if (typeof history !== 'undefined' && history.state?.drillFrom === 'overview') {
        history.back();
      } else if (typeof window !== 'undefined') {
        window.navigateWorkspace?.('overview');
      }
    };
    backBtn.focus?.({ preventScroll: true });
  }
  const assetSel = root.querySelector('#mqAssetSelect');
  if (assetSel) {
    assetSel.onchange = () => {
      const nextSym = assetSel.value;
      if (nextSym && nextSym !== marketQuoteState.symbol) {
        window.navigateWorkspace?.('marketquote', { asset: nextSym, period: marketQuoteState.period }, { pushHistory: false });
      }
    };
  }
  const jumpForm = root.querySelector('#mqJumpForm');
  const jumpInput = root.querySelector('#mqSymbolInput');
  if (jumpForm && jumpInput) {
    jumpForm.onsubmit = event => {
      event.preventDefault();
      const targetSym = resolveMarketQuoteSymbolInput(jumpInput.value);
      if (!targetSym) {
        showToast('请输入有效的标的代码或名称');
        return;
      }
      jumpInput.value = '';
      window.navigateWorkspace?.('marketquote', { asset: targetSym, period: marketQuoteState.period }, { pushHistory: false });
    };
  }
  const refBtn = root.querySelector('#mqRefreshBtn');
  if (refBtn) refBtn.onclick = () => void loadMarketQuoteChart(sym, marketQuoteState.period, true);

  const chartHost = root.querySelector('#mq_chart');
  if (chartHost && typeof ResizeObserver !== 'undefined') {
    if (marketQuoteState._ro) {
      try { marketQuoteState._ro.disconnect(); } catch (_) {}
    }
    marketQuoteState.lastWidth = Math.round(chartHost.clientWidth || 0);
    marketQuoteState._ro = new ResizeObserver(() => {
      const w = Math.round(chartHost.clientWidth || 0);
      if (w > 0 && Math.abs(w - marketQuoteState.lastWidth) >= 2 && marketQuoteState.chart) {
        marketQuoteState.lastWidth = w;
        const ctx = marketQuoteChartContext(root);
        if (ctx) renderChart(marketQuoteState.chart, ctx);
      }
    });
    marketQuoteState._ro.observe(chartHost);
  }

  await loadMarketQuoteChart(sym, period, false);
}

async function loadMarketQuoteChart(sym, period, resetWindow = false) {
  const root = $('#marketquoteView');
  if (!root) return;
  const reqId = ++marketQuoteState.reqSeq;
  marketQuoteState.period = period;
  if (resetWindow) marketQuoteState.chartState.chartWindow = null;
  const chartHost = root.querySelector('#mq_chart');
  if (chartHost && !marketQuoteState.chart) {
    chartHost.innerHTML = `<div class="empty-state">正在获取 ${safe(sym)}（${safe(period)}）K 线…</div>`;
  }
  const ctrl = beginViewAbort('marketQuote');
  const isEn = Boolean(window.RoofTopI18n?.isEn?.());
  const loadToken = RoofTopUiLoading.begin({
    view: 'marketquote',
    key: `mq:${sym}:${period}`,
    label: isEn ? 'Loading complete K-line history…' : '正在加载完整历史 K 线数据…',
    sublabel: `${sym} · ${period}`,
    maxMs: 26000,
  });
  try {
    const raw = await request(`/api/assets/${encodeURIComponent(sym)}/chart?period=${encodeURIComponent(period)}`, ctrl ? { signal: ctrl.signal } : undefined, 22000);
    if (reqId !== marketQuoteState.reqSeq || marketQuoteState.symbol !== sym) return;
    const payload = normalizeChartPayload(raw, period);
    const held = !state.portfolioSync?.dirty && (state.dashboard?.portfolio?.positions || []).find(p => p.symbol === sym);
    payload.lines = held?.has_reliable_price === true ? held.lines : null;
    marketQuoteState.chart = payload;
    marketQuoteState.chartState.period = period;

    if (payload.asset?.name) {
      const titleEl = root.querySelector('#mqDisplayTitle');
      if (titleEl && payload.asset.name !== sym) titleEl.textContent = payload.asset.name;
    }
    const covEl = root.querySelector('#mqCoverageBadge');
    if (covEl) {
      const ser = payload.series || [];
      if (ser.length) {
        const f0 = String(ser[0].time || '').replace('T', ' ').slice(0, 16);
        const f1 = String(ser[ser.length - 1].time || '').replace('T', ' ').slice(0, 16);
        covEl.textContent = `${payload.period_label || period} · ${f0} ~ ${f1}（共 ${ser.length} 根）`;
      } else {
        covEl.textContent = `${payload.period_label || period} · 暂无本地K线记录`;
      }
    }

    const pSel = root.querySelector('#mqPeriodSelector');
    if (pSel && Array.isArray(payload.periods)) {
      pSel.innerHTML = payload.periods.map(p => `<button type="button" class="period-button ${p.key === period ? 'active' : ''}" data-mq-period="${safe(p.key)}">${safe(p.label)}</button>`).join('');
      pSel.querySelectorAll('[data-mq-period]').forEach(btn => {
        btn.onclick = () => {
          const nextP = btn.dataset.mqPeriod;
          marketQuoteState.chartState.chartWindow = null;
          if (typeof history !== 'undefined' && typeof URL !== 'undefined' && typeof location !== 'undefined') {
            try {
              const u = new URL(location.href);
              u.searchParams.set('period', nextP);
              history.replaceState(history.state, '', u);
            } catch (_) {}
          }
          void loadMarketQuoteChart(sym, nextP, true);
        };
      });
    }

    const livePx = payload.quote?.price ?? payload.series?.at(-1)?.close;
    const liveChg = payload.quote?.change_pct ?? payload.series?.at(-1)?.change_pct;
    const prevPx = payload.quote?.previous_close ?? (payload.series?.length > 1 ? payload.series.at(-2)?.close : null);
    const pxEl = root.querySelector('#mqLivePrice');
    const chgEl = root.querySelector('#mqLiveChange');
    const prevEl = root.querySelector('#mqPrevClose');
    const srcEl = root.querySelector('#mqSourceStamp');
    if (pxEl && Number.isFinite(livePx)) pxEl.textContent = formatQuotePrice(sym, livePx, payload.asset);
    if (chgEl && Number.isFinite(liveChg)) {
      chgEl.textContent = pct(liveChg);
      chgEl.style.color = chartTrendColor(liveChg);
    }
    if (prevEl && Number.isFinite(prevPx)) prevEl.textContent = formatQuotePrice(sym, prevPx, payload.asset);
    if (srcEl && payload.coverage?.sources?.length && (!srcEl.textContent || srcEl.textContent.includes('待更新'))) {
      const srcLabel = MARKET_SOURCE_NAMES[payload.coverage.sources[0]] || payload.coverage.sources[0];
      srcEl.textContent = `${srcLabel} · ${String(payload.coverage.view_last_bar || '').replace('T', ' ').slice(5, 19)}`;
    }

    const ctx = marketQuoteChartContext(root);
    if (ctx) renderChart(payload, ctx);
  } catch (err) {
    if (err?.name === 'AbortError' || reqId !== marketQuoteState.reqSeq) return;
    if (chartHost) {
      chartHost.innerHTML = `<div class="empty-state">无法加载 ${safe(sym)} K 线：${safe(err.message)}<div style="margin-top:10px"><button type="button" class="secondary-button" id="mqRetryBtn">重试加载</button></div></div>`;
      chartHost.querySelector('#mqRetryBtn')?.addEventListener('click', () => void loadMarketQuoteChart(sym, period, true));
    }
  } finally {
    RoofTopUiLoading.end(loadToken);
  }
}
if (typeof window !== 'undefined') window.openMarketQuoteDetailPage = openMarketQuoteDetailPage;

function renderMarkets(items) {
  const groups = typeof GLOBAL_MARKET_GROUPS !== 'undefined' ? GLOBAL_MARKET_GROUPS : [
    ['A股', [['000001.SH', '上证指数'], ['399001.SZ', '深证成指'], ['399006.SZ', '创业板指'], ['000688.SH', '科创50'], ['BJSE.899050', '北证50']]],
    ['港股', [['HKI.HSI', '恒生指数'], ['HKI.HSTECH', '恒生科技']]],
    ['美股', [['USI.DJI', '道琼斯'], ['USI.GSPC', '标普500'], ['USI.IXIC', '纳斯达克']]],
    ['数字资产', [['CRYPTO.BTCUSD', '比特币 BTC'], ['CRYPTO.ETHUSD', '以太坊 ETH']]],
  ];
  const srcNames = typeof MARKET_SOURCE_NAMES !== 'undefined' ? MARKET_SOURCE_NAMES : {
    emquant: '东财量化', sina_overview: '新浪', tencent: '腾讯', eastmoney: '东方财富',
    yahoo_chart: 'Yahoo', sina_us: '新浪', sina_hk: '新浪', chinabond: '中债', treasury: '美国财政部', pool_coinbase: 'Coinbase',
  };
  const fmtStamp = item => {
    const source = srcNames[item?.source] || item?.source || '';
    const time = item?.trade_date ? String(item.trade_date).slice(5, 19).replace('T', ' ') : '待更新';
    return `${source}${source ? ' · ' : ''}${item?.frequency === 'daily' ? '日终 · ' : ''}${time}`;
  };
  const tile = (symbol, name, list, yieldQuote = false) => {
    const item = list.find(r => r.symbol === symbol) || {}, available = Number.isFinite(item.price), change = Number.isFinite(item.change_pct);
    const body = `<span class="market-name">${safe(name)}${symbol.startsWith('CRYPTO.') ? ' · USD' : ''}</span><div class="market-values"><strong>${available ? money(item.price, yieldQuote ? 3 : 2) + (yieldQuote ? '%' : '') : '—'}</strong>
      ${yieldQuote ? '' : `<em style="color:${change ? chartTrendColor(item.change_pct) : 'var(--text)'}">${change ? pct(item.change_pct) : '—'}${item.change_basis === '24h' ? ' · 24h' : ''}</em>`}</div>
      <small>${safe(item.session?.label || '')} · ${safe(fmtStamp(item))}</small>`;
    if (yieldQuote) {
      return `<div class="market-tile yield-tile" data-symbol="${safe(symbol)}" title="国债收益率 · ${safe(name)} (${safe(symbol)})">${body}</div>`;
    }
    return `<a class="market-tile is-clickable" href="./?view=marketquote&asset=${encodeURIComponent(symbol)}&period=1d" data-symbol="${safe(symbol)}" title="点击进入 ${safe(name)} (${safe(symbol)}) 独立 K 线详情页">${body}</a>`;
  };
  const tapeHtml = `<div class="index-board">${groups.map(([name, members]) => `<section class="index-row" aria-label="${name}行情" style="--market-columns:${members.length}"><h2>${name}</h2>${members.map(([s, n]) => tile(s, n, items)).join('')}</section>`).join('')}</div>
    <aside class="yield-board" aria-label="国债收益率"><h2>国债收益率 <small>年化 · %</small></h2>${[['CNGB.1Y', '中国 · 1年'], ['CNGB.2Y', '中国 · 2年'], ['CNGB.10Y', '中国 · 10年'], ['USGB.2Y', '美国 · 2年'], ['USGB.10Y', '美国 · 10年']].map(([s, n]) => tile(s, n, state.dashboard?.bond_yields || [], true)).join('')}</aside>`;
  const tapeEl = $('#marketTape');
  if (tapeEl && tapeEl._lastHtml !== tapeHtml) { tapeEl._lastHtml = tapeHtml; tapeEl.innerHTML = tapeHtml; }
}

function renderSummary(portfolio) {
  const empty=portfolio.valuation_status==='EMPTY',complete=portfolio.valuation_status==='COMPLETE';
  const watchSnap=empty?window.OverviewStrategies?.getWatchedHoldingsSnapshot?.():null;
  if(empty&&watchSnap?.hasHoldings){
    $('#portfolioValue').textContent=`¥ ${money(watchSnap.totalMarketValue)}`;
    const pnl=$('#portfolioPnl');
    pnl.textContent=`${watchSnap.totalProfit>=0?'+':''}¥ ${money(watchSnap.totalProfit)}`;
    pnl.className=watchSnap.totalProfit>=0?'positive':'negative';
  }else{
    $('#portfolioValue').textContent = empty?'无持仓':complete?`¥ ${money(portfolio.market_value)}`:'待行情';
    const pnl = $('#portfolioPnl');
    pnl.textContent = complete?`${portfolio.unrealized_pnl >= 0 ? '+' : ''}¥ ${money(portfolio.unrealized_pnl)}`:'—';
    pnl.className = complete?(portfolio.unrealized_pnl >= 0 ? 'positive' : 'negative'):'';
  }
  window.OverviewStrategies?.updatePortfolio(portfolio);
  const nowTs=Date.now();
  if(!state._lastOverviewStratPoll||nowTs-state._lastOverviewStratPoll>=8000){
    state._lastOverviewStratPoll=nowTs;
    window.OverviewStrategies?.refresh();
  }
}

function valuationLabel(position){
  return ({PRICE_UNAVAILABLE:'待行情',INVALID_VALUATION_INPUT:'数量、成本或价格无效',
    PRICE_EVIDENCE_UNAVAILABLE:'缺少对应行情记录'})[position?.valuation_reason]||'待行情';
}

function renderPositions(positions) {
  const watchSnap=!positions.length?window.OverviewStrategies?.getWatchedHoldingsSnapshot?.():null;
  if(!positions.length&&watchSnap?.hasHoldings){
    window.OverviewStrategies?.updatePortfolio(state.dashboard?.portfolio||{positions:[]});
    return;
  }
  $('#positionCount').textContent = `${positions.length} 项`;
  const rowsHtml = positions.map(position => `
    <tr>
      <td><a class="pos-kline-link" href="./?view=marketquote&asset=${encodeURIComponent(position.symbol)}&period=1d" title="点击查看 ${safe(position.name)} (${safe(position.symbol)}) 近3年多周期 K 线"><strong>${safe(position.name)}</strong></a><small>${safe(position.symbol)} · 成本 ${Number.isFinite(position.cost_price)?money(position.cost_price,3):'—'} · 现价 ${Number.isFinite(position.current_price)?money(position.current_price,3):'—'}</small><small>${safe(position.session?.label||'')} · ${safe(position.price_source||'暂无行情来源')} · ${safe(position.price_observed_at||'暂无行情时间')}</small></td>
      <td>${money(position.quantity, 0)}</td>
      <td>${position.has_reliable_price===true?`¥ ${money(position.market_value)}`:'—'}</td>
      <td class="${position.has_reliable_price===true?(position.pnl_pct >= 0 ? 'positive' : 'negative'):''}">${position.has_reliable_price===true?pct(position.pnl_pct):'—'}</td>
      <td><span class="status-tag">${safe(position.has_reliable_price===true?actionLabel(position.discipline.action):valuationLabel(position))}</span></td>
    </tr>`).join('');
  const bodyEl = $('#positionsBody');
  if(bodyEl&&bodyEl._lastHtml!==rowsHtml){bodyEl._lastHtml=rowsHtml;bodyEl.innerHTML=rowsHtml;}
}


function actionLabel(action) {
  return ({SELL_REVIEW:'卖出红线复核',TAKE_PROFIT_REVIEW:'止盈复核',BUY_RESEARCH:'绿线研究区',HOLD_DISCIPLINE:'纪律区间内'})[action] || action;
}

async function selectAsset(symbol, opts = {}) {
  const selection = state.chartSelection = (state.chartSelection || 0) + 1, requestedPeriod = state.period;
  const portfolioRevision = state.portfolioSync?.revision || 0;
  const portfolioWasPending = Boolean(state.portfolioSync?.dirty);
  let position = !state.portfolioSync?.dirty && state.dashboard.portfolio.positions.find(p => p.symbol === symbol);
  const market = state.dashboard.markets.find(p => p.symbol === symbol) || state.dashboard.analysis_assets.find(p => p.symbol === symbol);
  state.selected = position || {symbol, name: market?.name || symbol, current_price: market?.price,
    pnl_pct: market?.change_pct || 0, discipline: {action:'HOLD_DISCIPLINE',severity:'normal',reason:'非持仓标的，仅展示行情'}};
  const ctrl = beginViewAbort('overviewChart');
  const isEn = Boolean(window.RoofTopI18n?.isEn?.());
  const displayName = state.selected.name && state.selected.name !== symbol ? `${state.selected.name} (${symbol})` : symbol;
  state._chartLoading = true;
  const loadToken = opts.silent ? 0 : RoofTopUiLoading.begin({
    view: 'overview',
    key: `chart:${symbol}:${requestedPeriod}`,
    label: isEn ? 'Loading complete K-line history…' : '正在加载完整历史 K 线数据…',
    sublabel: `${displayName} · ${requestedPeriod}`,
    maxMs: 26000,
  });
  try {
    const chartResponse = await request(
      `/api/assets/${encodeURIComponent(symbol)}/chart?period=${encodeURIComponent(requestedPeriod)}`,
      ctrl ? { signal: ctrl.signal } : undefined,
      24000,
    );
    if (selection !== state.chartSelection || state.period !== requestedPeriod || state.selected?.symbol !== symbol) return;
    state.chart = normalizeChartPayload(chartResponse, requestedPeriod);
    // A portfolio commit may finish while the old chart request is in flight.
    if (portfolioWasPending || portfolioRevision !== (state.portfolioSync?.revision || 0) || state.portfolioSync?.dirty) {
      position = !state.portfolioSync?.dirty && state.dashboard.portfolio.positions.find(p => p.symbol === symbol);
      state.selected = position || {symbol, name:market?.name || symbol,
        discipline:{action:'HOLD_DISCIPLINE',severity:'normal',reason:'非持仓标的，仅展示行情'}};
      state.chart.lines = position?.lines || null;
    }
    if (state.chart.legacy_backend) {
      state.period = '1d';
      $('#warning').textContent = '检测到仍在运行的旧版后台：当前已安全降级为日K。请重启后台服务以启用全部周期、搜索、事件预测和财经资料库。';
      $('#warning').classList.add('negative');
      $('#warning').hidden = false;
    }
    position = !state.portfolioSync?.dirty && state.dashboard.portfolio.positions.find(p => p.symbol === symbol);
    state.chart.lines = position?.has_reliable_price === true ? position.lines : null;
    $('#assetName').textContent = state.selected.name;
    const livePrice = state.chart.quote ? state.chart.quote.price : (state.chart.series.at(-1)?.close ?? state.selected.current_price);
    $('#assetPrice').textContent = Number.isFinite(livePrice) ? `${state.chart.asset?.asset_type === 'INDEX' ? '点位' : state.chart.asset?.currency === 'USD' ? 'US$' : '¥'} ${money(livePrice, 3)}` : '—';
    const displayChange = state.chart.quote ? state.chart.quote.change_pct : (state.chart.series.at(-1)?.change_pct ?? state.selected.pnl_pct);
    $('#assetPnl').textContent = Number.isFinite(displayChange) ? pct(displayChange) : '—';
    $('#assetPnl').className = 'change-pill';
    $('#assetPnl').style.color = chartTrendColor(displayChange || 0);
    renderPeriods(state.chart.periods);
    renderChart(state.chart);
    renderDiscipline(position || state.selected);
    $('#recheckButton').disabled = position?.has_reliable_price !== true || Boolean(state.portfolioSync?.dirty);
    state._lastRealtimeChartAt = Date.now();
  } catch (err) {
    if (err?.name === 'AbortError' || selection !== state.chartSelection) return;
    throw err;
  } finally {
    if (selection === state.chartSelection) state._chartLoading = false;
    RoofTopUiLoading.end(loadToken);
  }
}

async function refreshRealtimeOverview(){
  if(state.realtimeBusy)return;
  const isOverviewActive=Boolean(document.querySelector('#overviewView.active')),isMarketQuoteActive=Boolean(document.querySelector('#marketquoteView.active'));
  if(!isOverviewActive&&!isMarketQuoteActive)return;
  const portfolioRevision=state.portfolioSync?.revision||0;
  state.realtimeBusy=true;
  const boardRead=(!state.dashboard||state.dashboard.meta?.overview_version===1)?request('/api/market/overview',undefined,8000).then(board=>{
    if(!Array.isArray(board.markets)||!Array.isArray(board.bond_yields))throw Error('行情响应不完整');
    if(state.dashboard){state.dashboard.markets=board.markets;state.dashboard.bond_yields=board.bond_yields;}
    if(isOverviewActive&&$('#marketTape'))renderMarkets(board.markets);
    if(typeof refreshMarketQuoteLiveHeader==='function')refreshMarketQuoteLiveHeader(board.markets);
    if($('#warning')&&$('#warning').dataset.portfolioSync!=='1'&&!state.chart?.legacy_backend){
      if(state.dashboard?.meta){state.dashboard.meta.warning=typeof board.status_warning==='string'?board.status_warning:'';state.dashboard.meta.remote_offline=Boolean(board.remote_offline);}
      if($('#warning').textContent!=='')$('#warning').textContent='';
      $('#warning').classList.remove('negative');
      $('#warning').hidden=true;
    }
    if(!board.remote_offline){
      const errBanner=$('#workspaceLoadError');
      const needReinit=Boolean((errBanner&&errBanner.hidden===false)||!state.dashboard);
      if(errBanner&&errBanner.hidden===false&&state.dashboard)errBanner.hidden=true;
      const nowMs=Date.now();
      if(needReinit&&!state._reinitializing&&nowMs-(state._lastReinitAt||0)>6000){
        state._reinitializing=true;
        state._lastReinitAt=nowMs;
        Promise.resolve().then(()=>initialize()).finally(()=>{state._reinitializing=false;});
      }
    }
    const ts=board.read_at?String(board.read_at).slice(11,19):new Date().toLocaleTimeString('zh-CN',{hour12:false});
    if($('#asOf')){
      $('#asOf').textContent=ts;
      $('#asOf').title='页面从本地数据库实时同步的时间（每 2 秒自动刷新）；各标的来源时间见行情栏';
    }
  }).catch(error=>{console.warn('market board refresh failed',error);if($('#asOf'))$('#asOf').textContent=new Date().toLocaleTimeString('zh-CN',{hour12:false});}):Promise.resolve();
  try{
    if(!state.dashboard||!isOverviewActive)return;
    if(state.portfolioSync?.dirty){
      if(Date.now()>=(state.portfolioSync.retryAfter||0))await refreshPortfolioFromDashboard();
      return;
    }
    const symbols=state.dashboard.meta?.overview_version===1?[]:[...new Set([...state.dashboard.portfolio.positions.map(item=>item.symbol),...state.dashboard.markets.map(item=>item.symbol)])].filter(symbol=>/^(\d{6}|\d{6}\.(SH|SZ))$/.test(symbol));
    if(symbols.length){try{const live=await request(`/api/market/quotes?symbols=${encodeURIComponent(symbols.join(','))}`,undefined,10000);if(portfolioRevision!==(state.portfolioSync?.revision||0)||state.portfolioSync?.dirty)return;const bySymbol=new Map(live.quotes.map(item=>[item.asset_symbol,item]));state.dashboard.markets=state.dashboard.markets.map(item=>{const quote=bySymbol.get(item.symbol);return quote?{...item,price:quote.price,change_pct:quote.change_pct,trade_date:quote.observed_at,source:quote.source}:item;});renderMarkets(state.dashboard.markets);}catch(error){console.warn('legacy quotes refresh failed',error);}}
    {
      try{
        const portfolio=await request('/api/portfolio',undefined,10000);
        if(portfolioRevision!==(state.portfolioSync?.revision||0)||state.portfolioSync?.dirty)return;
        applyAuthoritativePortfolio(portfolio,{skipChartRender:Boolean(state.selected?.symbol)});
      }catch(error){
        if(state._unloading||error?.name==='AbortError')return;
        if(portfolioRevision!==(state.portfolioSync?.revision||0)||state.portfolioSync?.dirty)return;
        const sync=portfolioSyncState();sync.revision++;sync.dirty=true;sync.error=String(error.message||error);
        sync.retryAfter=Date.now()+(state.dashboard.meta?.poll_seconds||2)*1000;
        showPortfolioSyncPending(`持仓读取失败：${sync.error}。正在自动重试。`);return;
      }
      if(!state.selected?.symbol||state._chartLoading)return;
      if(Date.now()-(state._lastRealtimeChartAt||0)<6000)return;
      const symbol=state.selected.symbol,period=state.period,selection=state.chartSelection;
      const response=normalizeChartPayload(await request(`/api/assets/${encodeURIComponent(symbol)}/chart?period=${encodeURIComponent(period)}`,undefined,10000),period);
      if(state._chartLoading||portfolioRevision!==(state.portfolioSync?.revision||0)||state.portfolioSync?.dirty||state.selected?.symbol!==symbol||state.period!==period||state.chartSelection!==selection)return;
      state._lastRealtimeChartAt=Date.now();
      const wasAtEnd=!state.chartWindow||state.chartWindow.end>=(state.chart?.series?.length||0);
      const position=state.dashboard.portfolio.positions.find(p=>p.symbol===symbol);
      response.lines=position?.has_reliable_price===true?position.lines:null;
      state.chart=response;
      if(wasAtEnd&&state.chartWindow){const span=state.chartWindow.end-state.chartWindow.start;state.chartWindow.end=response.series.length;state.chartWindow.start=Math.max(0,response.series.length-span);}
      renderChart(response);renderDiscipline(position||state.selected);
      const livePrice=response.quote?.price??response.series.at(-1)?.close,change=response.quote?.change_pct??response.series.at(-1)?.change_pct;
      $('#assetPrice').textContent=Number.isFinite(livePrice)?`${response.asset?.asset_type==='INDEX'?'点位':response.asset?.currency==='USD'?'US$':'¥'} ${money(livePrice,3)}`:'—';
      $('#assetPnl').textContent=Number.isFinite(change)?pct(change):'—';$('#assetPnl').style.color=chartTrendColor(change||0);
    }
  }catch(error){console.warn('realtime overview refresh failed',error);}finally{await boardRead;state.realtimeBusy=false;}
}

function renderDiscipline(position) {
  const card = $('#disciplineCard'), lineEl = $('#lineList');
  const setHtml = (el, html) => { if (el && el._lastHtml !== html) { el._lastHtml = html; el.innerHTML = html; } };
  if(state.portfolioSync?.dirty){card._lastHtml=null;card.textContent='持仓快照待同步；暂不显示旧纪律线。';setHtml(lineEl,'');$('#recheckButton').disabled=true;return;}
  card.className='discipline-card';
  $('#recheckButton').disabled=position?.has_reliable_price!==true;
  if(position?.quantity!==undefined&&position.has_reliable_price!==true){
    card.className='discipline-card unavailable';
    setHtml(card,`<div class="status">${safe(valuationLabel(position))}</div><p>数量与成本照实保留；核验完成前不计算估值、盈亏或纪律线。${safe(position.price_source||'来源未知')} · ${safe(position.price_observed_at||'时点未知')}</p>`);
    setHtml(lineEl,'');if(state.chart)state.chart.lines=null;return;
  }
  const lines = state.chart?.lines;
  if (!lines||!position?.discipline) {
    setHtml(card,`<div class="status">行情观察</div><p>该标的不在当前持仓中，因此不生成成本、止盈或止损纪律线。</p>`);
    setHtml(lineEl,'');
    return;
  }
  card.className = `discipline-card ${position.discipline.severity}`;
  setHtml(card,`<div class="status">${safe(actionLabel(position.discipline.action))}</div><p>（模型输出）${safe(position.discipline.reason)}。行情 ${safe(position.price_source)} · ${safe(position.price_observed_at)}</p>`);
  const rows = [
    ['#ff5e6c','止损红线',lines.stop_loss], ['#68a9ff','持仓成本线',lines.cost],
    ['#31d6a0','绿线研究价',lines.buy_watch], ['#f5bc60','止盈目标线',lines.take_profit]
  ];
  setHtml(lineEl, rows.map(row => `<div class="line-row"><i style="background:${row[0]}"></i><span>${row[1]}</span><strong>¥ ${money(row[2], 3)}</strong></div>`).join(''));
}

function portfolioSyncState(){
  return state.portfolioSync ||= {revision:0,dirty:false,promise:null,error:null};
}

function showPortfolioSyncPending(message){
  const warning=$('#warning');warning.textContent=message;warning.dataset.portfolioSync='1';warning.classList.add('negative');warning.hidden=false;
  for(const id of ['#portfolioValue','#portfolioPnl'])$(id).textContent='待同步';
  $('#positionCount').textContent='待同步';
  $('#positionsBody').innerHTML=`<tr><td colspan="5">${safe(message)}</td></tr>`;
  $('#disciplineCard').textContent='持仓快照待同步；暂不显示旧纪律线。';
  $('#lineList').innerHTML='';$('#recheckButton').disabled=true;
  if(state.chart){state.chart.lines=null;renderChart(state.chart);}
  const status=$('#portfolioView .workbench-status');if(status)status.textContent=message;
}

function validatePortfolioPayload(payload){
  // A malformed response must not be normalized into an invented empty account.
  const portfolio=payload?.portfolio,positions=portfolio?.positions;
  if(!Array.isArray(positions)||
     positions.some(p=>!p||typeof p.symbol!=='string'||!Number.isFinite(p.quantity)||p.quantity<=0||
       !Number.isFinite(p.cost_price)||p.cost_price<=0||typeof p.has_reliable_price!=='boolean'||
       (p.has_reliable_price?(p.valuation_status!=='AVAILABLE'||!p.price_source||!p.price_observed_at||!Number.isFinite(p.current_price)||p.current_price<=0||!Number.isFinite(p.market_value)||!Number.isFinite(p.pnl_pct)||!p.lines||!p.discipline||
       ['cost','stop_loss','buy_watch','take_profit'].some(key=>!Number.isFinite(p.lines[key]))||
       typeof p.discipline.action!=='string'||typeof p.discipline.severity!=='string'):
       (typeof p.valuation_reason!=='string'||p.market_value!==null||p.pnl_pct!==null||p.lines!==null||p.discipline!==null)))||
     new Set(positions.map(p=>p.symbol)).size!==positions.length)throw new Error('持仓接口响应不完整，未替换为推测账户');
  const known=positions.filter(p=>p.has_reliable_price).length,expected=!positions.length?'EMPTY':known===positions.length?'COMPLETE':known?'PARTIAL':'UNAVAILABLE';
  if(portfolio.valuation_status!==expected||portfolio.priced_positions!==known||portfolio.total_positions!==positions.length||
    (expected==='COMPLETE'?(!Number.isFinite(portfolio.market_value)||!Number.isFinite(portfolio.unrealized_pnl)):
      (portfolio.market_value!==null||portfolio.unrealized_pnl!==null)))throw new Error('持仓汇总响应不完整，未知估值不能当作零');
  return portfolio;
}

function applyAuthoritativePortfolio(payload,opts=null){
  const portfolio=validatePortfolioPayload(payload),positions=portfolio.positions;
  const data=normalizeDashboard(payload),symbol=state.selected?.symbol;
  const markets=Array.isArray(payload.markets)?data.markets:state.dashboard.markets,
    analysis_assets=Array.isArray(payload.analysis_assets)?data.analysis_assets:state.dashboard.analysis_assets;
  state.dashboard={...state.dashboard,portfolio:data.portfolio,markets,analysis_assets};
  renderSummary(data.portfolio);renderPositions(positions);
  const assets=[...new Map([...positions,...markets,...analysis_assets].map(p=>[p.symbol,p])).values()];
  if(symbol&&!assets.some(p=>p.symbol===symbol))assets.push({symbol,name:state.selected.name||symbol});
  const optsHtml=assets.map(p=>`<option value="${safe(p.symbol)}">${safe(p.name)} · ${safe(p.symbol)}</option>`).join('');
  const selEl=$('#assetSelect');if(selEl&&selEl._lastOptsHtml!==optsHtml){selEl._lastOptsHtml=optsHtml;selEl.innerHTML=optsHtml;}
  if(symbol){
    $('#assetSelect').value=symbol;
    const position=positions.find(p=>p.symbol===symbol),market=assets.find(p=>p.symbol===symbol);
    state.selected=position||{symbol,name:market?.name||symbol,current_price:market?.price,
      discipline:{action:'HOLD_DISCIPLINE',severity:'normal',reason:'非持仓标的，仅展示行情'}};
    $('#assetName').textContent=state.selected.name;
    if(state.chart?.asset?.symbol===symbol){state.chart.lines=position?.lines||null;if(!opts?.skipChartRender)renderChart(state.chart);renderDiscipline(state.selected);}
    $('#recheckButton').disabled=position?.has_reliable_price!==true;
  }
}

function refreshPortfolioFromDashboard(){
  const sync=portfolioSyncState();
  if(sync.promise)return sync.promise;
  if(!sync.dirty)return Promise.resolve(true);
  // Defer one microtask so a burst of notifications shares one authoritative GET.
  sync.promise=Promise.resolve().then(async()=>{
    while(sync.dirty){
      const revision=sync.revision;
      try{
        const payload=await request('/api/dashboard',undefined,10000);
        if(revision!==sync.revision)continue; // Never publish a pre-commit response.
        sync.dirty=false;
        try{applyAuthoritativePortfolio(payload);}catch(error){sync.dirty=true;throw error;}
        sync.error=null;
        const warning=$('#warning');
        if(warning.dataset.portfolioSync==='1'){warning.textContent='';warning.classList.remove('negative');warning.hidden=true;delete warning.dataset.portfolioSync;}
        const status=$('#portfolioView .workbench-status');if(status)status.textContent='真实持仓已同步；与总览共用本地行情、持仓和研报';
      }catch(error){
        if(revision!==sync.revision)continue;
        sync.dirty=true;sync.error=String(error.message||error);
        sync.retryAfter=Date.now()+(state.dashboard.meta?.poll_seconds||2)*1000;
        showPortfolioSyncPending(`持仓已保存，但总览同步失败：${sync.error}。将自动重试，不要重复导入。`);
        return false;
      }
    }
    return true;
  }).finally(()=>{sync.promise=null;});
  return sync.promise;
}

function handlePortfolioInvalidation(event){
  const frame=document.querySelector('#portfolioView .workbench-frame');
  if(event.origin!==location.origin||!frame?.contentWindow||event.source!==frame.contentWindow||
     event.data?.type!=='rooftop:portfolio-invalidated')return false;
  const sync=portfolioSyncState();sync.revision++;sync.dirty=true;sync.error=null;
  showPortfolioSyncPending('持仓已保存，正在从本地数据库同步总览；旧纪律线暂不使用。');
  void refreshPortfolioFromDashboard();
  return true;
}

function renderPeriods(periods) {
  $('#periodSelector').innerHTML = periods.map(p => `<button class="period-button ${p.key === state.period ? 'active' : ''}" data-period="${safe(p.key)}">${safe(p.label)}</button>`).join('');
  $('#periodSelector').querySelectorAll('.period-button').forEach(button => button.onclick = async () => {
    state.period = button.dataset.period;
    state.chartWindow = null;
    await selectAsset(state.selected.symbol);
  });
}

const compactNumber = value => { if(value==null||!Number.isFinite(Number(value)))return '--';const n=Number(value),a=Math.abs(n); if(a>=1e8)return `${(n/1e8).toFixed(2)}亿`;if(a>=1e4)return `${(n/1e4).toFixed(2)}万`;return money(n,0); };
const signed = value => value==null?'--':`${Number(value)>=0?'+':''}${Number(value).toFixed(2)}%`;

function buildVolumeProfile(series, min, max, bins=120) {
  const step=(max-min)/bins || 1, profile=Array.from({length:bins},(_,i)=>({price:min+(i+.5)*step,volume:0}));
  const hasTurnoverWeight=series.some(p=>Number(p.volume||0)>0||Number(p.amount||0)>0);
  series.forEach(point=>{const rawWeight=Number(point.volume||0)>0?Number(point.volume):Number(point.amount||0),weight=hasTurnoverWeight?rawWeight:1;if(!(weight>0))return;const low=Math.max(0,Math.min(bins-1,Math.floor((Number(point.low)-min)/step))),high=Math.max(low,Math.min(bins-1,Math.floor((Number(point.high)-min)/step))),share=weight/(high-low+1||1);for(let i=low;i<=high;i++)profile[i].volume+=share;});
  const total=profile.reduce((sum,item)=>sum+item.volume,0)||1;
  const quantile=q=>{let sum=0;for(const item of profile){sum+=item.volume;if(sum/total>=q)return item.price;}return profile[profile.length-1].price;};
  const ranges={p70:[quantile(.15),quantile(.85)],p90:[quantile(.05),quantile(.95)]};
  const concentration=range=>(range[1]-range[0])/Math.max((range[1]+range[0])/2,.000001)*100;
  return {profile,ranges,c70:concentration(ranges.p70),c90:concentration(ranges.p90),maxVolume:Math.max(...profile.map(item=>item.volume),1),hasTurnoverWeight};
}

function hoverStats(point, absoluteIndex, payload, context=null) {
  const query=context?.query||$,chartState=context?.state||state;
  const full=payload.series,turnover=point.turnover_rate ?? (absoluteIndex===full.length-1?payload.quote?.turnover_rate:null);
  const rangeStart=chartState.chartWindow?.start||0,baseClose=Number(full[rangeStart]?.close);
  const cumulative=baseClose?(Number(point.close)/baseClose-1)*100:null;
  const amountPrefix=point.amount_estimated?'≈':'';
  const isFund=['STRATEGY_FUND','STRATEGY_PORTFOLIO'].includes(payload.asset?.asset_type);
  const pxDigits=Math.abs(Number(point.close||0))>=1000?2:3;
  const pxUnit=isFund?'¥':'';
  query('#chartHoverStats').innerHTML=`<strong>${safe(String(point.time).replace('T',' ').slice(0,19))}</strong><span>${isFund?'日涨跌':'涨跌幅'} <b style="color:${chartTrendColor(point.change_pct)}">${signed(point.change_pct)}</b></span><span>开 <b>${pxUnit}${money(point.open,pxDigits)}</b></span><span>高 <b>${pxUnit}${money(point.high,pxDigits)}</b></span><span>低 <b>${pxUnit}${money(point.low,pxDigits)}</b></span><span>收 <b>${pxUnit}${money(point.close,pxDigits)}</b></span>${isFund?'':`<span>换 <b>${turnover==null?'--':Number(turnover).toFixed(2)+'%'}</b></span>`}<span>量 <b>${compactNumber(point.volume)}</b></span><span>额 <b>${amountPrefix}${point.amount?compactNumber(point.amount):'--'}</b></span><span>区间涨幅 <b style="color:${chartTrendColor(cumulative)}">${signed(cumulative)}</b></span>`;
}

function indicatorSvg(series, scale, kind, upColor, downColor) {
  const {width,height,left,right,x}=scale,plotRight=width-right,plotWidth=plotRight-left,innerTop=18,innerBottom=8,innerHeight=height-innerTop-innerBottom;
  let content='',labels='';
  if(kind==='amount'&&series.every(p=>p.amount==null))return `<div class="indicator-panel"><svg viewBox="0 0 ${width} ${height}"><text x="${left}" y="18">成交额 · 暂无可靠数据</text></svg></div>`;
  if(kind==='amount'){
    const values=series.map(p=>Number(p.amount||0)),max=Math.max(...values,1),bar=Math.max(1,Math.min(8,plotWidth/series.length*.72));
    content=series.map((p,i)=>{const h=values[i]/max*innerHeight,color=Number(p.close)>=Number(p.open)?upColor:downColor;return `<rect x="${x(i)-bar/2}" y="${height-innerBottom-h}" width="${bar}" height="${h}" fill="${color}" opacity=".72"/>`;}).join('');
    labels=`<text x="${left}" y="11">成交额　峰值 ${compactNumber(max)}</text>`;
  }else if(kind==='kdj'){
    const values=series.flatMap(p=>[Number(p.kdj_k??50),Number(p.kdj_d??50),Number(p.kdj_j??50)]),min=Math.min(-20,...values),max=Math.max(120,...values),yy=v=>innerTop+(max-v)*innerHeight/(max-min||1),line=(key,color)=>`<polyline fill="none" stroke="${color}" stroke-width="1.2" points="${series.map((p,i)=>`${x(i)},${yy(Number(p[key]??50))}`).join(' ')}"/>`;
    content=`<line class="indicator-grid" x1="${left}" y1="${yy(80)}" x2="${plotRight}" y2="${yy(80)}"/><line class="indicator-grid" x1="${left}" y1="${yy(20)}" x2="${plotRight}" y2="${yy(20)}"/>${line('kdj_k','#f5bc60')}${line('kdj_d','#68a9ff')}${line('kdj_j','#d889ff')}`;
    labels=`<text x="${left}" y="11">KDJ　<tspan fill="#f5bc60">K</tspan> <tspan fill="#68a9ff">D</tspan> <tspan fill="#d889ff">J</tspan></text>`;
  }else{
    const values=series.flatMap(p=>[Number(p.macd_dif||0),Number(p.macd_dea||0),Number(p.macd_hist||0)]),min=Math.min(0,...values),max=Math.max(0,...values),yy=v=>innerTop+(max-v)*innerHeight/(max-min||1),zero=yy(0),bar=Math.max(1,Math.min(7,plotWidth/series.length*.62)),line=(key,color)=>`<polyline fill="none" stroke="${color}" stroke-width="1.1" points="${series.map((p,i)=>`${x(i)},${yy(Number(p[key]||0))}`).join(' ')}"/>`;
    content=`<line class="indicator-grid" x1="${left}" y1="${zero}" x2="${plotRight}" y2="${zero}"/>${series.map((p,i)=>{const value=Number(p.macd_hist||0),yv=yy(value);return `<rect x="${x(i)-bar/2}" y="${Math.min(zero,yv)}" width="${bar}" height="${Math.max(1,Math.abs(zero-yv))}" fill="${value>=0?upColor:downColor}" opacity=".7"/>`;}).join('')}${line('macd_dif','#f5bc60')}${line('macd_dea','#68a9ff')}`;
    labels=`<text x="${left}" y="11">MACD(12,26,9)　<tspan fill="#f5bc60">DIF</tspan> <tspan fill="#68a9ff">DEA</tspan></text>`;
  }
  return `<div class="indicator-panel"><svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">${labels}${content}<line class="linked-crosshair crosshair" y1="0" y2="${height}" visibility="hidden"/></svg></div>`;
}

function renderChart(payload, context=null) {
  const query=context?.query||(selector=>document.querySelector(selector)),$=query,chartState=context?.state||state,prefix=context?.prefix||'';
  const full=payload.series||[];
  if(!full.length){query('#chart').innerHTML='<div class="empty-state">该周期暂无本地数据，请先刷新该标的。</div>';return;}
  const activePeriod=payload.period||chartState.period||'1d';
  const defaultVisible=payload.chart_type==='line'?Math.min(full.length,activePeriod==='5d'?600:242):Math.min(full.length,90);
  const minSpan=Math.min(5,full.length);
  if(!chartState.chartWindow||chartState.chartWindow.key!==`${payload.asset.symbol}:${payload.period}`)chartState.chartWindow={key:`${payload.asset.symbol}:${payload.period}`,start:Math.max(0,full.length-defaultVisible),end:full.length};
  const windowState=chartState.chartWindow;windowState.end=Math.min(full.length,Math.max(minSpan,windowState.end));windowState.start=Math.max(0,Math.min(windowState.start,windowState.end-Math.min(2,full.length)));
  const rawChartW=Math.round(query('#chart').clientWidth||0),viewportW=typeof window!=='undefined'&&window.innerWidth?window.innerWidth:(rawChartW||1000),isStackedBody=rawChartW>0&&viewportW<=820;
  const series=full.slice(windowState.start,windowState.end),width=rawChartW>0?Math.max(280,rawChartW):1000,sideWidth=rawChartW>0?(isStackedBody?width:200):225,columnGap=8,mainWidth=isStackedBody?width:Math.max(300,width-sideWidth-columnGap),height=340,left=58,right=8,top=8,bottom=28,plotRight=mainWidth-right;
  const levels=payload.lines?[payload.lines.cost,payload.lines.stop_loss,payload.lines.take_profit].filter(Number.isFinite):[],lows=series.map(p=>Number(p.low)),highs=series.map(p=>Number(p.high));let min=Math.min(...lows,...levels),max=Math.max(...highs,...levels);const padding=Math.max((max-min)*.05,Math.abs(max)*.003,.001);min-=padding;max+=padding;
  const plotWidth=plotRight-left,plotHeight=height-top-bottom,x=i=>left+(i+.5)*plotWidth/series.length,y=v=>top+(max-v)*plotHeight/(max-min||1),upColor=chartTrendColor(1),downColor=chartTrendColor(-1);
  let grid='';for(let i=0;i<8;i++){const gy=top+i*plotHeight/7,gv=max-i*(max-min)/7;grid+=`<line class="grid" x1="${left}" y1="${gy}" x2="${plotRight}" y2="${gy}"/><text class="y-axis-label" x="4" y="${gy+3}">${money(gv,max<10?3:2)}</text>`;}
  let plot='';if(payload.chart_type==='line'){const points=series.map((p,i)=>`${x(i)},${y(Number(p.close))}`).join(' ');plot=`<polygon class="area" points="${left},${height-bottom} ${points} ${plotRight},${height-bottom}"/><polyline class="price-line" points="${points}"/>`;}else{const candleWidth=Math.max(1,Math.min(9,plotWidth/series.length*.68));plot=series.map((p,i)=>{const open=Number(p.open),close=Number(p.close),color=close>=open?upColor:downColor,topY=Math.min(y(open),y(close)),body=Math.max(1,Math.abs(y(open)-y(close)));return `<line class="wick" stroke="${color}" x1="${x(i)}" y1="${y(Number(p.high))}" x2="${x(i)}" y2="${y(Number(p.low))}"/><rect class="candle" x="${x(i)-candleWidth/2}" y="${topY}" width="${candleWidth}" height="${body}" fill="${color}"/>`;}).join('');const ma=series.map((p,i)=>p.ma5==null?null:`${x(i)},${y(Number(p.ma5))}`).filter(Boolean).join(' ');if(ma)plot+=`<polyline class="ma-line" points="${ma}"/>`;}
  const isFundChart=['STRATEGY_FUND','STRATEGY_PORTFOLIO'].includes(payload.asset?.asset_type);
  const lvlFmt=v=>`${isFundChart?'¥':''}${money(v,Math.abs(v)>=1000?2:3)}`;
  const levelMeta=payload.lines?[[isFundChart?'本金':'成本',payload.lines.cost,chartThemeColor('--blue','#2463c4')],['止损',payload.lines.stop_loss,chartThemeColor('--red','#c83144')],['止盈',payload.lines.take_profit,chartThemeColor('--amber','#92620b')]].filter(([,value])=>Number.isFinite(value)):[],levelSvg=levelMeta.map(([name,value,color])=>`<line class="level" stroke="${color}" x1="${left}" y1="${y(value)}" x2="${plotRight}" y2="${y(value)}"/><text class="tag" fill="${color}" x="${left+5}" y="${y(value)-4}">${name} ${lvlFmt(value)}</text>`).join('');
  const chips=buildVolumeProfile(series,min,max),leftStackHeight=isStackedBody?220:599,chipFooterHeight=isStackedBody?64:72,chipPlotHeight=leftStackHeight-chipFooterHeight,chipX=8,chipAxisWidth=58,chipAxisX=sideWidth-chipAxisWidth,chipMax=chipAxisX-chipX-4,chipY=price=>8+(max-price)*(chipPlotHeight-16)/(max-min||1),chipHeight=Math.max(.5,(chipPlotHeight-16)/chips.profile.length*.86),chipBars=chips.profile.map(item=>{const w=item.volume/chips.maxVolume*chipMax,color=item.price<=Number(series[series.length-1].close)?upColor:downColor;return `<rect class="chip-bar" x="${chipX}" y="${chipY(item.price)-chipHeight/2}" width="${w}" height="${chipHeight}" fill="${color}"/>`;}).join(''),chipAxisTicks=Array.from({length:8},(_,i)=>{const price=max-i*(max-min)/7,ty=chipY(price);return `<line class="chip-axis-grid" x1="${chipX}" y1="${ty}" x2="${chipAxisX}" y2="${ty}"/><line class="chip-axis-tick" x1="${chipAxisX-4}" y1="${ty}" x2="${chipAxisX+2}" y2="${ty}"/><text class="chip-axis-label" x="${chipAxisX+4}" y="${ty+3}">${money(price,max<10?3:2)}</text>`;}).join(''),chipLabel=chips.hasTurnoverWeight?'筹码分布（量价估算）':'筹码分布（价格驻留）',chipHtml=`<aside class="chip-side-panel"><svg viewBox="0 0 ${sideWidth} ${chipPlotHeight}" preserveAspectRatio="none">${chipAxisTicks}${chipBars}<line class="chip-axis-line" x1="${chipAxisX}" y1="8" x2="${chipAxisX}" y2="${chipPlotHeight-8}"/></svg><div class="chip-footer"><strong>${chipLabel}</strong><span>70% ${money(chips.ranges.p70[0],3)}–${money(chips.ranges.p70[1],3)}　集中 ${chips.c70.toFixed(1)}%</span><span>90% ${money(chips.ranges.p90[0],3)}–${money(chips.ranges.p90[1],3)}　集中 ${chips.c90.toFixed(1)}%</span></div></aside>`;
  const labelAt=i=>{const t=String(series[i].time);return t.includes('T')?(activePeriod==='5d'||windowState.end-windowState.start>260?t.slice(5,10)+' '+t.slice(11,16):t.slice(11,16)):t.slice(0,10);},indices=[...new Set([0,Math.floor((series.length-1)/2),series.length-1])],labels=indices.map((i,idx)=>`<text x="${idx===0?left:idx===indices.length-1?plotRight-2:x(i)}" style="text-anchor:${idx===0?'start':idx===indices.length-1?'end':'middle'}" y="${height-8}">${safe(labelAt(i))}</text>`).join('');
  const indicatorScale={width:mainWidth,height:82,left,right,x};
  const fmtStamp=raw=>{const s=String(raw||'');return s.includes('T')?s.slice(0,16).replace('T',' '):s.slice(0,10);};
  const isIntraday=activePeriod==='time'||activePeriod==='5d'||(activePeriod.endsWith('m')&&activePeriod!=='1mo');
  const lastDayMs=Date.parse(String(full[full.length-1]?.time||'').slice(0,10));
  const presetDefs=isIntraday?[['1d','近1日',1],['5d','近5日',5],['1m','近1月',31],['all','全部',0]]:[['1m','近1月',31],['3m','近3月',92],['6m','近6月',183],['1y','近1年',366],['all','近3年/全部',0]];
  const presetHtml=presetDefs.map(([key,lbl,days])=>{let pStart=0;if(days>0&&Number.isFinite(lastDayMs)){const cutIso=new Date(lastDayMs-days*86400000).toISOString().slice(0,10);const idx=full.findIndex(item=>String(item.time||'').slice(0,10)>=cutIso);pStart=idx>=0?Math.min(idx,full.length-minSpan):Math.max(0,full.length-minSpan);}const isActive=Math.abs(windowState.start-pStart)<=1&&windowState.end===full.length;return `<button type="button" class="chart-zoom-btn ${isActive?'is-active':''}" data-chart-horizon="${key}" data-range-start="${pStart}" data-range-end="${full.length}">${lbl}</button>`;}).join('');
  const zoomBarHtml=`<div class="chart-zoom-bar" data-default-span="${defaultVisible}"><div class="chart-zoom-range"><span>可视区间</span><strong>${safe(fmtStamp(series[0].time))} ~ ${safe(fmtStamp(series[series.length-1].time))}</strong><small>显示 ${series.length} / ${full.length} 根</small></div><div class="chart-zoom-controls" role="group" aria-label="横轴时间跨度与缩放">${presetHtml}<span class="chart-zoom-sep" aria-hidden="true"></span><button type="button" class="chart-zoom-btn" data-chart-zoom="in" title="放大横轴（聚焦细节）">＋ 放大</button><button type="button" class="chart-zoom-btn" data-chart-zoom="out" title="缩小横轴（查看更多历史）">－ 缩小</button><button type="button" class="chart-zoom-btn" data-chart-zoom="reset" title="重置默认横轴视野">⟲ 重置</button></div></div>`;
  const scrubH=38,scrubPadL=left,scrubPadR=8,scrubW=Math.max(120,width-scrubPadL-scrubPadR),sampleStep=Math.max(1,Math.ceil(full.length/240)),sampled=[];
  for(let i=0;i<full.length;i+=sampleStep)sampled.push([i,Number(full[i].close)]);
  if(sampled[sampled.length-1]?.[0]!==full.length-1)sampled.push([full.length-1,Number(full[full.length-1].close)]);
  const sCloses=sampled.map(p=>p[1]),sMin=Math.min(...sCloses),sMax=Math.max(...sCloses),sSpan=sMax-sMin||1,sx=idx=>scrubPadL+(full.length>1?idx/(full.length-1):0)*scrubW,sy=val=>4+(sMax-val)*20/sSpan,scrubPts=sampled.map(([idx,val])=>`${sx(idx).toFixed(1)},${sy(val).toFixed(1)}`).join(' '),selX1=scrubPadL+(windowState.start/Math.max(full.length,1))*scrubW,selX2=Math.max(selX1+8,scrubPadL+(windowState.end/Math.max(full.length,1))*scrubW),midIdx=Math.floor((full.length-1)/2);
  const scrubberHtml=`<div class="chart-x-scrubber" data-scrub-left="${scrubPadL}" data-scrub-width="${scrubW}" data-view-width="${width}" title="拖拽选区平移横轴 · 拖动左右边缘手柄缩放时间范围"><svg viewBox="0 0 ${width} ${scrubH}" preserveAspectRatio="none"><rect class="scrubber-track" x="${scrubPadL}" y="2" width="${scrubW}" height="24" rx="4"/><polygon class="scrubber-area" points="${scrubPadL},26 ${scrubPts} ${scrubPadL+scrubW},26"/><polyline class="scrubber-line" points="${scrubPts}"/><rect class="scrubber-mask" x="${scrubPadL}" y="2" width="${Math.max(0,selX1-scrubPadL)}" height="24"/><rect class="scrubber-mask" x="${selX2}" y="2" width="${Math.max(0,scrubPadL+scrubW-selX2)}" height="24"/><rect class="scrubber-window" data-scrub-role="move" x="${selX1}" y="2" width="${selX2-selX1}" height="24" rx="3"/><rect class="scrubber-handle" data-scrub-role="left" x="${selX1-4}" y="5" width="8" height="18" rx="2"/><rect class="scrubber-handle" data-scrub-role="right" x="${selX2-4}" y="5" width="8" height="18" rx="2"/><text class="scrubber-label" x="${scrubPadL}" y="36" style="text-anchor:start">${safe(fmtStamp(full[0].time))}</text><text class="scrubber-label" x="${scrubPadL+scrubW/2}" y="36" style="text-anchor:middle">${safe(fmtStamp(full[midIdx].time))}</text><text class="scrubber-label" x="${scrubPadL+scrubW}" y="36" style="text-anchor:end">${safe(fmtStamp(full[full.length-1].time))}</text></svg></div>`;
  const nextChartHtml=`${zoomBarHtml}<div id="chartHoverStats" class="chart-hover-stats"></div><div class="chart-body-grid"><div class="chart-left-stack"><div id="priceMainSurface" class="price-main-surface"><svg viewBox="0 0 ${mainWidth} ${height}" preserveAspectRatio="none"><defs><linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#67d9dc" stop-opacity=".22"/><stop offset="1" stop-color="#67d9dc" stop-opacity="0"/></linearGradient></defs>${grid}${plot}${levelSvg}${labels}<line id="crosshairX" class="crosshair" y1="${top}" y2="${height-bottom}" visibility="hidden"/><line id="crosshairY" class="crosshair" x1="${left}" x2="${plotRight}" visibility="hidden"/></svg></div><div class="indicator-stack">${indicatorSvg(series,indicatorScale,'amount',upColor,downColor)}${indicatorSvg(series,indicatorScale,'kdj',upColor,downColor)}${indicatorSvg(series,indicatorScale,'macd',upColor,downColor)}</div></div>${chipHtml}</div>${scrubberHtml}`;
  const chartEl=$('#chart');
  if(!prefix&&chartEl&&chartEl._lastChartHtml===nextChartHtml)return;
  if(chartEl){chartEl._lastChartHtml=nextChartHtml;chartEl.innerHTML=nextChartHtml;}
  if(prefix){query('#chart').querySelectorAll('[id]').forEach(element=>element.id=prefix+element.id);const area=query('#chart .area');if(area)area.style.fill=`url(#${prefix}areaFill)`;}
  hoverStats(series[series.length-1],windowState.end-1,payload,context);bindChartInteraction(payload,series,{width:mainWidth,height,left,right,top,bottom,plotRight,x,y},context);
  if($('#volatility'))$('#volatility').textContent='';if($('#drawdown'))$('#drawdown').textContent='';if($('#momentum'))$('#momentum').textContent='';if($('#chartFrequency')){$('#chartFrequency').textContent='';$('#chartFrequency').hidden=true;}
}
window.renderChart = renderChart;

function bindChartInteraction(payload,visible,scale,context=null){
  const query=context?.query||$,chartState=context?.state||state,root=context?.root||document;
  const element=query('#priceMainSurface'),full=payload.series,minSpan=Math.min(5,full.length);
  const handleWheel=event=>{
    if(event._chartHandled)return;
    event._chartHandled=true;
    event.preventDefault();
    const windowState=chartState.chartWindow;
    const old=windowState.end-windowState.start,rect=element.getBoundingClientRect(),rectW=Math.max(rect.width||300,1);
    const dx=Number(event.deltaX||0),dy=Number(event.deltaY||0);
    if(Math.abs(dx)>Math.abs(dy)&&!event.ctrlKey){
      const shift=Math.round(dx/rectW*old*1.2)||(dx>0?1:-1),ns=Math.max(0,Math.min(full.length-old,windowState.start+shift));
      if(ns!==windowState.start){windowState.start=ns;windowState.end=ns+old;renderChart(payload,context);}
      return;
    }
    if(dy===0)return;
    let next=Math.min(full.length,Math.max(minSpan,Math.round(old*(dy>0?1.16:.86))));
    if(dy<0&&next===old&&old>minSpan)next=old-1;
    if(dy>0&&next===old&&old<full.length)next=old+1;
    const ratio=Math.max(0,Math.min(1,(event.clientX-rect.left)/rectW*scale.width/Math.max(scale.plotRight,1))),anchor=windowState.start+Math.round(old*ratio);
    windowState.start=Math.max(0,Math.min(full.length-next,anchor-Math.round(next*ratio)));
    windowState.end=windowState.start+next;
    renderChart(payload,context);
  };
  const handlePointerDown=event=>{
    if(event.button!==0||event._chartHandled)return;
    event._chartHandled=true;
    event.preventDefault();
    const windowState=chartState.chartWindow;
    state.chartDrag={mode:'pan',payload,context,chartState,startX:event.clientX,start:windowState.start,end:windowState.end,span:windowState.end-windowState.start,pixels:Math.max(element.getBoundingClientRect().width||300,1),pendingX:event.clientX,frame:null};
    document.body.classList.add('chart-dragging');
    element.classList.add('dragging');
  };
  const handlePointerLeave=()=>{
    if(!state.chartDrag)root.querySelectorAll('.crosshair').forEach(line=>line.setAttribute('visibility','hidden'));
  };
  const handlePointerMove=event=>{
    if(state.chartDrag||event._chartMoveHandled)return;
    event._chartMoveHandled=true;
    const windowState=chartState.chartWindow;
    const rect=element.getBoundingClientRect(),svgX=(event.clientX-rect.left)/Math.max(rect.width||300,1)*scale.width;
    if(svgX<scale.left||svgX>scale.plotRight)return;
    const index=Math.max(0,Math.min(visible.length-1,Math.floor((svgX-scale.left)/Math.max(scale.plotRight-scale.left,1)*visible.length))),point=visible[index],px=scale.x(index),py=scale.y(Number(point.close));
    hoverStats(point,windowState.start+index,payload,context);
    const crossX=query('#crosshairX'),crossY=query('#crosshairY');
    crossX.setAttribute('x1',px);crossX.setAttribute('x2',px);crossX.setAttribute('visibility','visible');
    crossY.setAttribute('y1',py);crossY.setAttribute('y2',py);crossY.setAttribute('visibility','visible');
    root.querySelectorAll('.linked-crosshair').forEach(line=>{line.setAttribute('x1',px);line.setAttribute('x2',px);line.setAttribute('visibility','visible');});
  };
  const handleDblClick=event=>{
    if(event&&event._chartHandled)return;
    if(event)event._chartHandled=true;
    const windowState=chartState.chartWindow;
    const zBar=typeof root.querySelector==='function'?root.querySelector('.chart-zoom-bar'):null;
    const defSpan=Math.min(full.length,Math.max(minSpan,Number(zBar?.dataset?.defaultSpan)||90));
    if(windowState.start===0&&windowState.end===full.length){
      windowState.start=Math.max(0,full.length-defSpan);windowState.end=full.length;
    }else{
      windowState.start=0;windowState.end=full.length;
    }
    renderChart(payload,context);
  };
  element.onwheel=handleWheel;
  element.onpointerdown=handlePointerDown;
  element.onpointerleave=handlePointerLeave;
  element.onpointermove=handlePointerMove;
  element.ondblclick=handleDblClick;
  const leftStack=typeof root.querySelector==='function'?root.querySelector('.chart-left-stack'):null;
  if(leftStack){
    leftStack.onwheel=handleWheel;
    leftStack.onpointerdown=handlePointerDown;
    leftStack.onpointerleave=handlePointerLeave;
    leftStack.onpointermove=handlePointerMove;
    leftStack.ondblclick=handleDblClick;
  }
  if(typeof root.querySelectorAll==='function'){
    root.querySelectorAll('[data-chart-horizon]').forEach(btn=>{
      btn.onclick=()=>{
        const windowState=chartState.chartWindow;
        const s=Math.max(0,Math.min(full.length-minSpan,Number(btn.dataset.rangeStart)||0)),e=Math.min(full.length,Math.max(s+minSpan,Number(btn.dataset.rangeEnd)||full.length));
        windowState.start=s;windowState.end=e;renderChart(payload,context);
      };
    });
    root.querySelectorAll('[data-chart-zoom]').forEach(btn=>{
      btn.onclick=()=>{
        const windowState=chartState.chartWindow;
        const act=btn.dataset.chartZoom,old=windowState.end-windowState.start;
        if(act==='reset'){
          const zBar=typeof root.querySelector==='function'?root.querySelector('.chart-zoom-bar'):null;
          const defSpan=Math.min(full.length,Math.max(minSpan,Number(zBar?.dataset?.defaultSpan)||90));
          windowState.start=Math.max(0,full.length-defSpan);windowState.end=full.length;
        }else{
          let next=Math.min(full.length,Math.max(minSpan,Math.round(old*(act==='in'?.72:1.38))));
          if(act==='in'&&next===old&&old>minSpan)next=old-1;
          if(act==='out'&&next===old&&old<full.length)next=old+1;
          const anchor=windowState.end;
          windowState.end=anchor;
          windowState.start=Math.max(0,windowState.end-next);
          windowState.end=Math.min(full.length,windowState.start+next);
        }
        renderChart(payload,context);
      };
    });
  }
  const scrubber=typeof root.querySelector==='function'?root.querySelector('.chart-x-scrubber'):null;
  if(scrubber){
    scrubber.onpointerdown=event=>{
      if(event.button!==0)return;
      event.preventDefault();
      const windowState=chartState.chartWindow;
      const rect=scrubber.getBoundingClientRect(),viewW=Number(scrubber.dataset.viewWidth)||rect.width||1000,padL=Number(scrubber.dataset.scrubLeft)||58,scrubW=Math.max(1,Number(scrubber.dataset.scrubWidth)||(viewW-padL-8));
      const pxScale=rect.width/viewW,trackPx=Math.max(1,scrubW*pxScale),trackLeft=rect.left+padL*pxScale;
      const role=event.target?.getAttribute?.('data-scrub-role')||'track';
      if(role==='track'){
        const clickRatio=Math.max(0,Math.min(1,(event.clientX-trackLeft)/trackPx)),span=windowState.end-windowState.start;
        const nextStart=Math.max(0,Math.min(full.length-span,Math.round(clickRatio*full.length-span/2)));
        windowState.start=nextStart;windowState.end=nextStart+span;renderChart(payload,context);
      }
      state.chartDrag={mode:role==='left'?'scrub-left':role==='right'?'scrub-right':'scrub-move',payload,context,chartState,startX:event.clientX,start:windowState.start,end:windowState.end,span:windowState.end-windowState.start,pixels:trackPx,minSpan,pendingX:event.clientX,frame:null};
      document.body.classList.add('chart-dragging');
    };
  }
}

document.addEventListener('pointermove',event=>{const drag=state.chartDrag;if(!drag)return;drag.pendingX=event.clientX;if(drag.frame)return;drag.frame=requestAnimationFrame(()=>{drag.frame=null;const target=drag.chartState||state,total=drag.payload.series.length,minS=drag.minSpan||Math.min(5,total),pxDelta=drag.pendingX-drag.startX,idxDelta=Math.round(pxDelta/Math.max(drag.pixels,1)*(drag.mode==='pan'?-drag.span:total));if(drag.mode==='pan'){const start=Math.max(0,Math.min(total-drag.span,drag.start+idxDelta));if(start!==target.chartWindow.start){target.chartWindow.start=start;target.chartWindow.end=start+drag.span;renderChart(drag.payload,drag.context);}}else if(drag.mode==='scrub-move'){const start=Math.max(0,Math.min(total-drag.span,drag.start+idxDelta));if(start!==target.chartWindow.start){target.chartWindow.start=start;target.chartWindow.end=start+drag.span;renderChart(drag.payload,drag.context);}}else if(drag.mode==='scrub-left'){const start=Math.max(0,Math.min(drag.end-minS,drag.start+idxDelta));if(start!==target.chartWindow.start){target.chartWindow.start=start;renderChart(drag.payload,drag.context);}}else if(drag.mode==='scrub-right'){const end=Math.min(total,Math.max(drag.start+minS,drag.end+idxDelta));if(end!==target.chartWindow.end){target.chartWindow.end=end;renderChart(drag.payload,drag.context);}}});});
document.addEventListener('pointerup',()=>{if(!state.chartDrag)return;if(state.chartDrag.frame)cancelAnimationFrame(state.chartDrag.frame);state.chartDrag=null;document.body.classList.remove('chart-dragging');document.querySelectorAll('.price-main-surface').forEach(element=>element.classList.remove('dragging'));});
window.addEventListener('blur',()=>{state.chartDrag=null;document.body.classList.remove('chart-dragging');});
function renderMarketQuoteChart(chartPayload = marketQuoteState?.chart) {
  const mqRoot = $('#marketquoteView');
  if (!chartPayload || !mqRoot) return;
  const ctx = marketQuoteChartContext(mqRoot);
  if (ctx) renderChart(chartPayload, ctx);
}

(() => {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  let lastContainerWidth = 0;
  let debounceTimer = 0;
  let rafId = 0;

  const redrawActiveChartsOnResize = (widthHint = 0) => {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = requestAnimationFrame(() => {
      rafId = 0;
      const target = document.querySelector('main') || document.body;
      const w = Math.round(widthHint || target?.clientWidth || window.innerWidth || 0);
      if (w <= 0) return;
      if (lastContainerWidth > 0 && Math.abs(w - lastContainerWidth) < 4) return;
      const shouldRedraw = lastContainerWidth > 0;
      lastContainerWidth = w;
      if (!shouldRedraw) return;
      if (state.chart && $('#overviewView.active')) renderChart(state.chart);
      window.OverviewStrategies?.redrawCharts?.();
      if (marketQuoteState?.chart && $('#marketquoteView.active')) renderMarketQuoteChart?.(marketQuoteState.chart);
      if (typeof Event === 'function') {
        window.dispatchEvent(new Event('rooftop:container-resized'));
      }
    });
  };

  const scheduleContainerResize = (widthHint = 0) => {
    if (debounceTimer) window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(() => {
      debounceTimer = 0;
      redrawActiveChartsOnResize(widthHint);
    }, 120);
  };

  window.addEventListener('resize', () => scheduleContainerResize(0));

  if (typeof ResizeObserver === 'function') {
    const attach = () => {
      const target = document.querySelector('main') || document.body;
      if (!target) return;
      lastContainerWidth = Math.round(target.clientWidth || 0);
      new ResizeObserver(entries => {
        const entry = entries && entries[0];
        const nextW = Math.round(entry?.contentRect?.width ?? target.clientWidth ?? 0);
        if (nextW > 0 && Math.abs(nextW - lastContainerWidth) >= 4) {
          scheduleContainerResize(nextW);
        }
      }).observe(target);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', attach, { once: true });
    else attach();
  }
})();

function renderOtherViews(data) {
  renderStrategyLab(data.strategy_lab);
  ['strategy'].forEach(bindSearch);
}

async function loadReportLibrary(){
  return window.loadFinanceLibrary?.();
}

function researchMetric(value,digits=2){return value===null||value===undefined||value===''||!Number.isFinite(Number(value))?'—':Number(value).toFixed(digits);}

function miniCurveSvg(series,benchmark=[],width=420,height=132,label='研究净值曲线'){
  if(!Array.isArray(series)||!series.length)return '<div class="mini-chart-empty">暂无已保存曲线，请运行后查看</div>';
  const validPoint=p=>p&&p.value!==null&&p.value!==undefined&&p.value!==''&&Number.isFinite(Number(p.value));
  if(!series.every(validPoint))return '<div class="mini-chart-empty">曲线含缺失或无效数值，未连接为净值走势</div>';
  const labelPoint=p=>`${safe(p.time)} · ${safe(researchMetric(p.value))}`;
  if(series.length===1)return `<div class="mini-chart-empty">仅有1个真实数据点，无法绘制走势</div><div class="curve-head"><strong>${labelPoint(series[0])}</strong></div>`;
  const reference=Array.isArray(benchmark)&&benchmark.length>1&&benchmark.every(validPoint)?benchmark:[];
  const all=[...series,...reference].map(p=>Number(p.value)),min=Math.min(...all),max=Math.max(...all),span=max-min||1,pad=9;
  const path=points=>points.map((point,index)=>`${index?'L':'M'} ${(pad+index/(points.length-1)*(width-pad*2)).toFixed(1)} ${(height-pad-(Number(point.value)-min)/span*(height-pad*2)).toFixed(1)}`).join(' ');
  const main=path(series),base=reference.length?`<path class="mini-benchmark" d="${path(reference)}"/>`:'';
  return `<svg class="mini-curve" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="${safe(label)}"><defs><linearGradient id="miniFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#31d6a0" stop-opacity=".28"/><stop offset="1" stop-color="#31d6a0" stop-opacity="0"/></linearGradient></defs><path class="mini-area" d="${main} L ${width-pad} ${height-pad} L ${pad} ${height-pad} Z"/><path class="mini-main" d="${main}"/>${base}</svg><div class="curve-head"><strong>${labelPoint(series[0])}</strong><strong>${labelPoint(series[series.length-1])}</strong></div>`;
}

function factorJudgement(item){const m=item.latest_metrics||{};if(m.ic===null||m.ic===undefined)return '尚未评估';const strength=Math.abs(Number(m.rank_ic||0));return strength>=.05?'在当前小样本中有一定截面区分度':strength>=.02?'区分度偏弱，需要扩大样本验证':'当前样本中几乎没有稳定区分度';}

function researchExecutionHtml(value){
  if(value?.version?.startsWith('configured-akquant-portfolio-'))return `<p>配置组合回测 · AKQuant ${safe(value.engine_version)} · 本金 ${researchMetric(value.initial_cash)} 元；完整参数、成交和输入摘要见上方“运行记录”。</p>`;
  const config=value&&typeof value==='object'&&!Array.isArray(value)?value:{},data=config.data_provenance&&typeof config.data_provenance==='object'?config.data_provenance:{};
  const numeric=['initial_cash','minimum_commission','commission_rate','sell_stamp_tax_rate','transfer_fee_rate','slippage_rate','lot_size'];
  const validNumber=v=>(typeof v==='number'||typeof v==='string'&&v.trim()!=='')&&Number.isFinite(Number(v))&&Number(v)>=0;
  const missing=numeric.filter(key=>!validNumber(config[key]));
  for(const key of ['version','research_pipeline','return_basis','fill_policy','cost_basis'])if(typeof config[key]!=='string'||!config[key])missing.push(key);
  if(typeof config.t_plus_one!=='boolean')missing.push('t_plus_one');
  for(const key of ['source','start','end','adjust_mode'])if(typeof data[key]!=='string'||!data[key])missing.push(`data_provenance.${key}`);
  if(!validNumber(data.rows)||Number(data.rows)<1)missing.push('data_provenance.rows');
  if(!Array.isArray(config.warnings))missing.push('warnings');
  const risk=config.risk_policy&&typeof config.risk_policy==='object'?config.risk_policy:{};
  const enforcement=config.risk_enforcement&&typeof config.risk_enforcement==='object'?config.risk_enforcement:{};
  if(!Object.keys(risk).length)missing.push('risk_policy');
  if(!Array.isArray(enforcement.implemented)||!Array.isArray(enforcement.not_implemented))missing.push('risk_enforcement');
  const recognized=config.research_pipeline==='EXPERIMENTAL_SINGLE_ASSET'&&config.return_basis==='ADJUSTED_PRICE_APPROXIMATION';
  const pct=key=>validNumber(config[key])?`${researchMetric(Number(config[key])*100,4)}%`:'未记录';
  const number=(key,digits=2)=>validNumber(config[key])?researchMetric(config[key],digits):'未记录';
  const warnings=Array.isArray(config.warnings)?config.warnings.filter(item=>typeof item==='string'&&item.trim()):[];
  const status=missing.length?'旧口径／配置不全，无法与新结果直接比较':recognized?'实验性单标的 · 前复权价格近似':'未识别的执行口径，无法与新结果直接比较';
  const rows=[
    ['执行版本',config.version||'未记录'],
    ['研究口径',`${config.research_pipeline||'未记录'} · ${config.return_basis||'未记录'}`],
    ['本金与佣金',`初始资金 ${number('initial_cash')} 元；佣金 ${pct('commission_rate')}，每笔最低 ${number('minimum_commission')} 元`],
    ['其他执行成本',`滑点 ${pct('slippage_rate')}；卖出印花税 ${pct('sell_stamp_tax_rate')}；过户费 ${pct('transfer_fee_rate')}`],
    ['成交规则',`${config.fill_policy==='NEXT_OPEN'?'下一交易日开盘':config.fill_policy||'未记录'}；每手 ${number('lot_size',0)} 份/股；T+1 ${config.t_plus_one===true?'启用':config.t_plus_one===false?'关闭':'未记录'}`],
    ['信号时点',config.signal_lag||'未记录'],
    ['止损成本基准',config.cost_basis==='ACTUAL_FILL_PLUS_BUY_FEES'?'引擎实际成交价与买入费用':config.cost_basis||'未记录'],
    ['价格数据',`${data.source||'来源未记录'} · ${data.adjust_mode||'复权未记录'} · ${validNumber(data.rows)?researchMetric(data.rows,0):'未知'} 条；${data.start||'起点未知'} → ${data.end||'终点未知'}`],
  ];
  const riskNames={stop_loss_pct:'止损',take_profit_pct:'止盈',trailing_stop_pct:'移动止损',max_position_pct:'仓位上限',max_drawdown_pct:'回撤红线',max_daily_loss_pct:'单日损失',turnover_limit:'换手上限'};
  const ruleNames={stop_loss:'收盘止损',take_profit:'收盘止盈',trailing_stop:'收盘移动止损',max_position_pct:'仓位上限',akquant_max_account_drawdown:'引擎账户回撤门槛',akquant_max_daily_loss:'引擎单日损失门槛',turnover_limit:'换手上限',liquidity_rule:'流动性文字规则',stress_rules:'压力情景'};
  const ruleList=items=>Array.isArray(items)?items.filter(item=>typeof item==='string').map(item=>ruleNames[item]||item).join('、')||'无':'未记录';
  rows.push(['当次风控快照',Object.entries(riskNames).filter(([key])=>validNumber(risk[key])).map(([key,name])=>`${name} ${researchMetric(Number(risk[key])*100)}%`).join('；')||'未记录'],
    ['已接入引擎',ruleList(enforcement.implemented)],['未接入执行',ruleList(enforcement.not_implemented)]);
  return `<div class="inline-result research-execution"><strong>（口径）${safe(status)}</strong><span>${safe(data.source||'来源未记录')} · ${validNumber(data.rows)?researchMetric(data.rows,0):'未知'} 条 · ${safe(data.start||'起点未知')} → ${safe(data.end||'终点未知')}</span><span>未接入执行：${safe(ruleList(enforcement.not_implemented))}</span><details><summary>查看执行成本、数据来源与限制</summary>${rows.map(([name,text])=>`<span><b>${safe(name)}</b>：${safe(text)}</span>`).join('')}${missing.length?`<span>缺少记录：${safe(missing.join('、'))}。请重新运行，不推定旧结果使用当前默认值。</span>`:''}${warnings.map(text=>`<span>（限制）${safe(text)}</span>`).join('')}</details></div>`;
}

function factorEvaluationHtml(item){
  const m=item.latest_metrics||{},current=m.execution_simulated===false&&m.return_clipped===false;
  return `<strong>${safe(factorJudgement(item))}</strong><span>${safe(m.note||'点击评估后，这里显示结果。')}</span>${m.universe_count!==undefined?`<span>有效标的 ${researchMetric(m.universe_count,0)} 个 · 排除 ${researchMetric(m.excluded_count,0)} 个 · IC样本 ${researchMetric(m.ic_observations,0)} 日</span>`:''}${m.curve_status?`<span>有效次日标签 ${researchMetric(m.valid_selected_labels,0)} · 历史缺测 ${researchMetric(m.missing_label_count,0)} · 窗口外待验证 ${researchMetric(m.pending_label_count,0)}</span>`:''}${Object.keys(m).length&&!current?'<span>（旧结果）评估口径未确认，历史曲线可能含收益裁剪；请重新评估，不直接与新版结果比较。</span>':''}`;
}

function factorCurveHtml(item){
  const m=item.latest_metrics||{};
  if(m.curve_status==='INCOMPLETE_GAPS')return `<div class="mini-chart-empty">评估已完成：${safe(researchMetric(m.missing_label_count,0))} 段历史缺测，完整累计曲线不可用；没有补零或改选下一名。需先核对数据缺口，重复运行不会自动补齐。</div>`;
  if(m.curve_status==='INSUFFICIENT_LABELED_SIGNALS')return '<div class="mini-chart-empty">评估已完成，但有效前瞻标签不足，不能绘制完整累计走势。</div>';
  return miniCurveSvg(item.equity_curve,[],420,132,'无费用前瞻排序示意曲线，不是可成交模拟盘');
}

function researchDrawdownHtml(metrics,config){
  const observed=metrics?.max_drawdown_pct,budget=config?.risk_policy?.max_drawdown_pct??config?.risk?.max_drawdown_pct;
  const finite=value=>(typeof value==='number'||typeof value==='string'&&value.trim()!=='')&&Number.isFinite(Number(value));
  if(!finite(observed)||!finite(budget)||Number(budget)<0)return '<span>（观测）缺少当次回撤或预算快照，无法核对是否越线。</span>';
  const actual=Math.abs(Number(observed)),limit=Number(budget)*100,exceeded=actual>limit+1e-9;
  return `<span>（观测）最大回撤 ${researchMetric(actual)}%${exceeded?' 已超出':' 未超过'}当次预算 ${researchMetric(limit)}%。</span>`;
}

function researchUniverse(universe){
  if(!Array.isArray(universe))return [];
  const seen=new Set();
  return universe.map(item=>typeof item==='string'?{symbol:item}:item).filter(item=>{
    if(!item||typeof item.symbol!=='string'||!item.symbol.trim()||item.asset_type==='INDEX'||seen.has(item.symbol))return false;
    seen.add(item.symbol);return true;
  });
}

function renderStrategyLab(lab) {
  state.strategyLab=lab;
  const strategies=lab.strategies||[],factors=lab.factors||[],backtests=lab.backtests||[],universe=researchUniverse(lab.universe);
  const cards=strategies.map(item=>{const m=item.latest_metrics||{},curves=item.latest_curve||{};return `<article id="strategy-${safe(item.strategy_key)}" class="panel strategy-card ${state.strategyFocus===item.strategy_key?'result-focus':''}">
    <div class="panel-head"><div><span class="badge">${safe(item.category)} · ${safe(item.source_framework)}</span><h3>${safe(item.name)}</h3></div><span class="status-tag">${safe(item.status)}</span></div>
    <p>${safe(item.description)}</p>
    <div class="risk-box"><strong>策略当前风控配置</strong><div class="risk-metrics"><span>止损 <b>${researchMetric(item.stop_loss_pct==null?null:item.stop_loss_pct*100,1)}%</b></span><span>止盈 <b>${researchMetric(item.take_profit_pct==null?null:item.take_profit_pct*100,1)}%</b></span><span>移动止损 <b>${researchMetric(item.trailing_stop_pct==null?null:item.trailing_stop_pct*100,1)}%</b></span><span>仓位上限 <b>${researchMetric(item.max_position_pct==null?null:item.max_position_pct*100,0)}%</b></span><span>回撤红线 <b>${researchMetric(item.max_drawdown_pct==null?null:item.max_drawdown_pct*100,0)}%</b></span><span>单日损失 <b>${researchMetric(item.max_daily_loss_pct==null?null:item.max_daily_loss_pct*100,1)}%</b></span></div><small>流动性文字规则：${safe(item.liquidity_rule||'未设置')}</small><small>历史回测以当次快照为准。换手、流动性文字规则与压力情景尚未接入经典执行引擎。</small></div>
    <div class="backtest-summary"><span>最近标的 <b>${safe(item.latest_symbol||'未运行')}</b></span><span>总收益 <b>${m.total_return_pct===undefined?'—':researchMetric(m.total_return_pct)+'%'}</b></span><span>最大回撤 <b>${m.max_drawdown_pct===undefined?'—':researchMetric(m.max_drawdown_pct)+'%'}</b></span><span>Sharpe <b>${researchMetric(m.sharpe_ratio)}</b></span></div>
    <div class="strategy-curve"><div class="curve-head"><strong>实验性单标的回测净值</strong><span><i class="legend-main"></i>策略 <i class="legend-base"></i>无费用买入持有参考</span></div>${miniCurveSvg(curves.strategy,curves.benchmark)}</div>
    <div id="strategy-result-${safe(item.strategy_key)}" class="inline-result">${m.total_return_pct===undefined?'选择标的后运行，结果会留在本卡片内。':`<strong>最近回测已完成</strong><span>${safe(item.latest_symbol)} · 收益 ${researchMetric(m.total_return_pct)}% · 年化 ${researchMetric(Number(m.annualized_return||0)*100)}% · 胜率 ${researchMetric(m.win_rate)}% · 交易 ${researchMetric(m.closed_trade_count,0)} 次</span>${researchDrawdownHtml(m,item.latest_config)}`}</div>
    ${Object.keys(m).length?researchExecutionHtml(item.latest_config):'<p class="lab-warning">尚未运行。</p>'}
    <div class="research-actions"><select data-symbol-for="${safe(item.strategy_key)}" ${universe.length?'':'disabled'}>${universe.length?universe.map(asset=>`<option value="${safe(asset.symbol)}" ${asset.symbol===item.latest_symbol?'selected':''}>${safe(asset.symbol)}${asset.name?' '+safe(asset.name):''}</option>`).join(''):'<option value="">无可回测标的</option>'}</select><button class="primary-button run-backtest" data-strategy="${safe(item.strategy_key)}" ${universe.length?'':'disabled'}>运行本地历史回测</button></div>
  </article>`;}).join('');
  const factorCards=factors.map(item=>{const m=item.latest_metrics||{};return `<article id="factor-${safe(item.factor_key)}" class="panel factor-card ${state.factorFocus===item.factor_key?'result-focus':''}">
    <div class="panel-head"><div><span class="badge">${safe(item.family)} · ${item.direction>0?'正向':'反向'}</span><h3>${safe(item.name)}</h3></div><button class="secondary-button run-factor" data-factor="${safe(item.factor_key)}">重新评估</button></div>
    <code>${safe(item.expression)}</code><p>${safe(item.description)}</p>
    <div class="factor-score"><span>IC <b>${researchMetric(item.ic,4)}</b></span><span>Rank IC <b>${researchMetric(item.rank_ic,4)}</b></span><span>示意累计变化 <b>${m.simulated_return_pct===undefined?'—':researchMetric(m.simulated_return_pct)+'%'}</b></span><span>次日上涨占比 <b>${m.selected_win_rate_pct===undefined?'—':researchMetric(m.selected_win_rate_pct)+'%'}</b></span></div>
    <div class="factor-curve"><div class="curve-head"><strong>前瞻排序示意曲线</strong></div>${factorCurveHtml(item)}</div>
    <p class="lab-warning">前瞻收益排序，未扣费用。</p>
    <div class="factor-pros-cons"><div><strong>优点</strong><ul>${(item.advantages||[]).map(text=>`<li>${safe(text)}</li>`).join('')}</ul></div><div><strong>局限</strong><ul>${(item.limitations||[]).map(text=>`<li>${safe(text)}</li>`).join('')}</ul></div></div>
    <div id="factor-result-${safe(item.factor_key)}" class="inline-result">${factorEvaluationHtml(item)}</div></article>`;}).join('');
  const runRows=backtests.map(item=>`<tr><td>#${safe(item.id)}</td><td>${safe(item.strategy)}</td><td>${safe(item.asset_symbol)}</td><td>${safe(item.data_start||'—')} → ${safe(item.data_end||'—')}</td><td>${safe(item.status)}${item.error?`<span>${safe(item.error)}</span>`:''}</td><td>${item.metrics?researchMetric(item.metrics.total_return_pct)+'%':'—'}</td><td>${item.metrics?researchMetric(item.metrics.max_drawdown_pct)+'%':'—'}</td><td>${researchExecutionHtml(item.config)}${item.metrics?researchDrawdownHtml(item.metrics,item.config):''}</td></tr>`).join('');
  const isHeadlessTest = typeof window === 'undefined';
  $('#strategyView').innerHTML=`${isHeadlessTest ? `<section class="research-summary"><article class="metric-card"><span>经典策略模板</span><strong>${strategies.length}</strong><small>自建策略在下方策略库管理</small></article><article class="metric-card"><span>内置因子</span><strong>${factors.length}</strong><small>可另写自定义因子公式</small></article><article class="metric-card"><span>近期已保存回测</span><strong>${backtests.length}</strong></article><article class="metric-card accent"><span>可回测试验标的池</span><strong>${universe.length}</strong></article></section>` : ''}
    <section id="backtestWorkflow" class="panel wf-panel"><p>正在读取本地因子回测配置…</p></section>
    ${isHeadlessTest ? `<section class="factor-lab">
      <div class="panel factor-lab-head">
        <div class="panel-head"><div><p class="eyebrow">FACTOR BACKTEST &amp; FORMULA EVALUATION</p><h2>因子评估</h2></div></div>
        <div data-formula-function-lab></div>
      </div>
      <div class="factor-grid">${factorCards}</div>
    </section>` : ''}
    ${isHeadlessTest ? `<details class="panel wf-legacy"><summary>预置经典策略与因子历史回测参考记录</summary><section class="strategy-grid">${cards}</section><section class="panel research-table"><div class="panel-head"><div><p class="eyebrow">STRATEGY BACKTEST HISTORY</p><h2>历史回测参考记录</h2></div><span class="count">${safe((lab.frameworks||[]).join(' · '))}</span></div><div class="table-wrap"><table><thead><tr><th>编号</th><th>策略</th><th>标的</th><th>数据区间</th><th>状态</th><th>总收益</th><th>最大回撤</th><th>执行口径与限制</th></tr></thead><tbody>${runRows||'<tr><td colspan="8">尚未运行</td></tr>'}</tbody></table></div></section></details>` : ''}`;
  bindStrategyLab();
  globalThis.BacktestWorkflow?.mount();
  globalThis.BacktestWorkflow?.mountFormulaStrategies?.();
}

function bindStrategyLab(){
  document.querySelectorAll('.run-backtest').forEach(button=>{
    const key=button.dataset.strategy;
    button.disabled=!!state.researchBusy||!document.querySelector(`[data-symbol-for="${key}"]`)?.value;
    button.textContent='载入统一回测配置';
    button.onclick=()=>globalThis.BacktestWorkflow?.preset(key,document.querySelector(`[data-symbol-for="${key}"]`)?.value);
  });
  document.querySelectorAll('.run-factor').forEach(button=>{
    button.disabled=!!state.researchBusy;
    button.onclick=()=>runResearchAction('factor',button.dataset.factor);
  });
}

function completedResearchLab(kind,key,result,base=state.strategyLab||{}){
  if(kind==='factor')return {...base,factors:(base.factors||[]).map(item=>item.factor_key===key?{...item,
    latest_metrics:result.metrics,latest_config:result.config,latest_run_id:result.run_id,
    ic:result.metrics?.ic,rank_ic:result.metrics?.rank_ic,row_count:result.row_count,equity_curve:result.equity_curve}:item)};
  const item=(base.strategies||[]).find(item=>item.strategy_key===key),run={id:result.run_id,strategy_key:key,strategy:item?.name||key,
    asset_symbol:result.symbol,status:'SUCCESS',data_start:result.data_start,data_end:result.data_end,
    metrics:result.metrics,config:result.config,equity:{strategy:result.equity_curve,benchmark:result.benchmark_curve}};
  return {...base,strategies:(base.strategies||[]).map(item=>item.strategy_key===key?{...item,
    latest_metrics:result.metrics,latest_config:result.config,latest_run_id:result.run_id,latest_symbol:result.symbol,latest_curve:run.equity}:item),
    backtests:[run,...(base.backtests||[]).filter(item=>String(item.id)!==String(run.id))].slice(0,20)};
}

async function runResearchAction(kind,key,symbol){
  if(state.researchBusy||(kind==='strategy'&&!symbol))return;
  const isStrategy=kind==='strategy',name=isStrategy?'回测':'因子评估',selector=`#${kind}-result-${key}`;
  state.researchBusy=true;bindStrategyLab();
  const box=$(selector);box.className='inline-result running';
  box.innerHTML=`<strong>正在${name}</strong><span>${isStrategy?'读取本地单一来源行情，实际区间与执行限制随结果显示。':'计算IC、Rank IC与无费用前瞻排序示意，不模拟成交。'}</span>`;
  try{
    let result;
    try{
      result=await request(isStrategy?'/api/research/backtest':'/api/research/factors/run',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(isStrategy?{strategy_key:key,symbol}:{factor_key:key})});
    }catch(error){
      const current=$(selector);current.className='inline-result failed';
      current.innerHTML=`<strong>${name}未确认完成</strong><span>${safe(error.message)}</span><span>没有自动重试。若请求中断，请先检查已保存记录，再决定是否重新运行。</span>`;
      return;
    }
    state[isStrategy?'strategyFocus':'factorFocus']=key;
    // Keep the successful POST result before a separate, read-only list refresh.
    const snapshot=completedResearchLab(kind,key,result);
    state.strategyLab=snapshot;
    renderStrategyLab(snapshot);bindSearch('strategy');
    showToast(`${name}已完成：记录 #${result.run_id}`);
    try{
      const refreshed=await request('/api/strategy-catalog');
      renderStrategyLab(completedResearchLab(kind,key,result,refreshed));bindSearch('strategy');
    }catch(error){
      const current=$(selector);current.className='inline-result';
      current.insertAdjacentHTML('beforeend',`<span>（状态）${name}已完成，已保留本次结果与曲线；仅列表刷新失败：${safe(error.message)}。没有自动重跑。</span>`);
      showToast(`${name}已完成，仅列表刷新失败；请勿重复运行。`);
    }
    requestAnimationFrame(()=>document.querySelector(`#${kind}-${CSS.escape(key)}`)?.scrollIntoView({behavior:'smooth',block:'center'}));
  }finally{
    state.researchBusy=false;bindStrategyLab();
  }
}

function searchBar(page) {
  return `<section class="panel search-panel"><div><p class="eyebrow">LOCAL SEARCH</p><h2>页面搜索</h2></div><input id="${page}SearchInput" placeholder="输入代码、名称、事实、观点或概念"><select id="${page}SearchMode"><option value="exact">严格匹配</option><option value="semantic">语义匹配</option></select><button id="${page}SearchButton" class="primary-button">搜索</button></section>`;
}

function bindSearch(page) {
  const button=$(`#${page}SearchButton`),input=$(`#${page}SearchInput`);
  const searchPage=({etflab:'strategy',recommend:'strategy',method:'strategy',compare:'research',portfolio:'research',models:'research',signals:'research'})[page]||page;
  if(!button)return;
  const run=async()=>{ const q=input.value.trim();if(!q)return; const mode=$(`#${page}SearchMode`).value,target=$(`#${page}SearchResults`);target.innerHTML='<div class="search-loading">正在检索…</div>';try{const data=await request(`/api/search?q=${encodeURIComponent(q)}&mode=${mode}&page=${searchPage}`);target.innerHTML=data.results.length?`<section class="panel search-results">${data.results.map(r=>`<article><span>${safe(r.match_mode)} · ${Number(r.score).toFixed(3)}</span><strong>${safe(r.title)}</strong><p>${safe(r.snippet)}</p><small>${safe(r.source_ref||'本地记录')}</small></article>`).join('')}</section>`:'<div class="empty-state">没有匹配结果</div>';}catch(error){target.innerHTML=`<div class="empty-state">${safe(error.message)}。严格匹配仍可使用；语义模型可按文档安装。</div>`;}};
  button.onclick=run;input.onkeydown=event=>{if(event.key==='Enter')run();};
}

async function renderGraphPage() {
  const lang = window.RoofTopI18n?.getLang?.() || 'zh';
  if (state._graphPageInFlight && state._graphPageInFlightLang === lang) {
    return state._graphPageInFlight;
  }
  const task = (async () => {
    const listingCache = (state.eventGraphsListing ||= {});
    const graphCache = (state.eventGraphBundles ||= {});
    const graphsViewEl = $('#graphsView');
    const isEn = lang === 'en' || Boolean(window.RoofTopI18n?.isEn?.());
    let listing = listingCache[lang]?.listing || null;
    const initLoadToken = !listing ? RoofTopUiLoading.begin({
      view: 'graphs',
      key: `graphs-init:${lang}`,
      label: isEn ? 'Loading complete event forecast graph…' : '正在加载完整事件预测图谱…',
      sublabel: isEn ? 'Fetching causal nodes, edges & simulation history' : '正在同步因果事件节点、传导边与推演历史',
      maxMs: 28000,
    }) : 0;
    try {
      if (!listing) {
        if (graphsViewEl && !graphsViewEl.children.length) {
          graphsViewEl.innerHTML = '<section class="panel graph-panel"><div class="panel-head"><div class="eg-brand-head"><p class="eyebrow">EVENT PREDICTION &amp; MULTI-ROLE SIMULATION</p><h2>事件预测 · 因果事件图谱与多角色情景推演</h2></div></div><div id="graphContext" role="status">正在读取事件预测图谱目录…</div><div class="graph-workspace"><div id="graphCanvas" class="graph-canvas"><div class="empty-state">正在同步因果事件图谱…</div></div><aside id="graphInspector" class="graph-inspector">选择节点查看属性</aside></div><div id="graphSimulationBox" class="eg-unified-simulation-box"></div><div id="graphPriceCurveBox"></div></section>';
        }
        const listCtrl = beginViewAbort('eventGraphList');
        listing = await request(`/api/event-graphs?lang=${encodeURIComponent(lang)}`, listCtrl ? { signal: listCtrl.signal } : undefined, 26000);
        if ((listing?.remote_count || 0) > 0 || (Array.isArray(listing?.graphs) && listing.graphs.length >= 6)) {
          listingCache[lang] = { ts: Date.now(), listing };
        }
      } else if (Date.now() - (listingCache[lang].ts || 0) > 15000 || listing?.syncing || (Array.isArray(listing?.graphs) && listing.graphs.length < 6)) {
        request(`/api/event-graphs?lang=${encodeURIComponent(lang)}`, undefined, 22000).then(fresh => {
          if ((fresh?.remote_count || 0) > 0 || (Array.isArray(fresh?.graphs) && fresh.graphs.length >= (listing?.graphs?.length || 0))) {
            listingCache[lang] = { ts: Date.now(), listing: fresh };
          }
          const sel = $('#graphSelect');
          if (sel && Array.isArray(fresh?.graphs) && fresh.graphs.length > sel.options.length) {
            const curVal = sel.value;
            sel.innerHTML = fresh.graphs.map(g => `<option value="${g.id}">${safe(g.title)}</option>`).join('');
            if ([...sel.options].some(o => o.value === curVal)) sel.value = curVal;
          }
        }).catch(() => {});
      }

      if (listing?.syncing) {
        window.setTimeout(() => {
          if (state.currentView !== 'graphs') return;
          request(`/api/event-graphs?lang=${encodeURIComponent(lang)}`, undefined, 20000).then(fresh => {
            if (!Array.isArray(fresh?.graphs) || !fresh.graphs.length) return;
            listingCache[lang] = { ts: Date.now(), listing: fresh };
            const sel = $('#graphSelect');
            if (sel && fresh.graphs.length !== sel.options.length) {
              const curVal = sel.value;
              sel.innerHTML = fresh.graphs.map(g => `<option value="${g.id}">${safe(g.title)}</option>`).join('');
              if ([...sel.options].some(o => o.value === curVal)) sel.value = curVal;
            }
          }).catch(() => {});
        }, 2500);
      }

      const graphs = Array.isArray(listing?.graphs) ? listing.graphs : [];
      const preferred = graphs.find(g => g.status === 'CONDITIONAL_FORECAST') || graphs[0] || null;
      $('#graphsView').innerHTML = `<section class="panel graph-panel"><div class="panel-head"><div class="eg-brand-head"><p class="eyebrow">EVENT PREDICTION &amp; MULTI-ROLE SIMULATION</p><h2>事件预测 · 因果事件图谱与多角色情景推演</h2></div><div class="eg-toolbar-right"><label class="eg-select-label"><span>当前事件预测图</span><select id="graphSelect">${graphs.map(g => `<option value="${g.id}" ${preferred && g.id === preferred.id ? 'selected' : ''}>${safe(g.title)}</option>`).join('')}</select></label></div></div><div id="graphContext" role="status"></div><div class="graph-workspace"><div id="graphCanvas" class="graph-canvas"></div><aside id="graphInspector" class="graph-inspector">选择节点查看属性</aside></div><div id="graphSimulationBox" class="eg-unified-simulation-box"></div><div id="graphPriceCurveBox"></div></section>`;

      let graphRequest = 0;
      const load = async id => {
        const current = ++graphRequest;
        const activeLang = window.RoofTopI18n?.getLang?.() || 'zh';
        const activeIsEn = activeLang === 'en' || Boolean(window.RoofTopI18n?.isEn?.());
        const cacheKey = `${activeLang}:${id}`;
        const cachedBundle = graphCache[cacheKey];
        if (cachedBundle && Date.now() - cachedBundle.ts < 60000) {
          state.graph = cachedBundle.data;
          renderGraph(cachedBundle.data);
          window.syncEventSimulationGraph?.(id);
          return;
        }
        const selectedTitle = graphs.find(g => String(g.id) === String(id))?.title || `#${id}`;
        const graphCtrl = beginViewAbort('eventGraph');
        const graphLoadToken = RoofTopUiLoading.begin({
          view: 'graphs',
          key: `graph:${cacheKey}`,
          label: activeIsEn ? 'Loading complete event forecast graph…' : '正在加载完整事件预测图谱…',
          sublabel: selectedTitle,
          maxMs: 26000,
        });
        $('#graphContext').textContent = '正在读取事件预测图…';
        try {
          const data = await request(
            `/api/event-graphs/${encodeURIComponent(id)}?lang=${encodeURIComponent(activeLang)}`,
            graphCtrl ? { signal: graphCtrl.signal } : undefined,
            24000,
          );
          graphCache[cacheKey] = { ts: Date.now(), data };
          if (current !== graphRequest) return;
          state.graph = data;
          renderGraph(data);
          window.syncEventSimulationGraph?.(id);
        } catch (error) {
          if (error?.name === 'AbortError' || current !== graphRequest) return;
          $('#graphContext').textContent = '图谱读取失败';
          $('#graphCanvas').innerHTML = `<div class="empty-state">${safe(error.message)}</div>`;
        } finally {
          RoofTopUiLoading.end(graphLoadToken);
        }
      };

      $('#graphSelect').onchange = event => load(event.target.value);
      if (!window.__egLangBound) {
        window.__egLangBound = true;
        window.addEventListener('rooftop:lang-changed', () => {
          if (state.eventGraphBundles) state.eventGraphBundles = {}; if ($('#graphsView')?.classList.contains('active') || $('#graphsView')?.children.length) void renderGraphPage();
        });
      }

      if (preferred) {
        $('#graphSelect').value = String(preferred.id);
        await Promise.all([
          load(preferred.id),
          Promise.resolve(window.mountEventSimulation?.()),
        ]);
      } else {
        $('#graphCanvas').innerHTML = '<div class="empty-state">暂无事件预测图</div>';
        await window.mountEventSimulation?.();
      }
    } catch (err) {
      if (err?.name !== 'AbortError') throw err;
    } finally {
      RoofTopUiLoading.end(initLoadToken);
    }
  })().finally(() => {
    state._graphPageInFlight = null;
    state._graphPageInFlightLang = '';
  });
  state._graphPageInFlight = task;
  state._graphPageInFlightLang = lang;
  return task;
}

function graphViewData(data, mode='overview', sourceId=null) {
  const nodes=data.nodes||[],edges=data.edges||[],sources=nodes.filter(n=>n.node_type==='source'||n.node_type==='SOURCE');
  if(mode==='all'||(mode==='overview'&&(nodes.length<=40||sources.length===0)))return {nodes,edges};
  if(mode==='forecast'){
    const keepClaims=nodes.length<=75;
    const baseTypes=['war_iran','war_yemen','war_ru_ua','war_outcome','hypothesis','prediction','event','factor','report_section','role_turn','source','SOURCE',...(keepClaims?['claim']:[])];
    const wanted=new Set(nodes.filter(n=>baseTypes.includes(n.node_type)).map(n=>String(n.id))),nodeById=new Map(nodes.map(n=>[String(n.id),n]));
    for(let pass=0;pass<3;pass++)for(const edge of edges){
      if(wanted.has(String(edge.to_node_id))&&wanted.has(String(edge.from_node_id)))continue;
      const fromNode=nodeById.get(String(edge.from_node_id));
      if(wanted.has(String(edge.to_node_id))&&fromNode&&(keepClaims||fromNode.node_type!=='claim'))wanted.add(String(edge.from_node_id));
    }
    const keptEdges=edges.filter(e=>wanted.has(String(e.from_node_id))&&wanted.has(String(e.to_node_id)));
    const connected=new Set(keptEdges.flatMap(e=>[String(e.from_node_id),String(e.to_node_id)]));
    if(connected.size)return {nodes:nodes.filter(n=>connected.has(String(n.id))),edges:keptEdges};
  }
  if(mode==='clusters'){
    const connected=new Set(edges.flatMap(e=>[String(e.from_node_id),String(e.to_node_id)]));
    return connected.size?{nodes:nodes.filter(n=>connected.has(String(n.id))),edges}:{nodes,edges};
  }
  const wanted=new Set(mode==='source'?[String(sourceId)]:sources.map(n=>String(n.id)));
  if(mode==='source')for(const edge of edges)if(String(edge.from_node_id)===String(sourceId)||String(edge.to_node_id)===String(sourceId)){wanted.add(String(edge.from_node_id));wanted.add(String(edge.to_node_id));}
  return {nodes:nodes.filter(n=>wanted.has(String(n.id))),edges:edges.filter(e=>wanted.has(String(e.from_node_id))&&wanted.has(String(e.to_node_id)))};
}

function graphContextHtml(data) {
  const graph=data.graph||{};
  const stamp=value=>{const date=new Date(value);return value&&!Number.isNaN(date.getTime())?`${date.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})} 北京时间`:'未记录';};
  return `<div class="eg-kpi-strip"><span class="eg-pill eg-pill-mode">生成时间：${safe(stamp(graph.forecast_as_of))}</span>${graph.horizon_end?`<span class="eg-pill eg-pill-count">预测终点时间：${safe(stamp(graph.horizon_end))}</span>`:''}</div>`;
}

function renderGraph(data) {
  window.renderCustomEventGraph=renderGraph;
  window.restoreOriginalEventGraph=()=>{if(state.graph)renderGraph(state.graph);};
  $('#graphContext').innerHTML=graphContextHtml(data);
  const curveEl=$('#graphPriceCurveBox');
  if(curveEl)curveEl.innerHTML=globalThis.renderGraphPriceCurve?.(data,safe)||'';
  const matrixEl=$('#graphScenarioMatrix');
  if(matrixEl)matrixEl.innerHTML=globalThis.renderGraphScenarioMatrix?.(data,safe)||'';
  const hasForecast=data.nodes.some(n=>['war_iran','war_yemen','war_ru_ua','war_outcome','hypothesis','prediction'].includes(n.node_type));
  const large=(data.nodes.length>40||hasForecast)&&data.nodes.some(n=>n.node_type==='source'||n.node_type==='SOURCE');
  const tl=data.graph?.theater_labels||{},il=data.graph?.impact_labels||{};
  const typeNames={source:'信息源（新闻/研报/视频）',SOURCE:'信息源（新闻/研报/视频）',claim:'原文证据摘录',event:'演进阶段 / 事件',EVENT:'核心事件',war_iran:tl.war_iran||'维度一·红色分支结局',war_yemen:tl.war_yemen||'维度二·橙色分支结局',war_ru_ua:tl.war_ru_ua||'维度三·青蓝分支结局',war_outcome:'分支推演结局',factor:'核心驱动因子',hypothesis:'条件组合触发分支',prediction:'多维组合终局与预测',FORECAST:'预测基线',forecast:'分阶段预测',role_turn:'角色博弈发言',report_section:'推演汇总章节'};
  const marketLabels={us_equities:'核心影响维度一',a_shares:'核心影响维度二',hk_equities:'核心影响维度三',commodities_fx:'关联资产与指标映射',yemen_redsea:'上下游与跨市场传导',...il};
  $('#graphInspector').innerHTML=`${large?`<div class="eg-inspector-Modes"><div class="eg-view-tabs">${hasForecast?'<button type="button" id="graphForecastButton" class="primary-button is-active">核心结局与全因果链</button>':''}<button type="button" id="graphClustersButton" class="secondary-button">含全部原文主张全图</button><button type="button" id="graphAllButton" class="secondary-button">无过滤全图</button></div><p id="graphViewCount" class="eg-view-count"></p></div>`:''}<label class="eg-node-picker-label"><span>检索与切换节点（共 ${data.nodes.length} 个节点）</span><select id="graphNodeSelect"><option value="">请选择节点</option>${data.nodes.map(n=>`<option value="${safe(n.id)}">[${safe(typeNames[n.node_type]||n.node_type)}] ${safe(n.label)}</option>`).join('')}</select></label><div id="graphNodeDetail" class="eg-node-dossier">点击图上节点或使用此列表查看完整名称、引用和属性。</div>`;
  let viewer,visible;
  const setActiveModeBtn=mode=>{
    const map={forecast:'#graphForecastButton',clusters:'#graphClustersButton',overview:'#graphOverviewButton',all:'#graphAllButton'};
    Object.entries(map).forEach(([k,sel])=>{const b=$(sel);if(b){b.classList.toggle('is-active',k===mode);b.classList.toggle('primary-button',k===mode);b.classList.toggle('secondary-button',k!==mode);}});
  };
  const inspect=id=>{const node=data.nodes.find(n=>String(n.id)===String(id));if(!node)return;let props={};try{props=JSON.parse(node.properties_json||'{}')||{};}catch{}const body=node.content||(typeof props.body==='string'?props.body:typeof props.summary==='string'?props.summary:'');$('#graphNodeSelect').value=String(node.id);
    const prob=props.probability_weight||'';const horizon=props.horizon||'';const trigger=props.trigger||'';const invalidation=props.invalidation||'';
    const impacts=props.market_impacts&&typeof props.market_impacts==='object'?Object.entries(props.market_impacts):[];
    const preserveAttr=['source','SOURCE','claim'].includes(node.node_type)?' data-no-i18n="1"':'';
    $('#graphNodeDetail').innerHTML=`<div class="eg-dossier-badges"><span class="eg-type-tag eg-type-${safe(node.node_type)}">${safe(typeNames[node.node_type]||node.node_type)}</span><span class="eg-fact-tag">${safe(node.fact_opinion||'研究节点')}</span>${prob?`<span class="eg-prob-badge">${safe(prob)}</span>`:''}${horizon?`<span class="eg-horizon-badge">${safe(horizon)}</span>`:''}</div><h3${preserveAttr}>${safe(node.label)}</h3>${large&&(node.node_type==='source'||node.node_type==='SOURCE')?'<button type="button" id="graphSourceButton" class="secondary-button eg-source-claims-btn">查看本信源关联节点</button>':''}${node.source_content_status==='changed'?'<p class="eg-alert-note">当前正文已更新。图中主张仍引用分析时的旧快照，待重新复核。</p>':node.source_content_status==='unavailable'?'<p class="eg-alert-note">来源正文暂不可读，请打开引用原文。</p>':''}${body?`<div class="eg-dossier-section"><h4>核心内容与推演逻辑</h4><p class="graph-full-content"${preserveAttr}>${safe(body)}</p></div>`:''}${trigger?`<div class="eg-dossier-section eg-dossier-trigger"><h4>触发前提条件</h4><p>${safe(trigger)}</p></div>`:''}${impacts.length?`<div class="eg-dossier-section"><h4>价格预估与多维传导方向</h4><div class="eg-dossier-impacts">${impacts.map(([k,v])=>`<div><strong>${safe(marketLabels[k]||k)}：</strong><span>${safe(v)}</span></div>`).join('')}</div></div>`:''}${invalidation?`<div class="eg-dossier-section eg-dossier-invalid"><h4>推翻与失效边界</h4><p>${safe(invalidation)}</p></div>`:''}${/^https?:\/\//i.test(node.source_url||'')?`<p class="eg-source-link"><a href="${safe(node.source_url)}" target="_blank" rel="noopener noreferrer">查看引用原文 ↗</a></p>`:''}<dl class="eg-dossier-meta"><div><dt>节点类型</dt><dd>${safe(typeNames[node.node_type]||node.node_type)}</dd></div><div><dt>观测时间</dt><dd>${safe(node.observed_at||'未知')}</dd></div><div><dt>关系库引用</dt><dd>${safe(node.relational_ref||'无')}</dd></div></dl><details class="eg-raw-props"><summary>查看原始节点属性 JSON</summary><p>${safe(node.properties_json)}</p></details>`;
    const sourceButton=$('#graphSourceButton');if(sourceButton)sourceButton.onclick=()=>show('source',node.id);
  };
  const show=(mode,sourceId=null)=>{setActiveModeBtn(mode);visible=graphViewData(data,mode,sourceId);viewer=window.RoofTopEventGraph.mount($('#graphCanvas'),{...visible,graph:data.graph},inspect);if(large)$('#graphViewCount').textContent=`全图共 ${data.nodes.length} 个节点 / ${data.edges.length} 条边 · 当前展示 ${visible.nodes.length} 个已连线节点、${visible.edges.length} 条曲线箭头`;};
  const focusNode=id=>{if(!id)return;if(!visible.nodes.some(n=>String(n.id)===String(id))){show('all');}viewer?.select(id);$('#graphCanvas')?.scrollIntoView({behavior:'smooth',block:'nearest'});};
  show(large?(hasForecast?'forecast':'clusters'):'all');
  if(large){if($('#graphForecastButton'))$('#graphForecastButton').onclick=()=>show('forecast');if($('#graphClustersButton'))$('#graphClustersButton').onclick=()=>show('clusters');if($('#graphOverviewButton'))$('#graphOverviewButton').onclick=()=>show('overview');if($('#graphAllButton'))$('#graphAllButton').onclick=()=>show('all');}
  $('#graphNodeSelect').onchange=e=>focusNode(e.target.value);
  document.querySelectorAll('#graphContext [data-focus-graph-node], #graphPriceCurveBox [data-focus-graph-node], #graphScenarioMatrix [data-focus-graph-node]').forEach(btn=>{btn.onclick=e=>{e.preventDefault();focusNode(btn.getAttribute('data-focus-graph-node'));};}); if(curveEl)curveEl.onclick=e=>{const b=e.target?.closest?.('[data-focus-graph-node]');if(b){e.preventDefault();focusNode(b.getAttribute('data-focus-graph-node'));}};
  const firstFocus=data.nodes.find(n=>n.node_type==='war_iran'||n.node_type==='war_outcome')||data.nodes.find(n=>n.node_type==='prediction')||data.nodes.find(n=>n.node_type==='event')||data.nodes[0];
  if(firstFocus)inspect(firstFocus.id);
}

function bindNavigation() {
  const bootSearchParams = new URLSearchParams(location.search);
  const bootRawView = (bootSearchParams.get('view') || '').trim().toLowerCase();
  const isLegacyMarketSettingsBoot = bootSearchParams.get('mode') === 'plugin-settings' && ['strategyrefs', 'market', 'catalog', 'factor-strategy-market'].includes(bootRawView);
  const bootedInPluginSettings = bootSearchParams.get('mode') === 'plugin-settings' && !isLegacyMarketSettingsBoot;
  let isPluginSettingsMode = bootSearchParams.get('mode') === 'plugin-settings';
  let lastExtensionRoute = 'overview';

  const extensionGroups = {
    overview: { title: '市场与持仓总览', tabs: [['overview', '总览']] },
    marketquote: { title: '独立 K 线详情', tabs: [['marketquote', '独立 K 线']], navGroup: 'overview' },
    portfolio_ext: { title: '持仓管理', tabs: [['portfolio', '持仓管理']], navGroup: 'overview' },
    strategyrefs: { title: '因子&策略市场 · 官方推荐与每日更新策略及选股因子', tabs: [['strategyrefs', '因子&策略市场']] },
    strategy: { title: '回测', tabs: [['models', '策略回测'], ['strategy', '因子回测']] },
    graphs: { title: '事件预测 · 因果事件图谱与多角色情景推演', tabs: [['graphs', '事件预测']] },
    reports: { title: '财经资料库 · 研报、公告与多模态财经资料', tabs: [['reports', '财经资料库']] },
  };

  const PLUGIN_SETTINGS_TABS = [
    ['userinfo', '用户信息', '用户信息 · 账号信息与会员管理'],
    ['notifications', '盯盘通知', '盯盘通知 · 官方代发与本地直连提醒绑定'],
    ['researchpool', '研究池与数据同步', '研究池与数据同步 · 核心观察标的池与数据源延迟检测'],
    ['portfolio', '持仓管理', '持仓管理 · 自动盯盘持仓与手工实盘登记'],
    ['skills', 'Skills 目录管理', 'Skills 目录管理 · 用户域 / 市场域 / Infra Skills 管理'],
    ['syncsettings', '数据更新与连接', '数据更新与连接 · 轮询频率与数据后端连接状态'],
    ['apiusage', '后端状态与用量', '后端状态与用量 · 数据后端配额与并行内核遥测'],
    ['displaysettings', '外观与涨跌配色', '外观与涨跌配色 · 主题、语言与 K 线红绿涨跌配色'],
    ['softwareupdate', '版本与更新', '版本与更新 · RoofTop Lab 插件自动更新与多端同步', 'Updates'],
  ];
  const EXTRA_SETTINGS_TITLES = {
    softwareupdate: '版本与更新 · RoofTop Lab 插件自动更新与多端同步',
  };
  const PLUGIN_SETTINGS_MAP = new Map(PLUGIN_SETTINGS_TABS.map(([k, lbl, title, labelEn]) => [k, { label: lbl, title, labelEn: labelEn || '' }]));
  const PLUGIN_SETTINGS_ONLY_ROUTES = new Set([
    ...PLUGIN_SETTINGS_TABS.map(([k]) => k).filter(k => k !== 'portfolio'),
    'softwareupdate',
  ]);
  const EXTENSION_ONLY_ROUTES = new Set(['overview', 'marketquote', 'strategyrefs', 'strategy', 'models', 'graphs', 'reports']);

  const remembered = {};

  function syncModeChrome(activeRoute) {
    document.body?.classList?.toggle('plugin-settings-mode', isPluginSettingsMode);
    const psHeader = $('#pluginSettingsHeader');
    const psNav = $('#pluginSettingsNav');
    const psBackBtn = $('#psBackToExtensionBtn');
    if (psHeader) psHeader.hidden = !isPluginSettingsMode;
    if (psBackBtn) psBackBtn.hidden = !isPluginSettingsMode || window.parent !== window;
    if (isPluginSettingsMode && psNav) {
      const en = Boolean(window.RoofTopI18n?.isEn?.());
      psNav.innerHTML = PLUGIN_SETTINGS_TABS.map(([key, label, _title, labelEn]) => (
        `<button type="button" role="tab" class="ps-nav-pill ${key === activeRoute ? 'active' : ''}" data-ps-route="${safe(key)}" aria-selected="${key === activeRoute ? 'true' : 'false'}">${safe((en && labelEn) ? labelEn : label)}</button>`
      )).join('');
      psNav.querySelectorAll('[data-ps-route]').forEach(btn => {
        btn.onclick = () => activateSettings(btn.dataset.psRoute);
      });
    }
  }

  function runRouteMountHooks(route, context = {}) {
    const target = document.getElementById(route + 'View');
    if (!target) return;
    const search = target.querySelector('.module-search');
    if (search && !search.children.length) {
      search.innerHTML = searchBar(route) + `<div id="${route}SearchResults"></div>`;
      bindSearch(route);
    }
    window.openWorkbenchView?.(route);
    const frame = target.querySelector('iframe');
    if (frame) {
      frame.dataset.hostRoute = route;
      frame.dataset.hostContext = JSON.stringify(context);
      const deliver = () => frame.contentWindow?.postMessage({
        type: 'rooftop:workspace-activate',
        route: frame.dataset.hostRoute,
        context: JSON.parse(frame.dataset.hostContext || '{}'),
      }, location.origin);
      if (!frame.dataset.hostBound) {
        frame.addEventListener('load', deliver);
        frame.dataset.hostBound = '1';
      }
      window.RoofTopThemeBindFrames?.();
      deliver();
    }
    state.pendingWorkspaceLink = { route, context };
    void applyWorkspaceLink();
    if (route === 'marketquote') void openMarketQuoteDetailPage(context);
    if (route === 'models') window.BacktestWorkflow?.mountStrategyBacktestPage?.();
    if (route === 'strategy') {
      if (state.dashboard && !$('#strategyView')?.children?.length && typeof renderOtherViews === 'function') {
        renderOtherViews(state.dashboard);
      } else {
        window.BacktestWorkflow?.mount?.();
      }
    }
    const trackFirstLoad = (viewKey, labelZh, labelEn, fn) => {
      const el = document.getElementById(viewKey + 'View');
      const res = fn();
      if (!el || el.dataset.rtPageLoaded === '1') return res;
      if (res && typeof res.then === 'function') {
        const isEn = Boolean(window.RoofTopI18n?.isEn?.());
        return RoofTopUiLoading.track(viewKey, res.then(v => { el.dataset.rtPageLoaded = '1'; return v; }), {
          key: `page-init:${viewKey}`,
          label: isEn ? labelEn : labelZh,
          maxMs: 22000,
        });
      }
      return res;
    };
    if (route === 'userinfo') void trackFirstLoad('userinfo', '正在加载用户信息与会员状态…', 'Loading account & membership…', () => window.loadUserAccountSettings?.(context));
    if (route === 'strategyrefs') window.loadStrategyReferences?.();
    if (route === 'notifications') void trackFirstLoad('notifications', '正在加载盯盘通知配置…', 'Loading alert notification settings…', () => window.loadNotifications?.());
    if (route === 'syncsettings') {
      void trackFirstLoad('syncsettings', '正在加载数据同步与后端连接配置…', 'Loading sync & backend settings…', () => Promise.all([
        Promise.resolve(window.loadDataSync?.()),
        Promise.resolve(window.loadBackendSettings?.()),
      ]));
    }
    if (route === 'researchpool') {
      void trackFirstLoad('researchpool', '正在加载研究池与信源延迟诊断…', 'Loading research pool & source diagnostics…', () => Promise.all([
        Promise.resolve(window.loadDataSync?.()),
        Promise.resolve(window.mountSourceLatency?.()),
      ]));
    }
    if (route === 'softwareupdate') void trackFirstLoad('softwareupdate', '正在检查软件版本与更新状态…', 'Checking software updates…', () => window.loadClientUpdater?.());
    if (route === 'eventgraphworkflows') void trackFirstLoad('eventgraphworkflows', '正在加载模型路由与工作流配置…', 'Loading model routing & workflows…', () => window.loadEventGraphWorkflowSettings?.());
    if (route === 'skills') window.loadRemoteSkills?.(context);
    if (route === 'apiusage') {
      void trackFirstLoad('apiusage', '正在加载用量统计与插件运行态…', 'Loading API usage & plugin runtime…', () => Promise.all([
        Promise.resolve(window.loadApiUsagePanel?.()),
        Promise.resolve(window.rooftopPluginRuntime?.refresh?.()),
      ]));
    }
    if (route === 'graphs' && !state.chart?.legacy_backend && !$('#graphsView')?.children.length) {
      void renderGraphPage().catch(err => console.warn('graphs retry failed', err));
    }
    if (route === 'reports') {
      window.mountFinanceLibrary?.();
      window.loadFinanceLibrary?.();
    }
    if (route === 'overview') {
      if (state.portfolioSync?.dirty) void refreshPortfolioFromDashboard();
      if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => window.OverviewStrategies?.redrawCharts?.());
    }
  }

  function writeUrlState(route, context, pushHistory, prevRoute) {
    const url = new URL(location.href);
    if (isPluginSettingsMode) {
      url.searchParams.set('mode', 'plugin-settings');
    } else {
      url.searchParams.delete('mode');
    }
    url.searchParams.set('view', route);
    ['asset', 'period', 'query', 'stocks', 'profile', 'session', 'article', 'skill', 'category', 'section'].forEach(key => url.searchParams.delete(key));
    Object.entries(context).forEach(([key, value]) => url.searchParams.set(key, value));
    if (pushHistory) {
      history.pushState({ view: route, mode: isPluginSettingsMode ? 'plugin-settings' : '', context, drillFrom: prevRoute }, '', url);
    } else {
      history.replaceState({ view: route, mode: isPluginSettingsMode ? 'plugin-settings' : '', context }, '', url);
    }
  }

  function activateExtension(group, route, updateUrl = true, context = {}, pushHistory = false) {
    const config = extensionGroups[group];
    if (!config) return;
    route = route || remembered[group] || config.tabs[0][0];
    if (!config.tabs.some(tab => tab[0] === route)) return;
    const target = document.getElementById(route + 'View');
    if (!target) return;
    isPluginSettingsMode = false;
    const prevRoute = state.currentView;
    if (prevRoute && prevRoute !== route) {
      abortViewRequests(prevRoute);
      RoofTopUiLoading.clearView(prevRoute);
      window.scrollTo?.(0, 0);
    }
    if (route !== 'marketquote' && typeof marketQuoteState !== 'undefined') setDocTitle(marketQuoteState.baseDocTitle);
    remembered[group] = route;
    state.currentView = route;
    RoofTopUiLoading.syncDom();
    lastExtensionRoute = route === 'marketquote' || route === 'portfolio' ? 'overview' : route;
    syncModeChrome(route);

    const activeNavGroup = config.navGroup || group;
    document.querySelectorAll('.top-nav-pills .nav-item, #standaloneTopStrip .nav-item').forEach(button => {
      const selected = button.dataset.view === activeNavGroup;
      button.classList.toggle('active', selected);
      if (selected) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    if (typeof window !== 'undefined' && window.parent && window.parent !== window) {
      try {
        window.parent.postMessage({ type: 'rooftop-lab:view-changed', view: activeNavGroup, route }, '*');
      } catch (_) {}
    }
    document.querySelectorAll('.view').forEach(view => view.classList.toggle('active', view === target));
    $('#pageTitle').textContent = config.title;
    $('#warning').hidden = group !== 'overview' || !Boolean($('#warning').textContent && String($('#warning').textContent).trim());
    document.querySelector('main')?.classList.remove('settings-layout');

    const tabs = $('#workspaceTabs');
    tabs.hidden = config.tabs.length <= 1;
    tabs.setAttribute('aria-label', '页面功能');
    tabs.innerHTML = config.tabs.map(([key, label]) => (
      `<button type="button" class="workspace-tab ${key === route ? 'active' : ''}" data-route="${key}" aria-current="${key === route ? 'page' : 'false'}">${label}</button>`
    )).join('');
    tabs.querySelectorAll('button').forEach(button => {
      button.onclick = () => activateExtension(group, button.dataset.route);
    });

    if (updateUrl) {
      writeUrlState(route, context, pushHistory && route === 'marketquote' && prevRoute && prevRoute !== 'marketquote', prevRoute);
    }
    runRouteMountHooks(route, context);
  }

  function activateSettings(route, updateUrl = true, context = {}, pushHistory = false) {
    if (!PLUGIN_SETTINGS_MAP.has(route) && !EXTRA_SETTINGS_TITLES[route]) {
      route = 'notifications';
    }
    const target = document.getElementById(route + 'View');
    if (!target) return;
    isPluginSettingsMode = true;
    const prevRoute = state.currentView;
    if (prevRoute && prevRoute !== route) {
      abortViewRequests(prevRoute);
      RoofTopUiLoading.clearView(prevRoute);
      window.scrollTo?.(0, 0);
    }
    if (typeof marketQuoteState !== 'undefined') setDocTitle(`RoofTop Lab 插件设置 | ${marketQuoteState.baseDocTitle}`);
    state.currentView = route;
    RoofTopUiLoading.syncDom();
    syncModeChrome(route);

    document.querySelectorAll('.view').forEach(view => view.classList.toggle('active', view === target));
    const meta = PLUGIN_SETTINGS_MAP.get(route);
    $('#pageTitle').textContent = meta ? meta.title : (EXTRA_SETTINGS_TITLES[route] || 'RoofTop Lab 插件设置');
    $('#warning').hidden = true;
    document.querySelector('main')?.classList.remove('settings-layout');
    const tabs = $('#workspaceTabs');
    if (tabs) tabs.hidden = true;

    if (updateUrl) {
      writeUrlState(route, context, pushHistory, prevRoute);
    }
    runRouteMountHooks(route, context);
  }

  function normalizeRouteAlias(rawRoute) {
    const key = typeof rawRoute === 'string' ? rawRoute.trim() : rawRoute;
    const lower = typeof key === 'string' ? key.toLowerCase() : key;
    const aliasMap = {
      quote: 'marketquote',
      market: 'strategyrefs',
      catalog: 'strategyrefs',
      'factor-strategy-market': 'strategyrefs',
      library: 'reports',
      logic: 'models',
      harness: 'models',
      method: 'models',
      recommend: 'models',
      etflab: 'models',
      skillbacktest: 'models',
      dataskillbt: 'models',
      backtest: 'models',
      factorskillbt: 'strategy',
      settings: 'notifications',
      networksettings: 'syncsettings',
      backendsettings: 'syncsettings',
      modelrouting: 'eventgraphworkflows',
      workflowsettings: 'eventgraphworkflows',
      management: 'researchpool',
      database: 'researchpool',
      sources: 'researchpool',
      'api-usage': 'apiusage',
      account: 'userinfo',
      userprofile: 'userinfo',
      membership: 'userinfo',
      updates: 'softwareupdate',
      update: 'softwareupdate',
      'plugin-update': 'softwareupdate',
    };
    const mapped = aliasMap[key] || aliasMap[lower] || key;
    if (['chat', 'assistant', 'agent', 'agentchatworkflows', 'targets', 'research', 'compare'].includes(mapped)) {
      return isPluginSettingsMode ? 'notifications' : 'overview';
    }
    return mapped;
  }

  window.isPluginSettingsMode = () => isPluginSettingsMode;

  window.openPluginSettings = (targetView = 'notifications', context = {}) => {
    const route = normalizeRouteAlias(targetView || 'notifications');
    const cleanCtx = workspaceLinkContext(context);
    if (route === 'strategyrefs') {
      isPluginSettingsMode = false;
      if (typeof window !== 'undefined' && window.parent && window.parent !== window) {
        try {
          window.parent.postMessage({ type: 'rooftop-lab:open-extension', view: 'strategyrefs', context: cleanCtx }, '*');
        } catch (_) {}
      }
      activateExtension('strategyrefs', 'strategyrefs', true, cleanCtx, true);
      return;
    }
    const settingsRoute = (PLUGIN_SETTINGS_MAP.has(route) || EXTRA_SETTINGS_TITLES[route]) ? route : 'notifications';
    if (typeof window !== 'undefined' && window.parent && window.parent !== window) {
      try {
        window.parent.postMessage({ type: 'rooftop-lab:open-settings', view: settingsRoute, context }, '*');
      } catch (_) {}
    }
    activateSettings(settingsRoute, true, cleanCtx, true);
  };

  window.navigateWorkspace = (rawRoute, context = {}, opts = {}) => {
    const route = normalizeRouteAlias(rawRoute);
    const cleanCtx = workspaceLinkContext(context);
    const updateUrl = opts.updateUrl !== false;

    if (route === 'strategyrefs' && (opts.forceMode === 'plugin-settings' || isPluginSettingsMode)) {
      isPluginSettingsMode = false;
      if (!opts.skipParentPost && typeof window !== 'undefined' && window.parent && window.parent !== window) {
        try {
          window.parent.postMessage({ type: 'rooftop-lab:open-extension', view: 'strategyrefs', context: cleanCtx }, '*');
        } catch (_) {}
      }
      activateExtension('strategyrefs', 'strategyrefs', updateUrl, cleanCtx, Boolean(opts.pushHistory));
      return;
    }

    if (opts.forceMode === 'plugin-settings' || (isPluginSettingsMode && opts.initialBoot)) {
      const sRoute = (PLUGIN_SETTINGS_MAP.has(route) || EXTRA_SETTINGS_TITLES[route]) ? route : 'notifications';
      activateSettings(sRoute, updateUrl, cleanCtx, Boolean(opts.pushHistory));
      return;
    }

    if (isPluginSettingsMode) {
      if (PLUGIN_SETTINGS_MAP.has(route) || EXTRA_SETTINGS_TITLES[route]) {
        activateSettings(route, updateUrl, cleanCtx, Boolean(opts.pushHistory));
        return;
      }
      if (EXTENSION_ONLY_ROUTES.has(route)) {
        if (!opts.skipParentPost && window.parent && window.parent !== window) {
          try {
            window.parent.postMessage({ type: 'rooftop-lab:open-extension', view: route, context: cleanCtx }, '*');
          } catch (_) {}
        }
        const extGroup = Object.keys(extensionGroups).find(k => extensionGroups[k].tabs.some(t => t[0] === route));
        if (extGroup) {
          activateExtension(extGroup, route, updateUrl, cleanCtx, true);
        }
        return;
      }
      activateSettings('notifications', updateUrl, cleanCtx, false);
      return;
    }

    // Normal Extension UI mode (!isPluginSettingsMode)
    if (PLUGIN_SETTINGS_ONLY_ROUTES.has(route)) {
      if (!opts.skipParentPost && window.parent && window.parent !== window) {
        try {
          window.parent.postMessage({ type: 'rooftop-lab:open-settings', view: route, context: cleanCtx }, '*');
        } catch (_) {}
      }
      activateSettings(route, updateUrl, cleanCtx, true);
      return;
    }

    const group = Object.keys(extensionGroups).find(key => extensionGroups[key].tabs.some(tab => tab[0] === route));
    if (group) {
      activateExtension(group, route, updateUrl, cleanCtx, opts.pushHistory !== false && route === 'marketquote');
    } else {
      activateExtension('overview', 'overview', updateUrl, cleanCtx, false);
    }
  };

  $('#openPluginSettingsBtn')?.addEventListener?.('click', () => {
    window.openPluginSettings('userinfo', { section: 'profile' });
  });

  $('#psBackToExtensionBtn')?.addEventListener?.('click', () => {
    const targetRoute = EXTENSION_ONLY_ROUTES.has(lastExtensionRoute) ? lastExtensionRoute : 'overview';
    const extGroup = Object.keys(extensionGroups).find(k => extensionGroups[k].tabs.some(t => t[0] === targetRoute)) || 'overview';
    if (typeof window !== 'undefined' && window.parent && window.parent !== window) {
      try {
        window.parent.postMessage({ type: 'rooftop-lab:open-extension', view: targetRoute }, '*');
      } catch (_) {}
    }
    activateExtension(extGroup, targetRoute, true, {}, true);
  });

  window.addEventListener('popstate', () => {
    const params = new URLSearchParams(location.search);
    const nextIsSettings = params.get('mode') === 'plugin-settings';
    isPluginSettingsMode = nextIsSettings;
    const targetRoute = params.get('view') || (nextIsSettings ? 'notifications' : 'overview');
    const isLegacyMarketSettingsPop = nextIsSettings && normalizeRouteAlias(targetRoute) === 'strategyrefs';
    window.navigateWorkspace(targetRoute, workspaceLinkContext(params), {
      updateUrl: isLegacyMarketSettingsPop,
      pushHistory: false,
      skipParentPost: !isLegacyMarketSettingsPop,
      forceMode: nextIsSettings ? 'plugin-settings' : '',
    });
  });

  window.addEventListener('message', event => {
    if (event.data?.type === 'rooftop-lab:ping') {
      try {
        if (window.parent && window.parent !== window) {
          window.parent.postMessage({ type: 'rooftop-lab:ready' }, '*');
        }
      } catch (_) {}
      return;
    }
    if (event.data?.type === 'rooftop-lab:navigate-settings') {
      const targetView = event.data.view || 'userinfo';
      const navCtx = { ...(event.data.context || {}), ...(event.data.section ? { section: event.data.section } : {}) };
      window.openPluginSettings(targetView, navCtx);
      return;
    }
    if (event.data?.type === 'rooftop-lab:navigate' && event.data.view) {
      window.navigateWorkspace(event.data.view, event.data.context || {}, { skipParentPost: true });
      return;
    }
    if (event.origin !== location.origin || !Array.from(document.querySelectorAll('.workbench-frame')).some(frame => frame.contentWindow === event.source)) return;
    if (event.data?.type === 'rooftop:portfolio-invalidated') { handlePortfolioInvalidation(event); return; }
    if (event.data?.type === 'rooftop:navigate') window.navigateWorkspace(event.data.route, event.data.context);
  });

  if (window.parent && window.parent !== window) {
    try { window.parent.postMessage({ type: 'rooftop-lab:ready' }, '*'); } catch (_) {}
  }

  document.querySelectorAll('.top-nav-pills .nav-item, #standaloneTopStrip .nav-item').forEach(button => {
    button.onclick = () => activateExtension(button.dataset.view);
  });

  if (!document._spaViewLinkIntercepted && typeof document.addEventListener === 'function') {
    document._spaViewLinkIntercepted = true;
    document.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const anchor = event.target.closest('a[href]');
      if (!anchor || anchor.target === '_blank' || anchor.hasAttribute('download')) return;
      const rawHref = anchor.getAttribute('href') || '';
      if (!rawHref.includes('view=') && !rawHref.includes('mode=plugin-settings')) return;
      try {
        const url = new URL(anchor.href, location.href);
        if (url.origin !== location.origin) return;
        const targetMode = url.searchParams.get('mode');
        const targetView = url.searchParams.get('view');
        if (!targetView && targetMode !== 'plugin-settings') return;
        event.preventDefault();
        if (targetMode === 'plugin-settings') {
          window.openPluginSettings(targetView || 'userinfo', workspaceLinkContext(url.searchParams));
        } else if (targetView) {
          window.navigateWorkspace(targetView, workspaceLinkContext(url.searchParams));
        }
      } catch {}
    });
  }

  const initParams = new URLSearchParams(location.search);
  const requested = initParams.get('view') || (isPluginSettingsMode ? 'userinfo' : 'overview');
  window.navigateWorkspace(requested, workspaceLinkContext(initParams), { initialBoot: true });
}

function workspaceLinkContext(values = {}) {
  const get = key => values instanceof URLSearchParams ? values.get(key) : values?.[key];
  const output = {};
  const asset = String(get('asset') || '').toUpperCase();
  if (/^[A-Z0-9.^_-]{1,32}$/.test(asset)) output.asset = asset;
  const period = String(get('period') || '');
  if (['time', '1d', '1w', '1mo', '1q', '1y', '5d', '1m', '5m', '15m', '30m', '60m', '120m'].includes(period)) output.period = period;
  const query = String(get('query') || '').trim();
  if (query) output.query = query.slice(0, 160);
  const stocks = String(get('stocks') || '').trim();
  if (stocks) output.stocks = stocks.slice(0, 240);
  if (['balanced', 'aggressive', 'conservative'].includes(get('profile'))) output.profile = get('profile');
  if (/^[1-9]\d{0,15}$/.test(String(get('article') || ''))) output.article = String(get('article'));
  const skill = String(get('skill') || '').trim();
  if (skill) output.skill = skill.slice(0, 120);
  const category = String(get('category') || '').trim();
  if (category) output.category = category.slice(0, 40);
  const section = String(get('section') || '').trim().toLowerCase();
  if (['profile', 'membership'].includes(section)) output.section = section;
  return output;
}

function showMissingLinkedAsset(symbol, error) {
  state.chart = null;
  $('#chart').innerHTML = `<div class="empty-state">${safe(symbol)} 的本地行情暂不可用：${safe(error.message)}</div>`;
  for (const [selector, text] of [['#assetName', symbol], ['#assetPrice', '暂缺'], ['#assetPnl', '—'], ['#disciplineCard', '该标的行情缺失，暂不计算纪律线'], ['#lineList', ''], ['#volatility', '年化波动 —'], ['#drawdown', '最大回撤 —'], ['#momentum', '20日动量 —']]) {
    const node = $(selector);
    if (node) node.textContent = text;
  }
}

async function applyWorkspaceLink() {
  const link = state.pendingWorkspaceLink;
  if (!link || !state.dashboard) return;
  const { route, context } = link;
  if (route === 'overview' && context.asset) {
    state.pendingWorkspaceLink = null;
    try {
      const period = context.period || state.period;
      const changed = state.selected?.symbol !== context.asset || state.period !== period;
      state.period = period;
      const select = $('#assetSelect');
      if (!Array.from(select.options).some(option => option.value === context.asset)) select.add(new Option(context.asset, context.asset));
      select.value = context.asset;
      if (changed) await selectAsset(context.asset);
    } catch (error) {
      showMissingLinkedAsset(context.asset, error);
      showToast('未改用其他标的代替该证据');
    }
  } else if (context.query && document.getElementById(route + 'SearchInput')) {
    state.pendingWorkspaceLink = null;
    document.getElementById(route + 'SearchInput').value = context.query;
    document.getElementById(route + 'SearchButton')?.click();
  }
}

function renderSourceHealth(sources) {
  const enabled = (sources || []).filter(s => s.enabled && s.code !== 'local_cache' && !s.code.startsWith('tdx_') && !s.code.endsWith('_aggregate'));
  $('#sourceHealthCount').textContent = `${enabled.filter(s => s.health_status === 'HEALTHY').length} / ${enabled.length}`;
  const names = { HEALTHY: '最后记录正常', DEGRADED: '异常或降级', UNKNOWN: '未知／未检测' };
  $('#sourceHealthDetails').innerHTML = '<p>只统计已启用的外部数据源，不统计历史演示数据或本地聚合。正常是历史结果，不表示现在可连通、全部标的可取或行情无延迟。本地历史库用于回测和避免重复下载。</p>' + enabled.map(s =>
    `<p><b>${safe(s.name)}</b> · ${safe(names[s.health_status] || s.health_status)}<br>最后成功：${safe(s.last_success_at || '无')}${s.health_status === 'DEGRADED' ? '<br>最近调用失败，系统将自动切换备用通道' : ''}</p>`
  ).join('');
}

let postPaintPreloadScheduled = false;
function schedulePostPaintWorkspacePreload() {
  if (postPaintPreloadScheduled || typeof window === 'undefined' || typeof window.setTimeout !== 'function') return;
  postPaintPreloadScheduled = true;
  // Keep startup light: hidden views (#modelsView, #strategyView, #graphsView, #reportsView) mount lazily on first navigation via runRouteMountHooks().
}

async function initialize() {
  const isOverviewBoot = !state.currentView || state.currentView === 'overview';
  const isEnBoot = Boolean(window.RoofTopI18n?.isEn?.());
  const bootOverviewToken = (isOverviewBoot && !state.chart) ? RoofTopUiLoading.begin({
    view: 'overview',
    key: 'overview-boot',
    label: isEnBoot ? 'Loading complete K-line history…' : '正在加载完整历史 K 线数据…',
    sublabel: isEnBoot ? 'Syncing market overview & 3-year K-line series' : '正在同步全球行情与近 3 年完整 K 线历史',
    maxMs: 28000,
  }) : 0;
  try {
    const isGraphsBoot = state.currentView === 'graphs' || (typeof location !== 'undefined' && new URLSearchParams(location.search).get('view') === 'graphs');
    const earlyGraphsPromise = (isGraphsBoot && !state.chart?.legacy_backend)
      ? renderGraphPage().catch(subErr => console.warn('renderGraphPage early init failed', subErr))
      : null;
    const selectedSymbol = state.selected && state.selected.symbol;
    const payload = await request('/api/dashboard');
    validatePortfolioPayload(payload);
    const data = normalizeDashboard(payload);
    state.dashboard = data;
    const okNotice = $('#workspaceLoadError');
    if (okNotice) okNotice.hidden = true;
    if ($('#warning').dataset.portfolioSync !== '1' && !state.chart?.legacy_backend) {
      $('#warning').textContent = '';
      $('#warning').classList.remove('negative');
      $('#warning').hidden = true;
    }
    $('#asOf').textContent = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    $('#dataMode').textContent = data.meta.mode === 'WATCHLIST_POLLING' ? '自选轮询' : data.meta.mode === 'BROKER_TERMINAL_STREAM' ? '只读行情桥' : data.meta.mode === 'FREE_DELAYED_REALTIME' ? '免费行情' : '本地已入库行情';
    renderMarkets(data.markets);
    renderSummary(data.portfolio);
    renderSourceHealth(data.source_health);
    renderPositions(data.portfolio.positions);
    if (state.currentView === 'strategy' && !$('#strategyView').children.length) renderOtherViews(data);
    const assets = [...new Map([...data.portfolio.positions, ...data.markets, ...data.analysis_assets].map(p => [p.symbol, p])).values()];
    $('#assetSelect').innerHTML = assets.map(p => `<option value="${safe(p.symbol)}">${safe(p.name)} · ${safe(p.symbol)}</option>`).join('');
    if (!assets.length) throw new Error('本地数据库中没有可展示的持仓或行情标的');
    const linked = state.pendingWorkspaceLink?.route === 'overview' ? state.pendingWorkspaceLink.context : {};
    if (linked.period) state.period = linked.period;
    const defaultSymbol = (!data.portfolio.positions.length && assets.some(p => p.symbol === '000001.SH')) ? '000001.SH' : assets[0].symbol;
    const nextSymbol = linked.asset || (assets.some(p => p.symbol === selectedSymbol) ? selectedSymbol : defaultSymbol);
    if (linked.asset && !assets.some(p => p.symbol === linked.asset)) $('#assetSelect').add(new Option(linked.asset, linked.asset));
    $('#assetSelect').value = nextSymbol;
    try {
      await selectAsset(nextSymbol, { silent: !isOverviewBoot });
    } catch (error) {
      if (!linked.asset) throw error;
      showMissingLinkedAsset(linked.asset, error);
    }
    if (state.chart?.legacy_backend) {
      $('#graphsView').innerHTML = '<div class="empty-state">旧版后台不包含事件预测图 API，请重启后台。</div>';
    } else {
      if (earlyGraphsPromise) {
        await earlyGraphsPromise;
      } else if (state.currentView === 'graphs' && !$('#graphsView').children.length) {
        try { await renderGraphPage(); } catch (subErr) { console.warn('renderGraphPage init failed', subErr); }
      }
      schedulePostPaintWorkspacePreload();
    }
    await applyWorkspaceLink();
    const doneNotice = $('#workspaceLoadError');
    if (doneNotice) doneNotice.hidden = true;
  } catch (error) {
    $('#warning').textContent = `载入失败：${error.message}`;
    $('#warning').classList.add('negative');
    $('#warning').hidden = Boolean(state.currentView && state.currentView !== 'overview');
    const notice = $('#workspaceLoadError');
    if (notice && !(typeof window.isPluginSettingsMode === 'function' && window.isPluginSettingsMode())) {
      notice.hidden = false;
      notice.querySelector('span').textContent = `页面载入失败：${error.message}`;
      notice.querySelector('button').onclick = async () => { notice.hidden = true; await initialize(); };
    }
  } finally {
    RoofTopUiLoading.end(bootOverviewToken);
  }
}
if(typeof window!=='undefined')window.initialize=initialize;

function riskSnapshot(){
  const p=state.selected;
  return JSON.stringify([state.portfolioSync?.revision||0,Boolean(state.portfolioSync?.dirty),p?.symbol,p?.quantity,p?.cost_price,p?.current_price,p?.price_source,p?.price_observed_at,p?.has_reliable_price]);
}

async function recheckDiscipline(){
  const p=state.selected,snapshot=riskSnapshot();
  if(!p||p.has_reliable_price!==true||state.portfolioSync?.dirty)return;
  try{
    const result=await request('/api/risk/evaluate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol:p.symbol})});
    if(snapshot!==riskSnapshot())return;
    showToast(result.status==='AVAILABLE'&&result.discipline?`纪律检查完成：${actionLabel(result.discipline.action)}`:'当前持仓或行情尚未核验，不生成纪律建议。');
  }catch(error){if(snapshot===riskSnapshot())showToast(`纪律检查失败：${error.message}`);}
}

$('#assetSelect').addEventListener('change', event => selectAsset(event.target.value));
$('#openFullKlineBtn')?.addEventListener('click', () => {
  const sym = state.selected?.symbol || $('#assetSelect')?.value || '000001.SH';
  window.navigateWorkspace?.('marketquote', { asset: sym, period: state.period || '1d' });
});
$('#colorConvention').value=state.colorConvention;
$('#colorConvention').addEventListener('change',event=>{state.colorConvention=event.target.value;localStorage.setItem('argus-color-convention',state.colorConvention);if(state.dashboard)renderMarkets(state.dashboard.markets);if(state.chart){renderChart(state.chart);const change=state.chart.quote?state.chart.quote.change_pct:state.selected?.pnl_pct;$('#assetPnl').style.color=chartTrendColor(change||0);}window.OverviewStrategies?.redrawCharts?.();if(marketQuoteState.chart&&$('#marketquoteView.active'))void openMarketQuoteDetailPage({asset:marketQuoteState.symbol,period:marketQuoteState.period});});
$('#recheckButton').addEventListener('click',recheckDiscipline);
if(typeof window!=='undefined'&&typeof window.addEventListener==='function'){
  window.addEventListener('beforeunload',()=>{state._unloading=true;});
  window.addEventListener('pagehide',()=>{state._unloading=true;});
  window.addEventListener('pageshow',()=>{state._unloading=false;});
}
bindNavigation();
let realtimePollTimer=null;
const scheduleRealtimePoll=(delayOverrideMs=null)=>{
  if(realtimePollTimer)clearTimeout(realtimePollTimer);
  const pollMs=delayOverrideMs!==null?delayOverrideMs:Math.max(2,Number(state.dashboard?.meta?.poll_seconds||2))*1000;
  realtimePollTimer=window.setTimeout(async()=>{
    if(typeof document!=='undefined'&&document.hidden){
      scheduleRealtimePoll(5000);
      return;
    }
    const t0=Date.now();
    await refreshRealtimeOverview();
    const baseMs=Math.max(2,Number(state.dashboard?.meta?.poll_seconds||2))*1000;
    scheduleRealtimePoll(Math.max(400,baseMs-(Date.now()-t0)));
  },pollMs);
};
if(typeof document!=='undefined'&&typeof document.addEventListener==='function'){
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)scheduleRealtimePoll(120);});
}
initialize().finally(()=>scheduleRealtimePoll());

/* ===================== Top-Right Maintenance Notice & Active Maintenance Badge ===================== */
const MAINT_POLL_INTERVAL_MS = 15000;
const maintState = {
  lastPayload: null,
  inFlight: false,
  inFlightPromise: null,
  pendingForce: false,
  pollTimer: null,
  seenMaintIds: new Set(),
  seenNoticeIds: new Set(),
  seenRetryKeys: new Set(),
  popoverOpen: false,
  bound: false,
};

function isMaintenanceUiEn() {
  if (typeof window !== 'undefined' && window.RoofTopI18n && typeof window.RoofTopI18n.isEn === 'function') {
    return Boolean(window.RoofTopI18n.isEn());
  }
  return typeof document !== 'undefined' && String(document.documentElement?.lang || '').toLowerCase().startsWith('en');
}

function formatMaintTimestampParts(raw) {
  if (raw === null || raw === undefined || raw === '') return { short: '', full: '' };
  if (typeof raw === 'string') {
    const s = raw.trim();
    if (!s) return { short: '', full: '' };
    const plainMatch = s.match(/^(\d{4})[-/](\d{2})[-/](\d{2})[T\s](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/);
    if (plainMatch) {
      const [, yyyy, mm, dd, hh, mi] = plainMatch;
      return { short: `${mm}-${dd} ${hh}:${mi}`, full: `${yyyy}-${mm}-${dd} ${hh}:${mi}` };
    }
    const shortOnly = s.match(/^(\d{2})-(\d{2})\s+(\d{2}):(\d{2})$/);
    if (shortOnly) {
      return { short: s, full: s };
    }
  }
  const numVal = typeof raw === 'number' ? (raw < 1e12 ? raw * 1000 : raw) : NaN;
  const parsed = Number.isFinite(numVal) ? new Date(numVal) : new Date(String(raw).trim());
  if (Number.isNaN(parsed.getTime())) {
    const fallback = String(raw).trim();
    return { short: fallback, full: fallback };
  }
  const cn = new Date(parsed.getTime() + 8 * 3600 * 1000);
  const pad2 = n => String(n).padStart(2, '0');
  const yyyy = cn.getUTCFullYear();
  const mm = pad2(cn.getUTCMonth() + 1);
  const dd = pad2(cn.getUTCDate());
  const hh = pad2(cn.getUTCHours());
  const mi = pad2(cn.getUTCMinutes());
  return {
    short: `${mm}-${dd} ${hh}:${mi}`,
    full: `${yyyy}-${mm}-${dd} ${hh}:${mi}`,
  };
}

function getMaintNode(id) {
  if (typeof document !== 'undefined' && typeof document.getElementById === 'function') {
    const byId = document.getElementById(id);
    if (byId) return byId;
  }
  return typeof $ === 'function' ? $('#' + id) : null;
}

function setMaintPopoverOpen(open) {
  const nextOpen = Boolean(open);
  maintState.popoverOpen = nextOpen;
  const popover = getMaintNode('rtMaintPopover');
  const badgeBtn = getMaintNode('rtMaintBadgeBtn');
  if (popover) popover.hidden = !nextOpen;
  if (badgeBtn && typeof badgeBtn.setAttribute === 'function') {
    badgeBtn.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
  }
}

function renderMaintenanceStatus(payload) {
  const normalized = payload && typeof payload === 'object' ? payload : { ok: true, mode: 'normal' };
  maintState.lastPayload = normalized;

  const wrap = getMaintNode('rtMaintWrap');
  const badgeBtn = getMaintNode('rtMaintBadgeBtn');
  const badgeLabel = getMaintNode('rtMaintBadgeLabel');
  if (!wrap || !badgeBtn || !badgeLabel) return;

  const am = normalized.active_maintenance && typeof normalized.active_maintenance === 'object'
    ? normalized.active_maintenance
    : {};
  const sn = normalized.scheduled_notice && typeof normalized.scheduled_notice === 'object'
    ? normalized.scheduled_notice
    : {};

  let mode = 'normal';
  if (normalized.mode === 'maintenance' || am.active === true) {
    mode = 'maintenance';
  } else if (normalized.mode === 'notice' || sn.active === true) {
    mode = 'notice';
  }

  if (mode === 'normal') {
    wrap.hidden = true;
    wrap.classList?.remove?.('is-maintenance', 'is-notice');
    badgeBtn.classList?.remove?.('is-maintenance', 'is-notice');
    maintState.seenMaintIds.clear();
    setMaintPopoverOpen(false);
    return;
  }

  const en = isMaintenanceUiEn();
  const popTitle = getMaintNode('rtMaintPopTitle');
  const popMsg = getMaintNode('rtMaintPopMessage');
  const popMeta = getMaintNode('rtMaintPopMeta');
  const startRow = getMaintNode('rtMaintStartRow');
  const startLabel = getMaintNode('rtMaintStartLabel');
  const startVal = getMaintNode('rtMaintStartVal');
  const endRow = getMaintNode('rtMaintEndRow');
  const endLabel = getMaintNode('rtMaintEndLabel');
  const endVal = getMaintNode('rtMaintEndVal');
  const ackPill = getMaintNode('rtMaintAckPill');

  wrap.hidden = false;

  if (mode === 'maintenance') {
    wrap.classList?.add?.('is-maintenance');
    wrap.classList?.remove?.('is-notice');
    badgeBtn.classList?.add?.('is-maintenance');
    badgeBtn.classList?.remove?.('is-notice');
    badgeLabel.textContent = en ? '🔧 Under Maintenance' : '🔧 后台维护中';
    if (typeof badgeBtn.setAttribute === 'function') {
      badgeBtn.setAttribute('title', en ? 'Backend Under Maintenance · Click for details' : '后台服务维护中 · 点击查看维护详情');
    }

    const rawTitle = String(am.title || '').trim();
    if (popTitle) {
      popTitle.textContent = en
        ? (rawTitle && !/[\u4e00-\u9fff]/.test(rawTitle) ? rawTitle : 'Backend Service Under Maintenance')
        : (rawTitle || '后台服务维护中');
    }
    const rawMsg = String(am.message || '').trim();
    if (popMsg) {
      popMsg.textContent = rawMsg || (en
        ? 'Data Backend is undergoing maintenance and upgrade. Local cached analytics remain available and live sync will resume automatically.'
        : '数据后端正在执行停机维护与升级，维护期间本机已缓存数据仍可查看，服务恢复后将自动重连。');
    }

    const startFmt = formatMaintTimestampParts(am.started_at || am.start_at || am.scheduled_start_at);
    const endFmt = formatMaintTimestampParts(am.estimated_end_at || am.estimated_recovery_at || am.expected_end_at || am.end_at);
    if (startRow) {
      startRow.hidden = !startFmt.full;
      if (startLabel) startLabel.textContent = en ? 'Maintenance Start' : '维护开始时间';
      if (startVal) startVal.textContent = startFmt.full || '—';
    }
    if (endRow) {
      endRow.hidden = !endFmt.full;
      if (endLabel) endLabel.textContent = en ? 'Estimated Recovery' : '预计恢复时间';
      if (endVal) endVal.textContent = endFmt.full || '—';
    }
    if (popMeta) popMeta.hidden = Boolean(!startFmt.full && !endFmt.full);

    const isOfflineReboot = Boolean(normalized.backend_offline_during_maintenance || am.backend_offline_during_maintenance);
    if (ackPill) {
      if (isOfflineReboot) {
        ackPill.textContent = en
          ? 'Server rebooting for maintenance; auto-reconnecting upon recovery'
          : '服务端重启维护中，恢复后自动重连';
        ackPill.className = 'rt-maint-ack-pill is-offline';
      } else if (am.client_acked !== false) {
        ackPill.textContent = en ? '✓ Auto-acknowledged to server' : '✓ 已自动向服务端回传确认';
        ackPill.className = 'rt-maint-ack-pill is-acked';
      } else {
        ackPill.textContent = en ? 'Syncing acknowledgment with server…' : '正在向服务端同步确认状态…';
        ackPill.className = 'rt-maint-ack-pill is-pending';
      }
    }
    const maintId = String(am.broadcast_id || am.id || '__default_maint__').trim();
    if (!maintState.seenMaintIds.has(maintId)) {
      maintState.seenMaintIds.add(maintId);
      setMaintPopoverOpen(true);
    }
    return;
  }

  // mode === 'notice' (12h advance notice)
  wrap.classList?.add?.('is-notice');
  wrap.classList?.remove?.('is-maintenance');
  badgeBtn.classList?.add?.('is-notice');
  badgeBtn.classList?.remove?.('is-maintenance');

  const schedRaw = sn.scheduled_start_at || sn.start_at || sn.starts_at || '';
  const schedFmt = formatMaintTimestampParts(schedRaw);
  badgeLabel.textContent = schedFmt.short
    ? (en ? `🔔 Maintenance · ${schedFmt.short}` : `🔔 维护预告 · ${schedFmt.short}`)
    : (en ? '🔔 Maintenance' : '🔔 维护预告');
  if (typeof badgeBtn.setAttribute === 'function') {
    badgeBtn.setAttribute('title', en ? 'Scheduled Maintenance Notice · Click for details' : '服务维护预告 · 点击查看详情');
  }

  const rawNoticeTitle = String(sn.title || '').trim();
  if (popTitle) {
    popTitle.textContent = en
      ? (rawNoticeTitle && !/[\u4e00-\u9fff]/.test(rawNoticeTitle) ? rawNoticeTitle : 'Scheduled Maintenance Notice')
      : (rawNoticeTitle || '服务维护预告');
  }
  const rawNoticeMsg = String(sn.message || '').trim();
  if (popMsg) {
    popMsg.textContent = rawNoticeMsg || (en
      ? 'Data Backend is scheduled for upcoming maintenance. Please plan backtests and live-watch tasks accordingly.'
      : '数据后端即将按计划进行维护升级，届时实时数据同步与远端算力将短暂中断，请提前做好安排。');
  }

  const endFmt = formatMaintTimestampParts(sn.estimated_end_at || sn.estimated_recovery_at || sn.expected_end_at || sn.end_at);
  if (startRow) {
    startRow.hidden = !schedFmt.full;
    if (startLabel) startLabel.textContent = en ? 'Scheduled Start' : '计划维护时间';
    if (startVal) startVal.textContent = schedFmt.full || '—';
  }
  if (endRow) {
    endRow.hidden = !endFmt.full;
    if (endLabel) endLabel.textContent = en ? 'Estimated Recovery' : '预计恢复时间';
    if (endVal) endVal.textContent = endFmt.full || '—';
  }
  if (popMeta) popMeta.hidden = Boolean(!schedFmt.full && !endFmt.full);

  if (ackPill) {
    if (sn.client_acked !== false) {
      ackPill.textContent = en ? '✓ Auto-acknowledged to server' : '✓ 已自动向服务端回传确认';
      ackPill.className = 'rt-maint-ack-pill is-acked';
    } else {
      ackPill.textContent = en ? 'Syncing acknowledgment with server…' : '正在向服务端同步确认状态…';
      ackPill.className = 'rt-maint-ack-pill is-pending';
    }
  }

  const noticeId = String(sn.broadcast_id || sn.notice_id || sn.id || '__default_notice__').trim();
  const roundSeq = Number.isFinite(Number(sn.round_seq)) ? Number(sn.round_seq) : 1;
  const retryKey = `${noticeId}:${roundSeq}`;
  let shouldAutoOpen = false;
  if (!maintState.seenNoticeIds.has(noticeId)) {
    maintState.seenNoticeIds.add(noticeId);
    if (sn.targeted_retry) maintState.seenRetryKeys.add(retryKey);
    shouldAutoOpen = true;
  } else if (sn.targeted_retry && !maintState.seenRetryKeys.has(retryKey)) {
    maintState.seenRetryKeys.add(retryKey);
    shouldAutoOpen = true;
  }
  if (shouldAutoOpen) {
    setMaintPopoverOpen(true);
  }
}

async function pollMaintenanceStatus(force = false) {
  if (maintState.inFlight) {
    if (force) maintState.pendingForce = true;
    return maintState.inFlightPromise || maintState.lastPayload;
  }
  maintState.inFlight = true;
  maintState.inFlightPromise = (async () => {
    try {
      const url = force ? '/api/maintenance/status?force=1' : '/api/maintenance/status';
      const payload = await request(url, undefined, 5000);
      if (payload && typeof payload === 'object') {
        renderMaintenanceStatus(payload);
      }
      return payload;
    } catch (_) {
      return maintState.lastPayload;
    } finally {
      maintState.inFlight = false;
      maintState.inFlightPromise = null;
      if (maintState.pendingForce) {
        maintState.pendingForce = false;
        void pollMaintenanceStatus(true);
      }
    }
  })();
  return maintState.inFlightPromise;
}

function initMaintenanceNoticeSystem() {
  if (maintState.bound) return;
  maintState.bound = true;

  const badgeBtn = getMaintNode('rtMaintBadgeBtn');
  if (badgeBtn && typeof badgeBtn.addEventListener === 'function') {
    badgeBtn.addEventListener('click', event => {
      event?.stopPropagation?.();
      setMaintPopoverOpen(!maintState.popoverOpen);
    });
  }
  const closeBtn = getMaintNode('rtMaintPopClose');
  if (closeBtn && typeof closeBtn.addEventListener === 'function') {
    closeBtn.addEventListener('click', event => {
      event?.stopPropagation?.();
      setMaintPopoverOpen(false);
    });
  }

  if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('click', event => {
      if (!maintState.popoverOpen) return;
      const wrap = getMaintNode('rtMaintWrap');
      const target = event?.target;
      if (wrap && typeof wrap.contains === 'function' && target && wrap.contains(target)) return;
      setMaintPopoverOpen(false);
    });
    document.addEventListener('keydown', event => {
      if (event?.key === 'Escape' && maintState.popoverOpen) {
        setMaintPopoverOpen(false);
      }
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        void pollMaintenanceStatus(true);
      }
    });
  }

  if (typeof window !== 'undefined') {
    if (typeof window.addEventListener === 'function') {
      window.addEventListener('rooftop:lang-changed', () => {
        if (maintState.lastPayload) renderMaintenanceStatus(maintState.lastPayload);
      });
    }
    const prevReopen = typeof window.onDesktopWindowReopened === 'function' ? window.onDesktopWindowReopened : null;
    window.onDesktopWindowReopened = (...args) => {
      if (prevReopen) {
        try { prevReopen(...args); } catch (_) {}
      }
      void pollMaintenanceStatus(true);
    };
    window.pollMaintenanceStatus = pollMaintenanceStatus;
    window.MaintenanceUI = {
      pollMaintenanceStatus,
      renderMaintenanceStatus,
      setMaintPopoverOpen,
      formatMaintTimestampParts,
      state: maintState,
    };
    if (typeof window.setInterval === 'function') {
      maintState.pollTimer = window.setInterval(() => {
        if (typeof document !== 'undefined' && document.hidden) return;
        void pollMaintenanceStatus(false);
      }, MAINT_POLL_INTERVAL_MS);
    }
  }

  void pollMaintenanceStatus(true);
}
initMaintenanceNoticeSystem();

// ============================================================================
// Subtle Topbar Plugin Update Badge (6-hour localStorage cache, hidden unless update available)
// ============================================================================
(() => {
  const CACHE_KEY = 'rooftop_plugin_update_badge_v1';
  const CHECK_TTL_MS = 6 * 60 * 60 * 1000;
  let badgeData = null;

  function isEn() {
    return Boolean(window.RoofTopI18n?.isEn?.());
  }

  function ensureBadgeButton() {
    if (typeof document === 'undefined') return null;
    let btn = document.getElementById('rtPluginUpdateBadge');
    if (btn) return btn;
    const topActions = document.querySelector('.topbar .top-actions');
    if (!topActions) return null;
    btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'rtPluginUpdateBadge';
    btn.hidden = true;
    btn.setAttribute('data-no-i18n', '1');
    btn.style.cssText = [
      'display:inline-flex',
      'align-items:center',
      'gap:6px',
      'padding:4px 10px',
      'border-radius:999px',
      'border:1px solid rgba(59,130,246,0.42)',
      'background:rgba(37,99,235,0.14)',
      'color:var(--accent, #60a5fa)',
      'font-size:12px',
      'font-weight:600',
      'cursor:pointer',
      'white-space:nowrap',
      'line-height:1.35',
    ].join(';');
    btn.addEventListener('click', () => {
      window.openPluginSettings?.('softwareupdate');
    });
    const settingsBtn = document.getElementById('openPluginSettingsBtn');
    if (settingsBtn && settingsBtn.parentNode === topActions) {
      topActions.insertBefore(btn, settingsBtn);
    } else {
      topActions.appendChild(btn);
    }
    return btn;
  }

  function renderUpdateBadge(info) {
    badgeData = info || null;
    const btn = ensureBadgeButton();
    if (!btn) return;
    if (!info || !info.update_available || !info.latest_version) {
      btn.hidden = true;
      btn.style.display = 'none';
      return;
    }
    const ver = String(info.latest_version).replace(/^v/i, '');
    const en = isEn();
    btn.textContent = en ? `Update v${ver}` : `发现新版本 v${ver}`;
    btn.title = en
      ? `RoofTop Lab v${ver} is available — click to update`
      : `检测到 RoofTop Lab v${ver} 新版本，点击进入版本与更新一键升级`;
    btn.hidden = false;
    btn.style.display = 'inline-flex';
  }

  function readCachedBadge() {
    try {
      const raw = localStorage.getItem(CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return null;
      if (Date.now() - Number(parsed.checked_at_ms || 0) < CHECK_TTL_MS) {
        return parsed;
      }
    } catch (_) {}
    return null;
  }

  function writeCachedBadge(info) {
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify({
        checked_at_ms: Date.now(),
        current_version: info.current_version || '',
        latest_version: info.latest_version || '',
        update_available: Boolean(info.update_available),
      }));
    } catch (_) {}
  }

  async function refreshPluginUpdateBadge(force = false) {
    if (typeof window === 'undefined' || typeof fetch !== 'function') return;
    if (!force) {
      const cached = readCachedBadge();
      if (cached) {
        renderUpdateBadge(cached);
        return;
      }
    }
    try {
      const resp = await fetch('/api/system/plugin-update/check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force: Boolean(force) }),
      });
      if (!resp.ok) return;
      const data = await resp.json();
      if (data && typeof data === 'object') {
        writeCachedBadge(data);
        renderUpdateBadge(data);
      }
    } catch (_) {}
  }

  if (typeof window !== 'undefined') {
    window.refreshPluginUpdateBadge = refreshPluginUpdateBadge;
    window.renderPluginUpdateBadge = renderUpdateBadge;
    window.addEventListener?.('rooftop:lang-changed', () => {
      if (badgeData) renderUpdateBadge(badgeData);
    });
    // Defer lazy check slightly after initial paint so overview boot stays instant
    window.setTimeout?.(() => {
      void refreshPluginUpdateBadge(false);
    }, 2500);
  }
})();
