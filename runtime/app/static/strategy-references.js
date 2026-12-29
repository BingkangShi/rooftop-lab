/* User-side persisted executable Strategy Reference Library with interactive Strategy Scatter Plot
   and Multi-Role Simulation Conclusion Card (.simulation-summary-card) presentation. */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 2) => typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('zh-CN', { maximumFractionDigits: d, minimumFractionDigits: d }) : '—';
  const STORAGE_KEY = 'rooftop.user_executable_strategy_library.v3';
  const WATCH_STORAGE_KEY = 'rooftop.user_watch_strategies.v1';
  const HISTORY_STORAGE_KEY = 'rooftop.user_strategy_history_logs.v1';
  const MAX_WATCH_LIMIT = 10;

  // 单一含义正交维度定义（每个维度严格仅代表单一正交含义，绝不复合）
  const SINGLE_AXES = [
    { key: 'd1_momentum', label: '趋势动量暴露 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d1_momentum ?? 0.5) },
    { key: 'd2_reversion', label: '均值回归暴露 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d2_reversion ?? 0.3) },
    { key: 'd3_fundamental', label: '基本面估值暴露 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d3_fundamental ?? 0.5) },
    { key: 'd4_macro', label: '宏观利率暴露 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d4_macro ?? 0.5) },
    { key: 'd5_defense', label: '排雷防守强度 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d5_defense ?? 0.7) },
    { key: 'd6_frequency', label: '调仓换手频率 (0~1)', unit: '', min: 0, max: 1.0, getter: it => Number(it.orthogonal_dims?.d6_frequency ?? 0.5) },
    { key: 'cagr_2025_pct', label: '2025年化收益率 (%)', unit: '%', min: null, max: null, getter: it => Number(it.cagr_2025_pct ?? it.period_2025?.annualized_return_pct ?? 20) },
    { key: 'cagr_2026_pct', label: '2026样本外年化收益率 (%)', unit: '%', min: null, max: null, getter: it => Number(it.cagr_2026_pct ?? it.period_2026?.annualized_return_pct ?? 18) },
    { key: 'sharpe', label: '夏普比率', unit: '', min: null, max: null, getter: it => Number(it.sharpe ?? it.period_2025?.sharpe_ratio ?? 1.2) },
    { key: 'max_drawdown_pct', label: '最大回撤 (%)', unit: '%', min: null, max: null, getter: it => Number(it.max_drawdown_pct ?? it.period_2025?.max_drawdown_pct ?? 8) },
  ];

  let host = null;
  let loading = false;
  let allStrategies = [];
  let clusters = [];
  let watchMap = new Map();
  let mailNotifyStatus = {
    loaded: false,
    any_channel_enabled: false,
    active_channels_label: '未绑定通知通道',
    official_email: '',
  };
  const EMAIL_RE = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;
  let activeMarketTab = 'strategy'; // 'strategy' | 'factor'
  let activeCluster = '';
  let activeMarket = '';
  let activeKind = 'all'; // strategy: 'all' | 'official_strategy' | 'classic_strategy' | 'collected'; factor: 'all' | 'collected'
  let searchQuery = '';
  let searchDebounceTimer = null;
  let marketDataHydrated = false;

  const sPct = (v, d = 2) => {
    const n = Number(v);
    return Number.isFinite(n) ? `${n >= 0 ? '+' : ''}${fmt(n, d)}%` : '—';
  };

  function isClassicTemplate(item) {
    if (!item || item.item_kind === 'factor') return false;
    return String(item.strategy_id || '').startsWith('classic_strategy_')
      || item.paradigm_label === '经典量化策略模板'
      || item.creator_name === '经典量化模板';
  }

  function cleanDisplayRelPath(rawPath) {
    const raw = String(rawPath || '').trim();
    if (!raw) return '';
    return raw.split('/').map(seg => {
      const parts = seg.split('-');
      while (parts.length > 1 && ['official', 'user', 'infra', 'service', 'private'].includes(parts[parts.length - 1].toLowerCase())) {
        parts.pop();
      }
      return parts.join('-');
    }).join('/');
  }

  function getWatchedEntry(item) {
    if (!item) return null;
    return (item.user_strategy_id && watchMap.get(item.user_strategy_id))
      || watchMap.get(item.strategy_id)
      || (item.market_id && watchMap.get(item.market_id))
      || null;
  }
  let selectedId = '';
  let openWatchConfigId = '';
  let scatterMode = 'manifold'; // 'manifold' (6D正交特征流形学习降维，无刻度) | 'orthogonal_2d' (任选2个单一正交维度，带精确刻度)
  let orthoAxisX = 'd1_momentum';
  let orthoAxisY = 'd3_fundamental';
  let viewBoxState = { x: 0, y: 0, w: 1000, h: 520 };
  let isPanning = false;
  let panStart = { x: 0, y: 0, vx: 0, vy: 0 };

  function ensureNormalizedStrategyFields(items) {
    const dimKeys = ['d1_momentum', 'd2_reversion', 'd3_fundamental', 'd4_macro', 'd5_defense', 'd6_frequency'];
    items.forEach(it => {
      if (!it.cluster && it.category_key) it.cluster = it.category_key;
      if (!it.cluster_label && it.category_label) it.cluster_label = it.category_label;
      if (it.cagr_2025_pct === undefined) it.cagr_2025_pct = Number(it.period_2025?.annualized_return_pct ?? 20);
      if (it.cagr_2026_pct === undefined) it.cagr_2026_pct = Number(it.period_2026?.annualized_return_pct ?? 18);
      if (it.sharpe === undefined) it.sharpe = Number(it.period_2025?.sharpe_ratio ?? 1.3);
      if (it.max_drawdown_pct === undefined) it.max_drawdown_pct = Number(it.period_2025?.max_drawdown_pct ?? 8.5);
      if (!it.orthogonal_dims) {
        it.orthogonal_dims = { d1_momentum: 0.6, d2_reversion: 0.3, d3_fundamental: 0.5, d4_macro: 0.5, d5_defense: 0.75, d6_frequency: 0.5 };
      }
    });

    // If scatter_x/scatter_y are missing or in [0,1] normalized range, run client-side Isomap 6D->2D manifold projection
    const needsManifold = items.some(it => !(Number(it.scatter_x) > 50 && Number(it.scatter_x) < 960 && Number(it.scatter_y) > 30 && Number(it.scatter_y) < 490));
    if (needsManifold && items.length) {
      const n = items.length;
      const dCount = dimKeys.length;
      const cols = dimKeys.map(k => items.map(it => Number(it.orthogonal_dims?.[k] ?? 0.5)));
      const orthoCols = [];
      for (let d = 0; d < dCount; d++) {
        let v = cols[d].slice();
        const mean = v.reduce((a, b) => a + b, 0) / n;
        v = v.map(x => x - mean);
        for (const u of orthoCols) {
          const dot = v.reduce((acc, val, i) => acc + val * u[i], 0);
          v = v.map((val, i) => val - dot * u[i]);
        }
        const norm = Math.sqrt(v.reduce((acc, val) => acc + val * val, 0)) || 1;
        orthoCols.push(v.map(val => val / norm));
      }
      const z = items.map((_, i) => orthoCols.map(col => col[i]));
      const dist = Array.from({ length: n }, () => Array(n).fill(0));
      for (let i = 0; i < n; i++) {
        for (let j = i + 1; j < n; j++) {
          const dij = Math.sqrt(z[i].reduce((acc, val, d) => acc + (val - z[j][d]) ** 2, 0));
          dist[i][j] = dist[j][i] = dij;
        }
      }
      const kNN = Math.min(6, Math.max(3, n - 1));
      const INF = 1e9;
      const geo = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (__, j) => (i === j ? 0 : INF)));
      for (let i = 0; i < n; i++) {
        const neighbors = Array.from({ length: n }, (_, j) => j).filter(j => j !== i).sort((a, b) => dist[i][a] - dist[i][b]).slice(0, kNN);
        for (const j of neighbors) geo[i][j] = geo[j][i] = dist[i][j];
      }
      for (let k = 0; k < n; k++) {
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            if (geo[i][k] + geo[k][j] < geo[i][j]) geo[i][j] = geo[i][k] + geo[k][j];
          }
        }
      }
      const d2 = geo.map(row => row.map(v => (v >= INF ? 4.0 : v * v)));
      const rowMeans = d2.map(row => row.reduce((a, b) => a + b, 0) / n);
      const grandMean = rowMeans.reduce((a, b) => a + b, 0) / n;
      const B = d2.map((row, i) => row.map((val, j) => -0.5 * (val - rowMeans[i] - rowMeans[j] + grandMean)));
      const powerVec = (mat, ortho) => {
        let vec = Array.from({ length: n }, (_, i) => Math.sin((i + 1) * 1.7 + (ortho ? 0.9 : 0.2)));
        for (let step = 0; step < 60; step++) {
          let nxt = mat.map(row => row.reduce((acc, val, j) => acc + val * vec[j], 0));
          if (ortho) {
            const p = nxt.reduce((acc, val, i) => acc + val * ortho[i], 0);
            nxt = nxt.map((val, i) => val - p * ortho[i]);
          }
          const m = nxt.reduce((a, b) => a + b, 0) / n;
          nxt = nxt.map(x => x - m);
          const norm = Math.sqrt(nxt.reduce((acc, x) => acc + x * x, 0)) || 1;
          vec = nxt.map(x => x / norm);
        }
        return vec;
      };
      const v1 = powerVec(B, null);
      const v2 = powerVec(B, v1);
      const minX = Math.min(...v1), maxX = Math.max(...v1), spanX = (maxX - minX) || 1;
      const minY = Math.min(...v2), maxY = Math.max(...v2), spanY = (maxY - minY) || 1;
      const pts = items.map((_, i) => [
        145 + ((v1[i] - minX) / spanX) * 730,
        88 + ((v2[i] - minY) / spanY) * 334,
      ]);
      for (let iter = 0; iter < 40; iter++) {
        for (let i = 0; i < n; i++) {
          for (let j = i + 1; j < n; j++) {
            const dx = pts[j][0] - pts[i][0], dy = pts[j][1] - pts[i][1];
            const d = Math.hypot(dx, dy) || 0.01;
            if (d < 56) {
              const push = (56 - d) * 0.5;
              pts[i][0] -= (dx / d) * push; pts[i][1] -= (dy / d) * push;
              pts[j][0] += (dx / d) * push; pts[j][1] += (dy / d) * push;
            }
          }
        }
        for (let i = 0; i < n; i++) {
          pts[i][0] = Math.min(880, Math.max(140, pts[i][0]));
          pts[i][1] = Math.min(425, Math.max(82, pts[i][1]));
        }
      }
      items.forEach((it, i) => {
        it.scatter_x = Number(pts[i][0].toFixed(1));
        it.scatter_y = Number(pts[i][1].toFixed(1));
      });
    }
  }

  function loadWatchListFromStorage() {
    try {
      const raw = localStorage.getItem(WATCH_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function saveWatchListToStorage(list) {
    try {
      localStorage.setItem(WATCH_STORAGE_KEY, JSON.stringify(list));
    } catch { /* ignore */ }
  }

  async function refreshMailNotifyStatus() {
    try {
      const r = await fetch('/api/mail', { cache: 'no-store' });
      if (!r.ok) return mailNotifyStatus;
      const d = await r.json();
      const st = (d && typeof d.settings === 'object' && d.settings) ? d.settings : (d || {});
      const offEm = (d && d.official && d.official.official_email) ? d.official.official_email : {};
      mailNotifyStatus = {
        loaded: true,
        any_channel_enabled: Boolean(d?.any_channel_enabled ?? st.any_channel_enabled),
        active_channels_label: String(d?.active_channels_label || st.active_channels_label || '未绑定通知通道'),
        official_email: String(d?.official_email ?? offEm.email ?? ''),
      };
    } catch { /* keep cached mailNotifyStatus */ }
    return mailNotifyStatus;
  }

  function renderWatchNotifyStatusInner(quickEmailVal = '') {
    if (mailNotifyStatus.any_channel_enabled) {
      return `<div class="sr-watch-notify-ok">
        <span>🔔 已绑定盯盘通知渠道：<strong>${esc(mailNotifyStatus.active_channels_label)}</strong></span>
        <button type="button" class="secondary-button sr-notify-link-btn" data-sr-goto-notifications>前往「盯盘通知」修改</button>
      </div>`;
    }
    const prefill = quickEmailVal || mailNotifyStatus.official_email || '';
    return `<div class="sr-watch-notify-warn">
      <div class="sr-watch-notify-warn-title">⚠️ 尚未绑定盯盘通知渠道（未绑定前无法发送调仓通知，禁止启动盯盘）</div>
      <div class="sr-watch-notify-quick-row">
        <input type="email" data-watch-quick-email value="${esc(prefill)}" placeholder="直接输入接收通知的个人邮箱（官方代发，启动时自动绑定）">
        <button type="button" class="secondary-button sr-notify-link-btn" data-sr-goto-notifications>或前往「插件设置 · 盯盘通知」配置自定义邮箱/飞书</button>
      </div>
    </div>`;
  }

  function buildInitPosRowHtml(row = {}) {
    return `<div class="sr-init-pos-row" data-init-pos-row>
      <input type="text" name="symbol" data-init-symbol value="${esc(row.symbol || '')}" placeholder="标的代码 (如 517520)">
      <input type="text" name="name" data-init-name value="${esc(row.name || '')}" placeholder="名称 (可选)">
      <input type="number" name="quantity" data-init-quantity value="${esc(row.quantity ?? '')}" min="1" step="100" placeholder="持仓数量 (股/份)">
      <input type="number" name="cost_price" data-init-cost-price value="${esc(row.cost_price ?? '')}" min="0.0001" step="0.0001" placeholder="成本单价 (元)">
      <button type="button" class="secondary-button sr-init-pos-remove" data-remove-init-pos aria-label="删除该笔底仓" title="移除该笔底仓">✕</button>
    </div>`;
  }

  function bindDrawerDynamicControls(drawer) {
    if (!drawer) return;
    drawer.querySelectorAll('[data-sr-goto-notifications]').forEach(btn => {
      btn.onclick = () => window.navigateWorkspace?.('notifications');
    });
    const posListEl = drawer.querySelector('[data-init-pos-list]');
    const bindRemoveBtns = () => {
      if (!posListEl) return;
      posListEl.querySelectorAll('[data-remove-init-pos]').forEach(rb => {
        rb.onclick = () => rb.closest('[data-init-pos-row]')?.remove();
      });
    };
    bindRemoveBtns();
    const addBtn = drawer.querySelector('[data-add-init-pos]');
    if (addBtn && posListEl) {
      addBtn.onclick = () => {
        posListEl.insertAdjacentHTML('beforeend', buildInitPosRowHtml());
        bindRemoveBtns();
      };
    }
  }

  function collectDrawerInitialPositions(drawer, cashVal) {
    const rows = Array.from(drawer?.querySelectorAll('[data-init-pos-row]') || []);
    const collected = [];
    let totalCost = 0;
    for (const rowEl of rows) {
      const symbol = (rowEl.querySelector('[data-init-symbol]')?.value || '').trim().toUpperCase();
      const name = (rowEl.querySelector('[data-init-name]')?.value || '').trim();
      const rawQty = (rowEl.querySelector('[data-init-quantity]')?.value || '').trim();
      const rawPx = (rowEl.querySelector('[data-init-cost-price]')?.value || '').trim();
      if (!symbol && !rawQty && !rawPx) continue;
      if (!symbol) {
        throw new Error('初始底仓请填写有效的标的代码（如 517520）');
      }
      const quantity = Math.round(Number(rawQty));
      const costPrice = Number(rawPx);
      if (!Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(costPrice) || costPrice <= 0) {
        throw new Error(`初始底仓 ${symbol} 的持仓数量与成本单价均须为大于 0 的数字`);
      }
      totalCost += quantity * costPrice;
      const entry = { symbol, quantity, cost_price: costPrice };
      if (name) entry.name = name;
      collected.push(entry);
    }
    if (totalCost > cashVal + 0.01) {
      throw new Error(`录入的初始底仓总市值（¥${fmt(totalCost, 2)}）不能超过策略初始资金量（¥${fmt(cashVal, 2)}）`);
    }
    return { positions: collected, hasRowInputs: rows.length > 0 };
  }

  async function syncWatchStrategiesFromServer() {
    try {
      const r = await fetch('/api/overview/strategies');
      if (r.ok) {
        const data = await r.json();
        const serverWatch = Array.isArray(data.watch_strategies) ? data.watch_strategies : (Array.isArray(data.accounts) ? data.accounts.filter(a => a.kind === 'AUTO_WATCH') : []);
        watchMap.clear();
        serverWatch.forEach(w => {
          const sid = w.strategy_id || String(w.id || '').replace(/^watch-/, '');
          if (sid) watchMap.set(sid, w);
        });
        saveWatchListToStorage(Array.from(watchMap.values()));
        if (Array.isArray(data.history_logs)) {
          try { localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(data.history_logs)); } catch { /* ignore */ }
        }
        return;
      }
    } catch { /* fallback to localStorage */ }
    const localList = loadWatchListFromStorage();
    watchMap.clear();
    localList.forEach(w => {
      const sid = w.strategy_id || String(w.id || '').replace(/^watch-/, '');
      if (sid) watchMap.set(sid, w);
    });
  }

  function loadUserLibraryFromStorage() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.strategies) && parsed.strategies.length) {
        return parsed;
      }
    } catch { /* ignore storage errors */ }
    return null;
  }

  function saveUserLibraryToStorage(strategies, scatterClusters) {
    try {
      const payload = {
        version: '2026-11-07-v1',
        saved_at: new Date().toISOString(),
        count: strategies.length,
        strategies,
        scatter_clusters: scatterClusters
      };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
      return payload;
    } catch {
      return null;
    }
  }

  function getTabBaseItems(tab = activeMarketTab) {
    return tab === 'factor'
      ? allStrategies.filter(item => item.item_kind === 'factor')
      : allStrategies.filter(item => (item.item_kind || 'strategy') !== 'factor');
  }

  function getFilteredStrategies() {
    const q = searchQuery.trim().toLowerCase();
    const tabItems = getTabBaseItems(activeMarketTab);
    return tabItems.filter(item => {
      if (activeKind === 'collected') {
        if (!item.collected) return false;
      } else if (activeMarketTab === 'strategy') {
        if (activeKind === 'official_strategy') {
          if (isClassicTemplate(item)) return false;
        } else if (activeKind === 'classic_strategy') {
          if (!isClassicTemplate(item)) return false;
        }
      }
      if (activeMarketTab === 'strategy' && activeCluster && item.cluster !== activeCluster) return false;
      if (activeMarket && !(item.markets || []).includes(activeMarket)) return false;
      if (!q) return true;
      const hay = [
        item.title,
        item.paradigm_label,
        item.cluster_label,
        item.thesis,
        item.signal,
        item.risk,
        item.advantage,
        item.failure,
        cleanDisplayRelPath(item.user_relative_path || item.relative_path),
        ...(item.markets || [])
      ].join(' ').toLowerCase();
      return hay.includes(q);
    });
  }

  function computeCurrentCoords(items) {
    const coordMap = new Map();
    if (scatterMode === 'manifold') {
      items.forEach(it => {
        const sx = Number(it.scatter_x);
        const sy = Number(it.scatter_y);
        const mx = Number.isFinite(sx) && sx > 50 ? sx : Number(it.manifold_x ?? 500);
        const my = Number.isFinite(sy) && sy > 30 ? sy : Number(it.manifold_y ?? 260);
        coordMap.set(it.strategy_id, {
          x: Math.max(92, Math.min(918, mx)),
          y: Math.max(66, Math.min(445, my))
        });
      });
      return coordMap;
    }
    const axX = SINGLE_AXES.find(a => a.key === orthoAxisX) || SINGLE_AXES[0];
    const axY = SINGLE_AXES.find(a => a.key === orthoAxisY) || SINGLE_AXES[2];
    const valsX = items.map(it => Number(axX.getter(it))).filter(Number.isFinite);
    const valsY = items.map(it => Number(axY.getter(it))).filter(Number.isFinite);
    const minX = axX.min != null ? axX.min : (valsX.length ? Math.floor(Math.min(...valsX, 0) * 0.95) : 0);
    const maxX = axX.max != null ? axX.max : (valsX.length ? Math.max(minX + 1, Math.ceil(Math.max(...valsX, 1) * 1.08)) : 1);
    const minY = axY.min != null ? axY.min : (valsY.length ? Math.floor(Math.min(...valsY, 0) * 0.95) : 0);
    const maxY = axY.max != null ? axY.max : (valsY.length ? Math.max(minY + 1, Math.ceil(Math.max(...valsY, 1) * 1.08)) : 1);
    coordMap._bounds = { minX, maxX, minY, maxY, axX, axY };
    const rawPts = items.map(it => {
      const vx = Number(axX.getter(it));
      const vy = Number(axY.getter(it));
      const tx = Math.max(0, Math.min(1, (vx - minX) / Math.max(1e-6, maxX - minX)));
      const ty = Math.max(0, Math.min(1, (vy - minY) / Math.max(1e-6, maxY - minY)));
      return {
        id: it.strategy_id,
        x: 125 + tx * 780,
        y: 440 - ty * 365
      };
    });
    for (let iter = 0; iter < 30; iter++) {
      for (let i = 0; i < rawPts.length; i++) {
        for (let j = i + 1; j < rawPts.length; j++) {
          const dx = rawPts[i].x - rawPts[j].x;
          const dy = rawPts[i].y - rawPts[j].y;
          const dist = Math.hypot(dx, dy);
          const minDist = 34;
          if (dist < minDist) {
            const push = (minDist - dist) * 0.4;
            const ux = dist > 1e-4 ? dx / dist : Math.cos(i + j);
            const uy = dist > 1e-4 ? dy / dist : Math.sin(i + j);
            rawPts[i].x = Math.max(125, Math.min(905, rawPts[i].x + ux * push));
            rawPts[i].y = Math.max(75, Math.min(440, rawPts[i].y + uy * push));
            rawPts[j].x = Math.max(125, Math.min(905, rawPts[j].x - ux * push));
            rawPts[j].y = Math.max(75, Math.min(440, rawPts[j].y - uy * push));
          }
        }
      }
    }
    rawPts.forEach(p => coordMap.set(p.id, { x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 }));
    return coordMap;
  }

  function buildClusterContours(items, coordMap) {
    const grouped = new Map();
    items.forEach(it => {
      const key = it.cluster || 'quant_classic';
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push(it);
    });
    const out = [];
    clusters.forEach(c => {
      const members = grouped.get(c.key) || [];
      if (!members.length) return;
      const xs = members.map(m => Number(coordMap?.get(m.strategy_id)?.x ?? m.scatter_x ?? 500));
      const ys = members.map(m => Number(coordMap?.get(m.strategy_id)?.y ?? m.scatter_y ?? 260));
      const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
      const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
      const maxDx = Math.max(...xs.map(x => Math.abs(x - cx)), 52);
      const maxDy = Math.max(...ys.map(y => Math.abs(y - cy)), 38);
      out.push({
        key: c.key,
        label: c.label,
        color: c.color,
        desc: c.desc,
        cx,
        cy,
        rx: Math.min(maxDx + 48, 360),
        ry: Math.min(maxDy + 38, 195),
        members
      });
    });
    return out;
  }

  function parseFactorMetrics(item) {
    const adv = String(item.advantage || '');
    const ricLabel = String(item.rank_ic_label || '');
    const mRic = adv.match(/Rank\s*IC\s*([+-]?\d+(?:\.\d+)?)/i) || ricLabel.match(/IC\s*([+-]?\d+(?:\.\d+)?)/i);
    const mIcir = adv.match(/ICIR\s*([+-]?\d+(?:\.\d+)?)/i);
    const mHl = adv.match(/半衰期\s*(\d+(?:\.\d+)?)\s*交易日/);
    const rankIc = item.baseRankIc ?? item.rank_ic ?? (mRic ? Number(mRic[1]) : null);
    const icir = item.icIr ?? item.icir ?? (mIcir ? Number(mIcir[1]) : null);
    const halfLife = item.halfLife ?? item.half_life ?? (mHl ? Number(mHl[1]) : null);
    return { rankIc, icir, halfLife };
  }

  function buildUnifiedMetricsHtml(item) {
    if (item.item_kind === 'factor') {
      const { rankIc, icir, halfLife } = parseFactorMetrics(item);
      const rankIcText = Number.isFinite(Number(rankIc))
        ? `${Number(rankIc) >= 0 ? '+' : ''}${fmt(Number(rankIc), 3)}`
        : esc(item.rank_ic_label || '显著有效');
      const icirText = Number.isFinite(Number(icir))
        ? fmt(Number(icir), 2)
        : fmt(Number(item.sharpe), 2);
      const halfLifeText = Number.isFinite(Number(halfLife))
        ? `${fmt(Number(halfLife), 1)} 交易日`
        : esc(item.frequency || '日线截面评估');
      return `<div class="sr-kpi-grid is-factor">
        <div class="sr-kpi-tile is-highlight">
          <span class="sr-kpi-label">多空超额</span>
          <strong class="sr-kpi-val ${Number(item.cagr_2025_pct) >= 0 ? 'is-pos' : 'is-neg'}">${sPct(item.cagr_2025_pct)}</strong>
          <small class="sr-kpi-sub">样本外 ${sPct(item.cagr_2026_pct)}</small>
        </div>
        <div class="sr-kpi-tile">
          <span class="sr-kpi-label">Rank IC</span>
          <strong class="sr-kpi-val">${rankIcText}</strong>
          <small class="sr-kpi-sub">多空夏普 ${fmt(Number(item.sharpe), 2)}</small>
        </div>
        <div class="sr-kpi-tile">
          <span class="sr-kpi-label">ICIR</span>
          <strong class="sr-kpi-val">${icirText}</strong>
          <small class="sr-kpi-sub">最大回撤 ${fmt(Math.abs(Number(item.max_drawdown_pct || 0)), 2)}%</small>
        </div>
        <div class="sr-kpi-tile">
          <span class="sr-kpi-label">半衰期</span>
          <strong class="sr-kpi-val is-text">${halfLifeText}</strong>
          <small class="sr-kpi-sub">${esc(item.frequency || '日线截面评估')}</small>
        </div>
      </div>`;
    }

    const cp = item.custom_period || {};
    const p25 = item.period_2025 || {};
    const p26 = item.period_2026 || {};
    const p25Ann = p25.annualized_return_pct ?? item.cagr_2025_pct;
    const p25Cum = p25.cumulative_return_pct ?? p25Ann;
    const p26Ann = p26.annualized_return_pct ?? item.cagr_2026_pct;
    const p26Cum = p26.cumulative_return_pct ?? p26Ann;

    let fullCum = cp.cumulative_return_pct;
    if (!Number.isFinite(Number(fullCum)) && Number.isFinite(Number(p25Cum)) && Number.isFinite(Number(p26Cum))) {
      fullCum = ((1 + Number(p25Cum) / 100) * (1 + Number(p26Cum) / 100) - 1) * 100;
    }
    let fullAnn = cp.annualized_return_pct;
    if (!Number.isFinite(Number(fullAnn))) {
      const td = Number(p25.trading_days || 243) + Number(p26.trading_days || 225);
      if (Number.isFinite(Number(fullCum)) && td > 0) {
        fullAnn = (Math.pow(Math.max(0.01, 1 + Number(fullCum) / 100), 252 / td) - 1) * 100;
      } else {
        fullAnn = p25Ann;
      }
    }
    const sharpeVal = cp.sharpe_ratio ?? item.sharpe ?? p25.sharpe_ratio;
    const maxDdVal = cp.max_drawdown_pct ?? item.max_drawdown_pct ?? Math.max(Number(p25.max_drawdown_pct || 0), Number(p26.max_drawdown_pct || 0));

    return `<div class="sr-kpi-grid">
      <div class="sr-kpi-tile is-highlight">
        <span class="sr-kpi-label">2025–2026累计收益</span>
        <strong class="sr-kpi-val ${Number(fullCum) >= 0 ? 'is-pos' : 'is-neg'}">${sPct(fullCum)}</strong>
        <small class="sr-kpi-sub">2025全年 ${sPct(p25Cum)}</small>
      </div>
      <div class="sr-kpi-tile">
        <span class="sr-kpi-label">年化收益</span>
        <strong class="sr-kpi-val ${Number(fullAnn) >= 0 ? 'is-pos' : 'is-neg'}">${sPct(fullAnn)}</strong>
        <small class="sr-kpi-sub">2026样本外 ${sPct(p26Ann)}</small>
      </div>
      <div class="sr-kpi-tile">
        <span class="sr-kpi-label">最大回撤</span>
        <strong class="sr-kpi-val">${fmt(Math.abs(Number(maxDdVal)), 2)}%</strong>
        <small class="sr-kpi-sub">2025年化 ${sPct(p25Ann)}</small>
      </div>
      <div class="sr-kpi-tile">
        <span class="sr-kpi-label">夏普比率</span>
        <strong class="sr-kpi-val">${fmt(Number(sharpeVal), 2)}</strong>
        <small class="sr-kpi-sub">2026累计 ${sPct(p26Cum)}</small>
      </div>
    </div>`;
  }

  function renderSimulationSummaryCard(item, isPrimary = false) {
    if (!item) return '<p class="empty-state">未找到匹配的因子或策略，请调整上方搜索关键词或筛选条件。</p>';
    const isFactorItem = item.item_kind === 'factor';
    const isCollected = Boolean(item.collected);
    const hasUpdate = Boolean(isCollected && item.update_available);
    const isModified = Boolean(isCollected && item.user_modified);
    const marketItemId = item.market_id || item.strategy_id;
    const displayPath = isCollected
      ? cleanDisplayRelPath(item.user_relative_path || item.relative_path)
      : '';

    const points = Array.isArray(item.points) && item.points.length ? item.points : [
      { index: '01', title: '核心触发与买卖机制', submeta: `适用市场：${(item.markets || []).join(' / ')}`, body: item.signal || item.thesis },
      { index: '02', title: '专属风控与止损保护门', submeta: '默认万一免五 (2 bps) · 10% 波段硬止损', body: item.risk || '' },
      { index: '03', title: '实盘回测表现与基准对照', submeta: `2025年化 ${sPct(item.cagr_2025_pct)} | 2026样本外 ${sPct(item.cagr_2026_pct)}`, body: `夏普比率 ${fmt(item.sharpe)}，最大回撤 ${fmt(item.max_drawdown_pct)}%。` },
      { index: '04', title: '策略优势与失效场景边界', submeta: displayPath || item.cluster_label || '', body: `优势：${item.advantage || ''}；失效边界：${item.failure || ''}` }
    ];
    const normalizedRoute = isFactorItem
      ? 'strategy'
      : (item.target_route === 'skillbacktest' || !item.target_route ? 'models' : item.target_route === 'factorskillbt' ? 'strategy' : item.target_route);
    const routeLabel = normalizedRoute === 'strategy' ? '▶ 前往因子回测' : '▶ 前往策略回测';

    const watched = getWatchedEntry(item);
    const isConfigOpen = isCollected && openWatchConfigId === item.strategy_id;
    const itemRec = (item.recommended_params && typeof item.recommended_params === 'object') ? item.recommended_params : {};
    const itemEp = (item.execution_policy && typeof item.execution_policy === 'object') ? item.execution_policy : {};
    const defCash = watched ? Number(watched.initial_cash || 100000) : 100000;
    const recStop = Number(itemRec.stop_loss_pct ?? itemEp.stop_loss_pct);
    const defStop = watched ? Number(watched.stop_loss_pct || 10) : (Number.isFinite(recStop) && recStop >= 0.5 ? recStop : 10.0);
    const defFee = watched ? Number(watched.fee_bps || 2) : 2.0;
    const defInterval = watched ? (watched.check_interval || '实时 5 秒级盯盘') : '实时 5 秒级盯盘';
    const defRebDays = Math.max(1, Math.round(Number(watched?.rebalance_days ?? watched?.watch_config?.rebalance_days ?? itemRec.rebalance_days ?? itemEp.rebalance_days ?? 5) || 5));
    const defTiming = String(watched?.execution_timing || watched?.watch_config?.execution_timing || itemRec.execution_timing || itemEp.execution_timing || 'pre_close');
    const abSum = (item.ablation_summary && typeof item.ablation_summary === 'object') ? item.ablation_summary : null;
    const isMaxReturnTuned = item.tuning_status === 'max_return_tuned' || Boolean(abSum);
    const tunedRetPct = Number(abSum?.tuned_metrics?.period_full?.total_return_pct);
    const topSensParams = (Array.isArray(abSum?.top_sensitive_params) ? abSum.top_sensitive_params : []).slice(0, 3).map(x => String(x?.parameter || '').trim()).filter(Boolean);
    const srTuningBadgeHtml = !isFactorItem && isMaxReturnTuned
      ? `<div class="qbt-tuning-strip" style="margin:4px 0 8px">
          <span class="qbt-tuning-pill is-tuned">✨ 已自动消融调优 · 最高收益版${Number.isFinite(tunedRetPct) ? ` (${tunedRetPct >= 0 ? '+' : ''}${tunedRetPct.toFixed(1)}%)` : ''}</span>
          ${topSensParams.length ? `<span class="qbt-tuning-pill is-sens">Top敏感: ${esc(topSensParams.join(' / '))}</span>` : ''}
          ${defTiming === 'pre_close' ? '<span class="qbt-tuning-pill is-timing">🕒 停盘前15分钟 14:45 调仓</span>' : ''}
        </div>`
      : '';

    const watchDrawerHtml = isConfigOpen ? `<div class="sr-watch-config-drawer" data-sr-watch-drawer="${esc(item.strategy_id)}">
      <div class="sr-watch-config-head">
        <h4>⚡ 配置「${esc(item.title)}」自动盯盘（已启用 ${watchMap.size} / ${MAX_WATCH_LIMIT}）</h4>
      </div>
      ${srTuningBadgeHtml}
      <div class="sr-watch-config-grid">
        <label>初始资金量（元）
          <input type="number" data-watch-cash value="${esc(defCash)}" min="1000" max="1000000000" step="1000">
        </label>
        <label>波段硬止损阈值 (%)
          <input type="number" data-watch-stop value="${esc(defStop)}" min="0.5" max="50" step="0.5">
        </label>
        <label>调仓周期（交易日）
          <input type="number" data-watch-rebalance value="${esc(defRebDays)}" min="1" max="60" step="1">
        </label>
        <label>调仓执行时机
          <select data-watch-timing>
            <option value="pre_close" ${defTiming !== 'next_open' ? 'selected' : ''}>停盘前15分钟 14:45 调仓 (推荐)</option>
            <option value="next_open" ${defTiming === 'next_open' ? 'selected' : ''}>次日 09:30 开盘调仓</option>
          </select>
        </label>
        <label>自动盯盘检查频率
          <select data-watch-interval>
            ${['实时 5 秒级盯盘', '15 分钟 K 线盯盘', '日线收盘盯盘'].map(opt => `<option value="${esc(opt)}" ${defInterval === opt ? 'selected' : ''}>${esc(opt)}</option>`).join('')}
          </select>
        </label>
      </div>
      <div class="sr-watch-notify-box" data-sr-notify-status-box>
        ${renderWatchNotifyStatusInner()}
      </div>
      <details class="sr-init-holdings-details">
        <summary>📦 录入已有初始底仓（可选 · 默认 100% 纯现金 0 持仓起步）</summary>
        <div class="sr-init-holdings-body">
          <p class="wf-hint-text" style="margin:4px 0 8px">若实盘已持有该策略标的，可录入底仓明细（首日按成本价计入市值）；不填则默认 100% 纯现金起步。</p>
          <div class="sr-init-pos-list" data-init-pos-list></div>
          <button type="button" class="secondary-button sr-add-init-pos-btn" data-add-init-pos>+ 添加一笔底仓</button>
        </div>
      </details>
      <div class="sr-watch-config-actions">
        <span class="wf-hint-text" data-watch-msg>基于本地副本独立盯盘 · 双边成本 ${fmt(defFee, 1)} bps</span>
        <button type="button" class="secondary-button" data-sr-watch-cancel="${esc(item.strategy_id)}">取消</button>
        <button type="button" class="primary-button" data-sr-watch-confirm="${esc(item.strategy_id)}">${watched ? '保存盯盘配置' : '确认启动盯盘'}</button>
      </div>
    </div>` : '';

    const kindBadgeText = isFactorItem ? '选股因子' : isClassicTemplate(item) ? '经典模板' : (item.is_daily_recommended ? '每日推荐' : '官方策略');
    const kindBadgeClass = isFactorItem ? 'is-factor' : isClassicTemplate(item) ? 'is-classic' : (item.is_daily_recommended ? 'is-daily' : 'is-official');
    const statusBadgesHtml = isCollected
      ? `<span class="sr-collected-badge">✓ 已收藏</span>
         ${isModified ? '<span class="sr-modified-badge">本地已编辑</span>' : ''}
         ${hasUpdate ? `<span class="sr-update-badge">有更新 ${esc(item.official_version)}</span>` : ''}`
      : '';

    const actionsHtml = !isCollected
      ? `<div class="sr-sim-action-btns sr-card-actions-primary-only">
          <button type="button" class="primary-button sr-cta-primary" data-sr-collect="${esc(marketItemId)}" data-sr-kind="${esc(item.item_kind || 'strategy')}">⭐ 收藏并使用</button>
        </div>`
      : `<div class="sr-sim-action-btns">
          <button type="button" class="primary-button sr-cta-primary" data-sr-open-backtest="${esc(isFactorItem ? ('skill::' + (item.user_skill_id || item.strategy_id)) : (item.user_strategy_id || item.strategy_id))}" data-sr-route="${esc(normalizedRoute)}">${esc(routeLabel)}</button>
          <div class="sr-card-secondary-btns">
            ${!isFactorItem ? `<button type="button" class="secondary-button sr-cta-secondary" data-sr-watch-open="${esc(item.strategy_id)}">${watched ? '⚙️ 盯盘设置' : '⚡ 启动盯盘'}</button>` : ''}
            ${!isFactorItem && watched ? `<button type="button" class="secondary-button sr-cta-secondary" data-sr-goto-overview>查看盯盘</button>` : ''}
            ${hasUpdate ? `<button type="button" class="secondary-button sr-cta-secondary" data-sr-sync-update="${esc(marketItemId)}">↻ 同步更新</button>` : ''}
            ${item.user_skill_dir_name ? `<button type="button" class="secondary-button sr-cta-secondary" data-sr-open-skill="${esc(item.user_skill_dir_name)}" data-sr-skill-cat="${isFactorItem ? 'factor_skill' : 'strategy_skill'}">查看 Skill</button>` : ''}
          </div>
        </div>`;

    const marketsList = Array.isArray(item.markets) ? item.markets.filter(Boolean) : [];
    const accentColor = item.cluster_color || (isFactorItem ? '#10b981' : '#38bdf8');
    const summaryPitch = item.lead || item.thesis || '';
    return `<article class="simulation-summary-card sr-product-card ${isPrimary ? 'is-primary-selected' : ''} ${isConfigOpen ? 'is-drawer-open' : ''}" data-sr-card-id="${esc(item.strategy_id)}" data-sr-collected="${isCollected ? '1' : '0'}" style="--sr-accent:${esc(accentColor)}">
      <div class="sr-card-accent-bar" aria-hidden="true"></div>
      <div class="sr-card-inner">
        <div class="sr-card-head">
          <div class="sr-card-badge-row">
            <span class="sr-kind-badge ${kindBadgeClass}">${esc(kindBadgeText)}</span>
            ${statusBadgesHtml}
            ${watched ? `<span class="sr-watch-running-badge">🟢 盯盘中 · ¥${fmt(watched.initial_cash, 0)}</span>` : ''}
          </div>
          <h3 class="sr-card-title" title="${esc(item.title)}">${esc(item.title)}</h3>
          <div class="sr-card-tags">
            ${item.cluster_label ? `<span class="sr-cluster-tag"><span class="sr-cluster-dot" style="background:${esc(accentColor)}"></span>${esc(item.cluster_label)}</span>` : ''}
            ${marketsList.map(m => `<span class="sim-summary-target">${esc(m)}</span>`).join('')}
          </div>
        </div>
        ${buildUnifiedMetricsHtml(item)}
        ${srTuningBadgeHtml}
        <p class="sim-summary-lead sr-card-pitch" title="${esc(summaryPitch)}">${esc(summaryPitch)}</p>
        <details class="sr-card-rules-details">
          <summary>${isFactorItem ? '查看因子定义与门禁细则' : '查看买卖规则与仓位细则'}</summary>
          <div class="sim-nested-points-grid">
            ${points.map(pt => `<article class="sim-nested-point-card">
              <div class="sim-point-head">
                <span class="sim-point-index">${esc(pt.index)}</span>
                <h5>${esc(pt.title)}</h5>
              </div>
              <p class="sim-point-submeta">${esc(pt.submeta)}</p>
              <p class="sim-point-body">${esc(pt.body)}</p>
            </article>`).join('')}
          </div>
        </details>
        <div class="sr-card-footer">
          ${actionsHtml}
        </div>
        ${watchDrawerHtml}
      </div>
    </article>`;
  }

  function renderScatterSvg(filtered) {
    const strategyUniverse = getTabBaseItems('strategy');
    const matchedIds = new Set(filtered.map(x => x.strategy_id));
    const coordMap = computeCurrentCoords(strategyUniverse);
    const contours = buildClusterContours(strategyUniverse, coordMap);

    const contourSvg = contours.map(c => {
      const isClusterActive = !activeCluster || activeCluster === c.key;
      const opacity = isClusterActive ? 1 : 0.25;
      const edges = [];
      for (let i = 0; i < c.members.length; i++) {
        const a = c.members[i];
        const b = c.members[(i + 1) % c.members.length];
        if (a && b && a !== b) {
          const pa = coordMap.get(a.strategy_id) || { x: a.scatter_x, y: a.scatter_y };
          const pb = coordMap.get(b.strategy_id) || { x: b.scatter_x, y: b.scatter_y };
          edges.push(`<line class="sr-cluster-edge" x1="${pa.x}" y1="${pa.y}" x2="${pb.x}" y2="${pb.y}" stroke="${esc(c.color)}" stroke-opacity="${isClusterActive ? 0.46 : 0.12}" stroke-width="1.75" stroke-dasharray="4 4"/>`);
        }
      }
      const badgeY = Math.max(46, c.cy - c.ry - 10);
      return `<g class="sr-cluster-group" style="opacity:${opacity}">
        <ellipse cx="${c.cx.toFixed(1)}" cy="${c.cy.toFixed(1)}" rx="${c.rx.toFixed(1)}" ry="${c.ry.toFixed(1)}" fill="${esc(c.color)}" fill-opacity="0.08" stroke="${esc(c.color)}" stroke-opacity="0.48" stroke-width="1.65" stroke-dasharray="6 4"/>
        ${edges.join('')}
        <g class="sr-cluster-anchor" data-sr-cluster-anchor="${esc(c.key)}" tabindex="0" role="button" aria-label="筛选策略簇 ${esc(c.label)}">
          <rect class="sr-cluster-badge-rect" x="${(c.cx - 88).toFixed(1)}" y="${badgeY.toFixed(1)}" width="176" height="24" rx="12" fill="var(--panel-2)" stroke="${esc(c.color)}" stroke-width="1.6"/>
          <text x="${c.cx.toFixed(1)}" y="${(badgeY + 16).toFixed(1)}" text-anchor="middle" fill="var(--text)" font-size="11" font-weight="700">${esc(c.label)} (${c.members.length})</text>
        </g>
      </g>`;
    }).join('');

    const nodesSvg = strategyUniverse.map(it => {
      const matched = matchedIds.has(it.strategy_id);
      const selected = it.strategy_id === selectedId;
      const pt = coordMap.get(it.strategy_id) || { x: Number(it.scatter_x || 500), y: Number(it.scatter_y || 260) };
      const x = pt.x;
      const y = pt.y;
      const color = it.cluster_color || '#38bdf8';
      const r = Math.max(7, Math.min(12, 6.5 + Number(it.sharpe || 1) * 1.6));
      const shortTitle = it.title.length > 16 ? it.title.slice(0, 15) + '…' : it.title;
      return `<g class="sr-scatter-node ${matched ? '' : 'is-muted'} ${selected ? 'is-selected' : ''}" data-sr-node="${esc(it.strategy_id)}" transform="translate(${x},${y})" tabindex="${matched ? '0' : '-1'}" role="button" aria-label="${esc(it.title)}">
        ${selected ? `<circle class="sr-node-pulse" r="${(r + 10).toFixed(1)}" fill="none" stroke="${esc(color)}" stroke-width="2" stroke-dasharray="3 3"/>` : ''}
        <circle class="sr-node-halo" r="${(r + 5).toFixed(1)}" fill="${esc(color)}" fill-opacity="${selected ? '0.32' : '0.16'}" stroke="${esc(color)}" stroke-opacity="${selected ? '0.9' : '0.45'}" stroke-width="${selected ? '1.8' : '1.1'}"/>
        <circle class="sr-node-dot" r="${r.toFixed(1)}" fill="${esc(color)}" stroke="var(--panel)" stroke-width="${selected ? '2.4' : '1.5'}"/>
        <text class="sr-node-label" x="0" y="${(r + 14).toFixed(1)}" text-anchor="middle">${esc(shortTitle)}</text>
      </g>`;
    }).join('');

    let axesHtml = '';
    if (scatterMode === 'manifold') {
      // 6维正交单一含义策略空间 -> Isomap 流形学习二维投影（流形潜空间无需坐标轴刻度）
      axesHtml = `
        <rect x="85" y="36" width="855" height="436" rx="10" fill="none" stroke="var(--line)" stroke-width="1.2" stroke-dasharray="5 5"/>
        <line x1="85" y1="254" x2="940" y2="254" stroke="var(--line)" stroke-width="0.8" stroke-opacity="0.5" stroke-dasharray="3 5"/>
        <line x1="512" y1="36" x2="512" y2="472" stroke="var(--line)" stroke-width="0.8" stroke-opacity="0.5" stroke-dasharray="3 5"/>
        <text x="512" y="498" text-anchor="middle" fill="var(--muted)" font-size="11.5" font-weight="600">流形潜空间维度 1 · Isomap Geodesic Manifold Dim 1（由 6 个正交单一含义特征流形降维生成 · 无刻度）</text>
        <text x="32" y="254" text-anchor="middle" fill="var(--muted)" font-size="11.5" font-weight="600" transform="rotate(-90 32 254)">流形潜空间维度 2 · Isomap Manifold Dim 2（无刻度）</text>
      `;
    } else {
      // 正交单维坐标轴视图（每个轴仅代表单一正交含义，带精确坐标轴刻度与网格线）
      const b = coordMap._bounds || { minX: 0, maxX: 1, minY: 0, maxY: 1, axX: SINGLE_AXES[0], axY: SINGLE_AXES[2] };
      const xTicks = [];
      const yTicks = [];
      const tickCount = 5;
      for (let i = 0; i <= tickCount; i++) {
        const frac = i / tickCount;
        const xv = b.minX + frac * (b.maxX - b.minX);
        const xp = 125 + frac * 780;
        const xLabel = (b.maxX - b.minX) <= 2 ? xv.toFixed(2) : xv.toFixed(1) + (b.axX.unit || '');
        xTicks.push(`
          <line x1="${xp.toFixed(1)}" y1="75" x2="${xp.toFixed(1)}" y2="440" stroke="var(--line)" stroke-width="0.7" stroke-opacity="0.45" stroke-dasharray="3 3"/>
          <line x1="${xp.toFixed(1)}" y1="440" x2="${xp.toFixed(1)}" y2="446" stroke="var(--text)" stroke-width="1.3"/>
          <text x="${xp.toFixed(1)}" y="462" text-anchor="middle" fill="var(--text)" font-size="11" font-weight="600">${esc(xLabel)}</text>
        `);
        const yv = b.minY + frac * (b.maxY - b.minY);
        const yp = 440 - frac * 365;
        const yLabel = (b.maxY - b.minY) <= 2 ? yv.toFixed(2) : yv.toFixed(1) + (b.axY.unit || '');
        yTicks.push(`
          <line x1="125" y1="${yp.toFixed(1)}" x2="905" y2="${yp.toFixed(1)}" stroke="var(--line)" stroke-width="0.7" stroke-opacity="0.45" stroke-dasharray="3 3"/>
          <line x1="119" y1="${yp.toFixed(1)}" x2="125" y2="${yp.toFixed(1)}" stroke="var(--text)" stroke-width="1.3"/>
          <text x="113" y="${(yp + 4).toFixed(1)}" text-anchor="end" fill="var(--text)" font-size="11" font-weight="600">${esc(yLabel)}</text>
        `);
      }
      axesHtml = `
        ${xTicks.join('')}
        ${yTicks.join('')}
        <line x1="125" y1="440" x2="915" y2="440" stroke="var(--text)" stroke-width="1.5"/>
        <line x1="125" y1="65" x2="125" y2="440" stroke="var(--text)" stroke-width="1.5"/>
        <text x="515" y="496" text-anchor="middle" fill="var(--text)" font-size="12" font-weight="700">X 正交单维：${esc(b.axX.label)}</text>
        <text x="38" y="255" text-anchor="middle" fill="var(--text)" font-size="12" font-weight="700" transform="rotate(-90 38 255)">Y 正交单维：${esc(b.axY.label)}</text>
      `;
    }

    return `<svg id="srScatterSvg" viewBox="${viewBoxState.x} ${viewBoxState.y} ${viewBoxState.w} ${viewBoxState.h}" role="img" aria-label="可回测策略二维散点分布图">
      <defs>
        <pattern id="srScatterGrid" width="40" height="40" patternUnits="userSpaceOnUse">
          <path class="sr-scatter-grid-path" d="M 40 0 L 0 0 0 40" fill="none" stroke="var(--line)" stroke-width="0.75" stroke-opacity="0.5"/>
        </pattern>
      </defs>
      <rect x="-500" y="-500" width="2200" height="1600" fill="url(#srScatterGrid)"/>
      ${axesHtml}
      <g id="srScatterContours">${contourSvg}</g>
      <g id="srScatterNodes">${nodesSvg}</g>
    </svg>`;
  }

  function renderKindPills(container) {
    if (!container) return;
    const isStrategy = activeMarketTab === 'strategy';
    const tabItems = getTabBaseItems(activeMarketTab);
    const collectedCount = tabItems.filter(x => x.collected).length;
    if (isStrategy) {
      const officialStratCount = tabItems.filter(x => !isClassicTemplate(x)).length;
      const classicStratCount = tabItems.filter(x => isClassicTemplate(x)).length;
      container.innerHTML = `
        <button type="button" class="fl-filter-pill ${activeKind === 'all' ? 'active' : ''}" data-sr-kind-pill="all" aria-pressed="${activeKind === 'all' ? 'true' : 'false'}"><span>全部策略</span><b>${tabItems.length}</b></button>
        <button type="button" class="fl-filter-pill ${activeKind === 'official_strategy' ? 'active' : ''}" data-sr-kind-pill="official_strategy" aria-pressed="${activeKind === 'official_strategy' ? 'true' : 'false'}"><span>官方策略</span><b>${officialStratCount}</b></button>
        <button type="button" class="fl-filter-pill ${activeKind === 'classic_strategy' ? 'active' : ''}" data-sr-kind-pill="classic_strategy" aria-pressed="${activeKind === 'classic_strategy' ? 'true' : 'false'}"><span>经典模板</span><b>${classicStratCount}</b></button>
        <button type="button" class="fl-filter-pill ${activeKind === 'collected' ? 'active' : ''}" data-sr-kind-pill="collected" aria-pressed="${activeKind === 'collected' ? 'true' : 'false'}"><span>✓ 已收藏</span><b data-sr-collected-count>${collectedCount}</b></button>
      `;
    } else {
      container.innerHTML = `
        <button type="button" class="fl-filter-pill ${activeKind === 'all' ? 'active' : ''}" data-sr-kind-pill="all" aria-pressed="${activeKind === 'all' ? 'true' : 'false'}"><span>全部因子</span><b>${tabItems.length}</b></button>
        <button type="button" class="fl-filter-pill ${activeKind === 'collected' ? 'active' : ''}" data-sr-kind-pill="collected" aria-pressed="${activeKind === 'collected' ? 'true' : 'false'}"><span>✓ 已收藏</span><b data-sr-collected-count>${collectedCount}</b></button>
      `;
    }
    container.querySelectorAll('[data-sr-kind-pill]').forEach(btn => {
      btn.onclick = () => {
        activeKind = btn.dataset.srKindPill || 'all';
        updateView();
      };
    });
  }

  function renderScatterIfOpen(filtered) {
    if (!host) return;
    const scatterDrawer = host.querySelector('[data-sr-scatter-drawer]');
    const scatterStage = host.querySelector('[data-sr-scatter-stage]');
    const scatterCanvas = host.querySelector('[data-sr-scatter-canvas]');
    if (!scatterDrawer) return;
    const isStrategyTab = activeMarketTab === 'strategy';
    scatterDrawer.hidden = !isStrategyTab;
    if (!isStrategyTab && scatterDrawer.open) {
      scatterDrawer.open = false;
    }
    if (isStrategyTab && scatterDrawer.open && scatterStage && scatterCanvas) {
      scatterCanvas.innerHTML = renderScatterSvg(filtered);
      bindScatterInteractions(scatterStage, filtered);
    } else if (scatterCanvas && scatterCanvas.innerHTML) {
      scatterCanvas.innerHTML = '';
    }
  }

  function updateView() {
    if (!host) return;
    const isStrategyTab = activeMarketTab === 'strategy';
    const tabItems = getTabBaseItems(activeMarketTab);
    const strategyCount = getTabBaseItems('strategy').length;
    const factorCount = getTabBaseItems('factor').length;
    const filtered = getFilteredStrategies();

    // Update top-level Strategy / Factor Market segmented tabs
    host.querySelectorAll('[data-sr-market-tab]').forEach(btn => {
      const tab = btn.dataset.srMarketTab || 'strategy';
      const active = tab === activeMarketTab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    const stratTabCount = host.querySelector('[data-sr-tab-count="strategy"]');
    if (stratTabCount) stratTabCount.textContent = String(strategyCount);
    const factorTabCount = host.querySelector('[data-sr-tab-count="factor"]');
    if (factorTabCount) factorTabCount.textContent = String(factorCount);

    // Update sub-filter pills for current tab
    renderKindPills(host.querySelector('[data-sr-kind-pills]'));

    // Update strategy cluster pills row (strategy tab only; hidden in factor tab)
    const clusterRowEl = host.querySelector('[data-sr-cluster-row]');
    if (clusterRowEl) {
      clusterRowEl.hidden = !isStrategyTab;
    }
    host.querySelectorAll('[data-sr-cluster-pill]').forEach(btn => {
      const cKey = btn.dataset.srClusterPill || '';
      btn.classList.toggle('active', cKey === activeCluster);
      btn.setAttribute('aria-pressed', cKey === activeCluster ? 'true' : 'false');
    });

    const matchBadge = host.querySelector('[data-sr-match-count]');
    if (matchBadge) {
      const colCnt = tabItems.filter(x => x.collected).length;
      const updCnt = tabItems.filter(x => x.collected && x.update_available).length;
      matchBadge.textContent = `命中 ${filtered.length} / ${tabItems.length} 项 · 已收藏 ${colCnt} 项${updCnt ? `（${updCnt} 项可更新）` : ''}`;
    }

    // Update Auto-Watch status bar at the top (shown on strategy tab when active watch items exist)
    const watchBarEl = host.querySelector('[data-sr-watch-bar]');
    if (watchBarEl) {
      const watchArr = Array.from(watchMap.values());
      if (!watchArr.length || !isStrategyTab) {
        watchBarEl.hidden = true;
        watchBarEl.innerHTML = '';
      } else {
        watchBarEl.hidden = false;
        watchBarEl.innerHTML = `<div class="sr-watch-bar-left">
          <span class="sr-watch-count-pill">🟢 自动盯盘 ${watchArr.length}/${MAX_WATCH_LIMIT}</span>
          ${watchArr.map(w => `<span class="sr-watch-active-tag"><b>${esc(w.title || w.name)}</b> · ¥${fmt(Number(w.initial_cash || 100000), 0)}</span>`).join('')}
        </div>
        <button type="button" class="secondary-button sr-notify-link-btn" data-sr-bar-goto-overview>前往总览查看 (${watchArr.length})</button>`;
        const barGoto = watchBarEl.querySelector('[data-sr-bar-goto-overview]');
        if (barGoto) barGoto.onclick = () => window.navigateWorkspace?.('overview');
      }
    }

    // Lazy-render 6D scatter plot canvas ONLY when open on Strategy Market tab
    renderScatterIfOpen(filtered);
    host.querySelectorAll('[data-sr-scatter-mode]').forEach(btn => {
      const m = btn.dataset.srScatterMode;
      btn.classList.toggle('active', m === scatterMode);
      btn.setAttribute('aria-pressed', m === scatterMode ? 'true' : 'false');
    });
    const orthoControls = host.querySelector('[data-sr-ortho-controls]');
    if (orthoControls) orthoControls.hidden = scatterMode !== 'orthogonal_2d';

    // Update Product Card Grid
    const detailHost = host.querySelector('[data-sr-selected-cards]');
    if (detailHost) {
      if (!filtered.length) {
        detailHost.innerHTML = '<div class="empty-state">当前筛选条件下没有匹配项，请点击「重置」查看全部策略与因子。</div>';
      } else {
        detailHost.innerHTML = `<div class="sr-cards-grid">
          ${filtered.map(it => renderSimulationSummaryCard(it, Boolean(selectedId && it.strategy_id === selectedId))).join('')}
        </div>`;
      }

      detailHost.querySelectorAll('[data-sr-collect]').forEach(btn => {
        btn.onclick = async () => {
          const mid = btn.dataset.srCollect;
          const kind = btn.dataset.srKind || 'strategy';
          const origLabel = btn.textContent;
          btn.disabled = true;
          btn.textContent = '正在收藏到本地…';
          try {
            const r = await fetch('/api/factor-strategy-market/collect', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ item_id: mid, item_kind: kind }),
            });
            const d = await r.json();
            if (!r.ok || !d.ok) throw new Error(d.error || '收藏失败');
            if (d.item) {
              const idx = allStrategies.findIndex(x => (x.market_id || x.strategy_id) === mid || x.strategy_id === d.item.strategy_id);
              if (idx >= 0) allStrategies[idx] = { ...allStrategies[idx], ...d.item };
            }
            prefetchedRefData = null;
            marketDataHydrated = false;
            window.BacktestWorkflow?.invalidateSkillCat?.();
            window.dispatchEvent(new CustomEvent('rooftop:market-item-collected', { detail: d }));
            window.showToast?.(`已收藏「${d.title || mid}」，已在本地生成同名副本并解锁回测与自动盯盘`);
            updateView();
          } catch (err) {
            window.showToast?.(err.message || '收藏失败');
            btn.disabled = false;
            btn.textContent = origLabel;
          }
        };
      });

      detailHost.querySelectorAll('[data-sr-sync-update]').forEach(btn => {
        btn.onclick = async () => {
          const mid = btn.dataset.srSyncUpdate;
          const item = allStrategies.find(x => (x.market_id || x.strategy_id) === mid);
          if (!item) return;
          const watched = getWatchedEntry(item);
          if (item.user_modified || watched) {
            const reason = item.user_modified && watched
              ? '该策略已在本地编辑且正在自动盯盘运行中'
              : item.user_modified
              ? '该内容已在本地做过编辑修改'
              : '该策略当前正在自动盯盘运行中';
            const ok = window.confirm(`${reason}。\n确认使用官方最新版 (${item.official_version}) 更新本地同名副本「${item.title}」吗？`);
            if (!ok) return;
          }
          const origLabel = btn.textContent;
          btn.disabled = true;
          btn.textContent = '正在更新到本地…';
          try {
            const r = await fetch('/api/factor-strategy-market/sync-update', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ item_id: mid }),
            });
            const d = await r.json();
            if (!r.ok || !d.ok) throw new Error(d.error || '同步更新失败');
            if (d.item) {
              const idx = allStrategies.findIndex(x => (x.market_id || x.strategy_id) === mid || x.strategy_id === d.item.strategy_id);
              if (idx >= 0) allStrategies[idx] = { ...allStrategies[idx], ...d.item };
            }
            prefetchedRefData = null;
            marketDataHydrated = false;
            window.BacktestWorkflow?.invalidateSkillCat?.();
            window.dispatchEvent(new CustomEvent('rooftop:market-item-collected', { detail: d }));
            window.showToast?.(`已将「${d.title || item.title}」同步至官方最新版 (${item.official_version})`);
            updateView();
          } catch (err) {
            window.showToast?.(err.message || '同步更新失败');
            btn.disabled = false;
            btn.textContent = origLabel;
          }
        };
      });

      detailHost.querySelectorAll('[data-sr-watch-drawer]').forEach(drawer => {
        bindDrawerDynamicControls(drawer);
      });

      detailHost.querySelectorAll('[data-sr-watch-open]').forEach(btn => {
        btn.onclick = async () => {
          const sid = btn.dataset.srWatchOpen;
          const item = allStrategies.find(x => x.strategy_id === sid);
          if (!item || !item.collected) {
            window.showToast?.('请先点击「收藏并使用」后再启动自动盯盘');
            return;
          }
          const watched = getWatchedEntry(item);
          if (!watched && watchMap.size >= MAX_WATCH_LIMIT) {
            alert(`最多可同时选择 ${MAX_WATCH_LIMIT} 个策略进行自动盯盘！请先前往「总览 → 运行中的策略」归档停止部分策略。`);
            return;
          }
          const willOpen = openWatchConfigId !== sid;
          openWatchConfigId = willOpen ? sid : '';
          updateView();
          if (willOpen) {
            await refreshMailNotifyStatus();
            if (openWatchConfigId === sid && host) {
              const liveDrawer = host.querySelector(`[data-sr-watch-drawer="${sid}"]`);
              const notifyBox = liveDrawer?.querySelector('[data-sr-notify-status-box]');
              if (notifyBox) {
                const typedEmail = (notifyBox.querySelector('[data-watch-quick-email]')?.value || '').trim();
                notifyBox.innerHTML = renderWatchNotifyStatusInner(typedEmail);
                bindDrawerDynamicControls(liveDrawer);
              }
            }
          }
        };
      });

      detailHost.querySelectorAll('[data-sr-watch-cancel]').forEach(btn => {
        btn.onclick = () => {
          openWatchConfigId = '';
          updateView();
        };
      });

      detailHost.querySelectorAll('[data-sr-goto-overview]').forEach(btn => {
        btn.onclick = () => window.navigateWorkspace?.('overview');
      });

      detailHost.querySelectorAll('[data-sr-watch-confirm]').forEach(btn => {
        btn.onclick = async () => {
          const sid = btn.dataset.srWatchConfirm;
          const item = allStrategies.find(x => x.strategy_id === sid);
          if (!item || !item.collected) return;
          const watched = getWatchedEntry(item);
          if (!watched && watchMap.size >= MAX_WATCH_LIMIT) {
            alert(`最多可同时选择 ${MAX_WATCH_LIMIT} 个策略进行自动盯盘！`);
            return;
          }
          const targetWatchSid = item.user_strategy_id || item.strategy_id;
          const drawer = detailHost.querySelector(`[data-sr-watch-drawer="${sid}"]`);
          const msgEl = drawer?.querySelector('[data-watch-msg]');
          const showDrawerError = errMsg => {
            if (msgEl) {
              msgEl.textContent = errMsg;
              msgEl.classList.add('is-error');
            }
            window.showToast?.(errMsg);
          };

          const rawCash = Number(drawer?.querySelector('[data-watch-cash]')?.value || 100000);
          const rawStop = Number(drawer?.querySelector('[data-watch-stop]')?.value || 10.0);
          if (!Number.isFinite(rawCash) || rawCash < 1000 || rawCash > 1000000000) {
            showDrawerError('初始资金量须在 1,000 元至 10 亿元之间');
            return;
          }
          if (!Number.isFinite(rawStop) || rawStop < 0.5 || rawStop > 50) {
            showDrawerError('波段硬止损阈值须在 0.5% 至 50% 之间');
            return;
          }
          const cashVal = rawCash;
          const stopVal = rawStop;
          const intervalVal = drawer?.querySelector('[data-watch-interval]')?.value || '实时 5 秒级盯盘';
          const quickEmailInput = drawer?.querySelector('[data-watch-quick-email]');
          const quickEmail = (quickEmailInput?.value || '').trim();

          if (!mailNotifyStatus.any_channel_enabled && !EMAIL_RE.test(quickEmail)) {
            showDrawerError('尚未绑定盯盘通知渠道：请输入有效的接收通知邮箱（启动时自动绑定官方代发），或前往「盯盘通知设置」完成绑定');
            quickEmailInput?.focus?.();
            return;
          }
          if (quickEmail && !EMAIL_RE.test(quickEmail)) {
            showDrawerError('请输入单个有效的接收通知邮箱地址');
            quickEmailInput?.focus?.();
            return;
          }

          let initPosData;
          try {
            initPosData = collectDrawerInitialPositions(drawer, cashVal);
          } catch (valErr) {
            showDrawerError(valErr.message || '初始底仓参数有误');
            return;
          }

          const nowStr = new Date().toLocaleString('zh-CN', { hour12: false });
          const recP = (item.recommended_params && typeof item.recommended_params === 'object') ? item.recommended_params : {};
          const epP = (item.execution_policy && typeof item.execution_policy === 'object') ? item.execution_policy : {};
          const rebValRaw = Math.round(Number(drawer?.querySelector('[data-watch-rebalance]')?.value || recP.rebalance_days || epP.rebalance_days || 5));
          const rebVal = Number.isFinite(rebValRaw) && rebValRaw >= 1 ? Math.min(60, rebValRaw) : 5;
          const timingVal = drawer?.querySelector('[data-watch-timing]')?.value || recP.execution_timing || epP.execution_timing || 'pre_close';
          const reqBody = {
            strategy_id: targetWatchSid,
            title: item.title,
            cluster_label: item.cluster_label || item.paradigm_label,
            relative_path: item.user_relative_path || item.relative_path || '',
            initial_cash: cashVal,
            stop_loss_pct: stopVal,
            fee_bps: 2.0,
            bar_granularity: recP.bar_granularity || epP.bar_granularity || '1d',
            execution_timing: timingVal === 'next_open' ? 'next_open' : 'pre_close',
            rebalance_days: rebVal,
            check_interval: intervalVal,
            started_at: watched?.started_at || nowStr,
          };
          for (const tk of ['top_n', 'max_position_pct', 'max_exposure_pct', 'max_drawdown_pct', 'max_daily_loss_pct', 'take_profit_pct', 'trailing_stop_pct']) {
            const tv = recP[tk] ?? epP[tk];
            if (tv !== undefined && tv !== null && tv !== '') reqBody[tk] = Number(tv);
          }
          if (quickEmail) {
            reqBody.quick_bind_email = quickEmail;
          }
          if (initPosData.positions.length > 0 || initPosData.hasRowInputs || !watched) {
            reqBody.initial_positions = initPosData.positions;
          }

          btn.disabled = true;
          if (msgEl) msgEl.classList.remove('is-error');
          try {
            const r = await fetch('/api/overview/strategies/watch', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(reqBody),
            });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.error || '保存盯盘配置失败');
            if (quickEmail) {
              await refreshMailNotifyStatus();
            }
            const serverWatch = Array.isArray(d.watch_strategies) ? d.watch_strategies : (d.accounts || []);
            watchMap.clear();
            serverWatch.forEach(w => {
              const k = w.strategy_id || String(w.id || '').replace(/^watch-/, '');
              if (k) watchMap.set(k, w);
            });
            saveWatchListToStorage(Array.from(watchMap.values()));
            openWatchConfigId = '';
            window.showToast?.(`已启动「${item.title}」本地同名策略自动盯盘`);
            updateView();
            window.loadOverviewStrategies?.();
          } catch (err) {
            showDrawerError(err.message || '保存盯盘配置失败');
          } finally {
            btn.disabled = false;
          }
        };
      });

      detailHost.querySelectorAll('[data-sr-open-backtest]').forEach(btn => {
        btn.onclick = async () => {
          const sid = btn.dataset.srOpenBacktest;
          const rawRoute = btn.dataset.srRoute || 'models';
          const targetRoute = rawRoute === 'skillbacktest' ? 'models' : rawRoute === 'factorskillbt' ? 'strategy' : rawRoute;
          if (window.BacktestWorkflow?.presetSkill) {
            await window.BacktestWorkflow.presetSkill(sid, { autoRun: true, targetRoute });
          }
        };
      });
      detailHost.querySelectorAll('[data-sr-open-skill]').forEach(btn => {
        btn.onclick = () => {
          const skillId = btn.dataset.srOpenSkill;
          const cat = btn.dataset.srSkillCat || '';
          if (typeof window.openSkillInHub === 'function') {
            window.openSkillInHub(skillId, cat);
          } else {
            window.navigateWorkspace?.('skills', { skill: skillId, category: cat });
          }
        };
      });
      detailHost.querySelectorAll('[data-sr-preset-factor]').forEach(btn => {
        btn.onclick = () => {
          const method = btn.dataset.srPresetFactor;
          window.navigateWorkspace?.('strategy');
          window.BacktestWorkflow?.preset?.(method, null, method === 'factor_mix' ? { weights: { momentum_20d: 1, volatility_20d: 0.5, price_reversion_z20: 0, volume_acceleration_5d: 0 } } : {});
        };
      });
    }
  }

  function bindScatterInteractions(stageWrap, filtered) {
    const svg = stageWrap.querySelector('#srScatterSvg');
    const tip = host.querySelector('[data-sr-scatter-tip]');
    if (!svg) return;

    const applyViewBox = () => {
      svg.setAttribute('viewBox', `${viewBoxState.x.toFixed(1)} ${viewBoxState.y.toFixed(1)} ${viewBoxState.w.toFixed(1)} ${viewBoxState.h.toFixed(1)}`);
    };

    stageWrap.querySelectorAll('[data-sr-node]').forEach(nodeEl => {
      const sid = nodeEl.dataset.srNode;
      const item = allStrategies.find(x => x.strategy_id === sid);
      if (!item) return;

      nodeEl.onclick = e => {
        e.stopPropagation();
        selectedId = sid;
        updateView();
        const cardEl = host?.querySelector(`[data-sr-card-id="${sid}"]`);
        cardEl?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
      };
      nodeEl.onkeydown = e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          selectedId = sid;
          updateView();
          const cardEl = host?.querySelector(`[data-sr-card-id="${sid}"]`);
          cardEl?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
        }
      };
      nodeEl.onpointerenter = () => {
        if (!tip) return;
        tip.hidden = false;
        tip.innerHTML = `<strong>${esc(item.title)}</strong>
          <span>${esc(item.cluster_label)} · 2025年化 <b style="color:#31d6a0">+${fmt(item.cagr_2025_pct)}%</b> · 2026样本外 <b style="color:#31d6a0">+${fmt(item.cagr_2026_pct)}%</b> · 夏普 <b>${fmt(item.sharpe)}</b></span>
          <p>${esc(item.thesis)}</p>`;
      };
      nodeEl.onpointerleave = () => {
        if (tip) tip.hidden = true;
      };
    });

    stageWrap.querySelectorAll('[data-sr-cluster-anchor]').forEach(anchor => {
      anchor.onclick = e => {
        e.stopPropagation();
        const cKey = anchor.dataset.srClusterAnchor;
        activeCluster = activeCluster === cKey ? '' : cKey;
        const firstInCluster = allStrategies.find(x => !activeCluster || x.cluster === activeCluster);
        if (firstInCluster) selectedId = firstInCluster.strategy_id;
        updateView();
      };
    });

    svg.onwheel = e => {
      e.preventDefault();
      const factor = e.deltaY > 0 ? 1.12 : 0.88;
      const newW = Math.max(420, Math.min(1600, viewBoxState.w * factor));
      const newH = Math.max(220, Math.min(840, viewBoxState.h * factor));
      viewBoxState.x += (viewBoxState.w - newW) * 0.5;
      viewBoxState.y += (viewBoxState.h - newH) * 0.5;
      viewBoxState.w = newW;
      viewBoxState.h = newH;
      applyViewBox();
    };

    svg.onpointerdown = e => {
      if (e.button !== 0 || e.target.closest('[data-sr-node]') || e.target.closest('[data-sr-cluster-anchor]')) return;
      isPanning = true;
      panStart = { x: e.clientX, y: e.clientY, vx: viewBoxState.x, vy: viewBoxState.y };
      svg.classList.add('is-panning');
      svg.setPointerCapture?.(e.pointerId);
    };
    svg.onpointermove = e => {
      if (!isPanning) return;
      const rect = svg.getBoundingClientRect();
      const dx = (e.clientX - panStart.x) / Math.max(rect.width, 1) * viewBoxState.w;
      const dy = (e.clientY - panStart.y) / Math.max(rect.height, 1) * viewBoxState.h;
      viewBoxState.x = panStart.vx - dx;
      viewBoxState.y = panStart.vy - dy;
      applyViewBox();
    };
    const stopPan = () => {
      isPanning = false;
      svg.classList.remove('is-panning');
    };
    svg.onpointerup = stopPan;
    svg.onpointercancel = stopPan;
  }

  let prefetchedRefData = null;
  let prefetchedFactorData = null;
  let prefetchRefPromise = null;

  window.preloadStrategyReferences = () => {
    if (prefetchedRefData || prefetchRefPromise) return prefetchRefPromise || Promise.resolve(prefetchedRefData);
    prefetchRefPromise = fetch('/api/strategy-references', { cache: 'no-store' })
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (d) prefetchedRefData = d; return d; })
      .catch(() => null)
      .finally(() => { prefetchRefPromise = null; });
    return prefetchRefPromise;
  };

  window.loadStrategyReferences = async (opts = {}) => {
    const force = Boolean(opts && opts.force);
    host = document.getElementById('strategyrefsView');
    if (!host || loading) return;

    // Fast path: reuse mounted DOM & cached payload on tab revisit (zero extra network calls)
    if (!force && host.dataset.srMounted === '1' && prefetchedRefData && allStrategies.length) {
      updateView();
      return;
    }

    loading = true;
    const isEn = Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken = window.RoofTopUiLoading?.begin?.({
      view: 'strategyrefs',
      key: 'strategyrefs-load',
      label: isEn ? 'Loading Factor & Strategy Market…' : '正在加载因子&策略市场…',
      sublabel: isEn ? 'Syncing official strategies, factors & watch status' : '正在同步官方策略、选股因子与盯盘状态',
      maxMs: 26000,
    }) || 0;
    const ctrl = window.RoofTopViewAbort?.begin?.('strategyrefs');
    try {
      let apiData = !force && prefetchedRefData ? prefetchedRefData : null;
      if (!apiData) {
        try {
          const res = await fetch('/api/strategy-references', ctrl ? { cache: 'no-store', signal: ctrl.signal } : { cache: 'no-store' });
          const json = await res.json();
          if (res.ok) { apiData = json; prefetchedRefData = json; }
        } catch (fetchErr) {
          if (fetchErr?.name === 'AbortError') return;
          apiData = prefetchedRefData;
        }
      }

      const cached = loadUserLibraryFromStorage();
      let baseStrategies = [];
      let factorItems = [];
      if (apiData && Array.isArray(apiData.executable_strategies) && apiData.executable_strategies.length) {
        baseStrategies = apiData.executable_strategies.map(s => ({ ...s, item_kind: s.item_kind || 'strategy' }));
        factorItems = (apiData.market_factors || []).map(f => ({ ...f, item_kind: f.item_kind || 'factor' }));
        clusters = [...(apiData.scatter_clusters || [])];
        ensureNormalizedStrategyFields(baseStrategies);
        saveUserLibraryToStorage([...baseStrategies, ...factorItems], clusters);
      } else if (cached) {
        const cItems = cached.strategies || [];
        baseStrategies = cItems.filter(s => (s.item_kind || 'strategy') === 'strategy');
        factorItems = cItems.filter(s => s.item_kind === 'factor');
        clusters = [...(cached.scatter_clusters || [])];
        ensureNormalizedStrategyFields(baseStrategies);
      } else {
        throw new Error('未能读取因子&策略市场目录');
      }

      allStrategies = [...baseStrategies, ...factorItems];

      if (force || !marketDataHydrated) {
        await Promise.all([syncWatchStrategiesFromServer(), refreshMailNotifyStatus()]);
        marketDataHydrated = true;
      }

      const markets = [...new Set(allStrategies.flatMap(x => x.markets || []))];
      const strategyClusters = clusters.filter(c => c.key !== 'factor_library' && baseStrategies.some(x => x.cluster === c.key));
      const clusterCounts = Object.fromEntries(strategyClusters.map(c => [c.key, baseStrategies.filter(x => x.cluster === c.key).length]));

      host.innerHTML = `<section class="panel finance-library sr-atlas-panel">
        <div class="sr-top-bar">
          <div class="sr-market-header-row">
            <div class="sr-market-tabs" role="tablist" aria-label="市场分类">
              <button type="button" role="tab" class="sr-market-tab ${activeMarketTab === 'strategy' ? 'active' : ''}" aria-selected="${activeMarketTab === 'strategy' ? 'true' : 'false'}" data-sr-market-tab="strategy">
                <span>策略市场</span><b data-sr-tab-count="strategy">${baseStrategies.length}</b>
              </button>
              <button type="button" role="tab" class="sr-market-tab ${activeMarketTab === 'factor' ? 'active' : ''}" aria-selected="${activeMarketTab === 'factor' ? 'true' : 'false'}" data-sr-market-tab="factor">
                <span>因子市场</span><b data-sr-tab-count="factor">${factorItems.length}</b>
              </button>
            </div>
            <span class="wf-hint-text sr-match-summary" data-sr-match-count>命中 ${baseStrategies.length} / ${baseStrategies.length} 项</span>
          </div>
          <div class="sr-top-row">
            <div class="finance-filter-row sr-kind-pills" data-sr-kind-pills role="group" aria-label="按类型筛选"></div>
            <form class="sr-search-form" autocomplete="off">
              <input type="search" name="strategy_ref_keyword" autocomplete="off" spellcheck="false" placeholder="搜索策略或因子（如：动量、红利、黄金、排雷）…" value="${esc(searchQuery)}">
              <select name="market" aria-label="适用市场">
                <option value="">全部市场</option>
                ${markets.map(m => `<option value="${esc(m)}" ${activeMarket === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}
              </select>
              <button type="button" class="secondary-button sr-notify-link-btn" data-sr-reset>重置</button>
              <button type="button" class="secondary-button sr-notify-link-btn" data-sr-refresh-market>刷新</button>
            </form>
          </div>
          <div class="finance-filter-row sr-cluster-row" data-sr-cluster-row role="group" aria-label="按策略簇筛选" ${activeMarketTab === 'strategy' ? '' : 'hidden'}>
            <button type="button" class="fl-filter-pill ${!activeCluster ? 'active' : ''}" data-sr-cluster-pill="">
              <span>全部分组</span><b>${baseStrategies.length}</b>
            </button>
            ${strategyClusters.map(c => `<button type="button" class="fl-filter-pill ${activeCluster === c.key ? 'active' : ''}" data-sr-cluster-pill="${esc(c.key)}">
              <span class="sr-cluster-dot" style="background:${esc(c.color)}"></span>
              <span>${esc(c.label)}</span>
              <b>${clusterCounts[c.key] || 0}</b>
            </button>`).join('')}
          </div>
        </div>

        <div class="sr-watch-bar" data-sr-watch-bar hidden></div>

        <details class="sr-scatter-drawer" data-sr-scatter-drawer ${activeMarketTab === 'strategy' ? '' : 'hidden'}>
          <summary>
            <span>📊 展开策略特征空间分布图（6D 流形与正交维度对比）</span>
            <span class="sr-scatter-hint">滚轮缩放 · 拖拽平移 · 点击节点定位卡片</span>
          </summary>
          <div class="sr-scatter-drawer-body">
            <div class="sr-scatter-toolbar">
              <div class="finance-filter-row" role="group" aria-label="散点图投影模式">
                <button type="button" class="fl-filter-pill ${scatterMode === 'manifold' ? 'active' : ''}" data-sr-scatter-mode="manifold">6D 流形分布</button>
                <button type="button" class="fl-filter-pill ${scatterMode === 'orthogonal_2d' ? 'active' : ''}" data-sr-scatter-mode="orthogonal_2d">正交双维对比</button>
              </div>
              <div class="sr-ortho-controls" data-sr-ortho-controls ${scatterMode === 'orthogonal_2d' ? '' : 'hidden'}>
                <label>X 轴
                  <select data-sr-axis-x>
                    ${SINGLE_AXES.map(a => `<option value="${esc(a.key)}" ${orthoAxisX === a.key ? 'selected' : ''}>${esc(a.label)}</option>`).join('')}
                  </select>
                </label>
                <label>Y 轴
                  <select data-sr-axis-y>
                    ${SINGLE_AXES.map(a => `<option value="${esc(a.key)}" ${orthoAxisY === a.key ? 'selected' : ''}>${esc(a.label)}</option>`).join('')}
                  </select>
                </label>
              </div>
              <button type="button" class="secondary-button sr-notify-link-btn" data-sr-scatter-reset>适应视图</button>
            </div>
            <div class="sr-scatter-stage" data-sr-scatter-stage>
              <div class="sr-scatter-canvas" data-sr-scatter-canvas></div>
              <div class="graph-tooltip sr-scatter-tip" data-sr-scatter-tip hidden></div>
            </div>
          </div>
        </details>

        <div class="sr-selected-section">
          <div class="simulation-report" data-sr-selected-cards></div>
        </div>
      </section>`;

      const form = host.querySelector('.sr-search-form');
      const kwInput = form.elements.strategy_ref_keyword;
      const marketSel = form.elements.market;

      form.onsubmit = e => {
        e.preventDefault();
        if (searchDebounceTimer) {
          clearTimeout(searchDebounceTimer);
          searchDebounceTimer = null;
        }
        searchQuery = kwInput.value || '';
        activeMarket = marketSel.value || '';
        updateView();
      };
      kwInput.oninput = () => {
        searchQuery = kwInput.value || '';
        if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
        searchDebounceTimer = setTimeout(() => {
          searchDebounceTimer = null;
          updateView();
        }, 150);
      };
      marketSel.onchange = () => {
        activeMarket = marketSel.value || '';
        updateView();
      };

      host.querySelectorAll('[data-sr-market-tab]').forEach(btn => {
        btn.onclick = () => {
          const nextTab = btn.dataset.srMarketTab === 'factor' ? 'factor' : 'strategy';
          if (nextTab === activeMarketTab) return;
          activeMarketTab = nextTab;
          activeKind = 'all';
          activeCluster = '';
          selectedId = '';
          openWatchConfigId = '';
          updateView();
        };
      });

      host.querySelector('[data-sr-reset]').onclick = () => {
        if (searchDebounceTimer) {
          clearTimeout(searchDebounceTimer);
          searchDebounceTimer = null;
        }
        searchQuery = '';
        activeKind = 'all';
        activeCluster = '';
        activeMarket = '';
        selectedId = '';
        kwInput.value = '';
        marketSel.value = '';
        updateView();
      };

      const refreshBtn = host.querySelector('[data-sr-refresh-market]');
      if (refreshBtn) {
        refreshBtn.onclick = () => {
          prefetchedRefData = null;
          marketDataHydrated = false;
          loading = false;
          void window.loadStrategyReferences({ force: true });
        };
      }

      host.querySelectorAll('[data-sr-cluster-pill]').forEach(btn => {
        btn.onclick = () => {
          activeCluster = btn.dataset.srClusterPill || '';
          selectedId = '';
          updateView();
        };
      });

      const scatterDrawer = host.querySelector('[data-sr-scatter-drawer]');
      if (scatterDrawer) {
        scatterDrawer.ontoggle = () => {
          if (scatterDrawer.open && activeMarketTab === 'strategy') {
            renderScatterIfOpen(getFilteredStrategies());
          } else if (!scatterDrawer.open) {
            const canvas = host.querySelector('[data-sr-scatter-canvas]');
            if (canvas) canvas.innerHTML = '';
          }
        };
      }

      host.querySelectorAll('[data-sr-scatter-mode]').forEach(btn => {
        btn.onclick = () => {
          scatterMode = btn.dataset.srScatterMode || 'manifold';
          viewBoxState = { x: 0, y: 0, w: 1000, h: 520 };
          updateView();
        };
      });
      const axXSel = host.querySelector('[data-sr-axis-x]');
      if (axXSel) axXSel.onchange = () => { orthoAxisX = axXSel.value; updateView(); };
      const axYSel = host.querySelector('[data-sr-axis-y]');
      if (axYSel) axYSel.onchange = () => { orthoAxisY = axYSel.value; updateView(); };
      const scatterResetBtn = host.querySelector('[data-sr-scatter-reset]');
      if (scatterResetBtn) {
        scatterResetBtn.onclick = () => {
          viewBoxState = { x: 0, y: 0, w: 1000, h: 520 };
          updateView();
        };
      }

      host.dataset.srMounted = '1';
      updateView();
    } catch (e) {
      if (e?.name === 'AbortError') return;
      host.innerHTML = `<section class="panel"><p class="empty-state">策略参考库读取失败：${esc(e.message)}</p></section>`;
    } finally {
      loading = false;
      window.RoofTopUiLoading?.end?.(loadToken);
    }
  };

  if (
    typeof URLSearchParams !== 'undefined' &&
    typeof location !== 'undefined' &&
    ['strategyrefs', 'market', 'catalog', 'factor-strategy-market'].includes(
      (new URLSearchParams(location.search).get('view') || '').trim().toLowerCase(),
    )
  ) {
    window.loadStrategyReferences();
  }
})();
