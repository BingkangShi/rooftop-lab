/* Native Portfolio Management View (#portfolioView)
 *
 * Replaces the legacy external workbench subprocess iframe (which failed with FileNotFoundError
 * inside packaged macOS .app bundles) with a fast, zero-iframe in-app Portfolio Manager that:
 *  1. Displays all active auto-watch strategy holdings (per-strategy positions, available cash,
 *     floating PnL, stop-loss / trailing-stop / take-profit lines, plus cross-strategy aggregation).
 *  2. Manages manual live holdings stored directly in SQLite via /api/portfolio/upsert & /delete,
 *     automatically keeping the Overview page synchronized.
 */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const num = v => typeof v === 'number' && Number.isFinite(v) ? v : null;
  const money = v => num(v) === null ? '—' : '¥' + v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const price = v => num(v) === null ? '—' : v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  const pct = v => num(v) === null ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`;
  const tone = v => num(v) === null || v === 0 ? '' : v > 0 ? 'up' : 'down';

  const pmState = {
    loading: false,
    error: '',
    watchAccounts: [],
    historyLogs: [],
    manualPortfolio: null,
    formOpen: false,
    editingSymbol: '',
    formDraft: { symbol: '', name: '', quantity: '', cost_price: '', current_price: '' },
    statusText: '',
  };

  function ensurePortfolioMount() {
    let section = document.getElementById('portfolioView');
    if (section) return section;
    const main = document.querySelector('main');
    if (!main) return null;
    section = document.createElement('div');
    section.id = 'portfolioView';
    section.className = 'view';
    section.innerHTML = `<div class="module-search" data-search-page="portfolio"></div><div id="portfolioNativeHost" class="pm-shell"></div>`;
    main.append(section);
    return section;
  }

  async function fetchJson(url, opts) {
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }

  function getKnownAssetsList() {
    const s = typeof state !== 'undefined' ? state : window.state;
    const list = Array.isArray(s?.dashboard?.analysis_assets) ? s.dashboard.analysis_assets : [];
    return list;
  }

  function aggregateWatchedHoldings(accounts) {
    const map = new Map();
    accounts.forEach(acc => {
      const stratName = acc.name || acc.title || acc.strategy_id || '策略';
      (Array.isArray(acc.positions) ? acc.positions : []).forEach(p => {
        if (!p || !p.symbol) return;
        const qty = Number(p.quantity || 0);
        const cost = Number(p.cost_price ?? p.lines?.cost ?? 0);
        const cur = Number(p.current_price ?? cost);
        const mv = Number(p.market_value ?? qty * cur);
        const prof = Number(p.profit ?? mv - qty * cost);
        const prev = map.get(p.symbol);
        if (!prev) {
          map.set(p.symbol, {
            symbol: p.symbol,
            name: p.name || p.symbol,
            quantity: qty,
            cost_sum: qty * cost,
            current_price: cur,
            market_value: mv,
            profit: prof,
            strategies: [stratName],
          });
        } else {
          prev.quantity += qty;
          prev.cost_sum += qty * cost;
          prev.market_value += mv;
          prev.profit += prof;
          if (!prev.strategies.includes(stratName)) prev.strategies.push(stratName);
        }
      });
    });
    return [...map.values()].map(item => {
      const avgCost = item.quantity > 0 ? item.cost_sum / item.quantity : 0;
      const retPct = item.cost_sum > 0 ? (item.profit / item.cost_sum) * 100 : 0;
      return { ...item, cost_price: avgCost, return_pct: retPct };
    });
  }

  function renderWatchedStrategyCard(acc) {
    const sid = acc.strategy_id || String(acc.id || '').replace(/^watch-/, '');
    const initCash = Number(acc.initial_cash || 0);
    const eq = Number(acc.equity ?? initCash);
    const cashVal = Number(acc.cash || 0);
    const mv = Number(acc.market_value ?? Math.max(0, eq - cashVal));
    const prof = Number(acc.profit ?? (eq - initCash));
    const retPct = num(acc.return_pct) ?? (initCash > 0 ? (prof / initCash) * 100 : 0);
    const denom = Math.max(eq, 1);
    const positions = Array.isArray(acc.positions) ? acc.positions : [];

    const rowsHtml = positions.map(p => {
      const qty = Number(p.quantity || 0);
      const costPx = Number(p.cost_price ?? p.lines?.cost ?? 0);
      const curPx = Number(p.current_price ?? costPx);
      const posMv = Number(p.market_value ?? qty * curPx);
      const posProf = Number(p.profit ?? (posMv - qty * costPx));
      const posRet = num(p.return_pct) ?? (qty * costPx > 0 ? (posProf / (qty * costPx)) * 100 : 0);
      const wt = (posMv / denom) * 100;
      const sl = num(p.lines?.stop_loss), tl = num(p.lines?.trailing_stop), tp = num(p.lines?.take_profit);
      return `<tr>
        <td data-label="标的"><strong>${esc(p.name || p.symbol)}</strong><div class="pm-sub">${esc(p.symbol)}</div></td>
        <td data-label="持仓数量" class="pm-num">${qty.toLocaleString('zh-CN')}</td>
        <td data-label="成本价" class="pm-num">${price(costPx)}</td>
        <td data-label="最新价" class="pm-num">${price(curPx)}</td>
        <td data-label="持仓市值" class="pm-num"><strong>${money(posMv)}</strong></td>
        <td data-label="仓位占比" class="pm-num">${wt.toFixed(1)}%</td>
        <td data-label="浮动盈亏" class="pm-num ${tone(posProf)}"><strong>${posProf >= 0 ? '+' : ''}${money(posProf)}</strong><div class="pm-sub">${pct(posRet)}</div></td>
        <td data-label="风控纪律线"><div class="pm-lines">止损 ${sl !== null ? price(sl) : '—'} · 移止 ${tl !== null ? price(tl) : '—'} · 止盈 ${tp !== null ? price(tp) : '—'}</div></td>
      </tr>`;
    }).join('');

    const cashRow = `<tr class="pm-cash-row">
      <td data-label="标的"><strong>可用现金余额</strong><div class="pm-sub">CASH · 计入策略总市值</div></td>
      <td data-label="持仓数量" class="pm-num">—</td>
      <td data-label="成本价" class="pm-num">1.0000</td>
      <td data-label="最新价" class="pm-num">1.0000</td>
      <td data-label="持仓市值" class="pm-num"><strong>${money(cashVal)}</strong></td>
      <td data-label="仓位占比" class="pm-num">${((cashVal / denom) * 100).toFixed(1)}%</td>
      <td data-label="浮动盈亏" class="pm-num">—</td>
      <td data-label="风控纪律线"><div class="pm-lines">硬止损 ${esc(acc.stop_loss_pct ?? 10)}% · ${esc(acc.check_interval || '实时盯盘')}</div></td>
    </tr>`;

    return `<article class="pm-strategy-card">
      <header class="pm-strategy-head">
        <div>
          <span class="pm-badge is-live">🟢 自动盯盘运行中 · 开始时间 ${esc(acc.started_at || acc.as_of || '—')}</span>
          <h4>${esc(acc.name || acc.title || sid)}</h4>
        </div>
        <div class="pm-strategy-stats">
          <span>初始本金 <b>${money(initCash)}</b></span>
          <span>持仓市值 <b>${money(mv)}</b></span>
          <span>可用现金 <b>${money(cashVal)}</b></span>
          <span>策略总市值 <b>${money(eq)}</b></span>
          <span class="${tone(prof)}">盈亏 <b>${prof >= 0 ? '+' : ''}${money(prof)} (${pct(retPct)})</b></span>
        </div>
        <div class="pm-strategy-actions">
          <button type="button" class="secondary-button" data-pm-goto-overview="${esc(acc.id)}">查看总览 K 线</button>
          <button type="button" class="secondary-button overview-archive-btn" data-pm-archive="${esc(sid)}">⏹ 归档清仓</button>
        </div>
      </header>
      <div class="pm-table-wrap" role="region" tabindex="0" aria-label="${esc(acc.name || sid)} 策略持仓明细">
        <table class="pm-table">
          <thead>
            <tr>
              <th>标的</th>
              <th class="pm-num">持仓数量</th>
              <th class="pm-num">成本价</th>
              <th class="pm-num">最新价</th>
              <th class="pm-num">持仓市值</th>
              <th class="pm-num">仓位占比</th>
              <th class="pm-num">浮动盈亏</th>
              <th>风控纪律线</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}${cashRow}</tbody>
        </table>
      </div>
    </article>`;
  }

  function renderManualForm() {
    if (!pmState.formOpen) return '';
    const d = pmState.formDraft;
    const isEdit = Boolean(pmState.editingSymbol);
    const knownAssets = getKnownAssetsList();
    const datalistHtml = knownAssets.length
      ? `<datalist id="pmAssetSymbolList">${knownAssets.map(a => `<option value="${esc(a.symbol)}">${esc(a.name || a.symbol)}</option>`).join('')}</datalist>`
      : '';
    return `<form id="pmManualForm" class="pm-form-card">
      <div class="pm-form-head">
        <h4>${isEdit ? `编辑手工持仓：${esc(pmState.editingSymbol)}` : '新增手工实盘持仓'}</h4>
        <button type="button" class="secondary-button" id="pmFormCancelBtn">取消</button>
      </div>
      <div class="pm-form-grid">
        <label><span>证券代码 *</span>
          <input id="pmInputSymbol" list="pmAssetSymbolList" required value="${esc(d.symbol)}" ${isEdit ? 'readonly' : ''} placeholder="例如 510300 / 600519.SH / 00700.HK">
        </label>
        <label><span>标的名称（可选，已有标的自动匹配）</span>
          <input id="pmInputName" value="${esc(d.name)}" placeholder="例如 沪深300ETF">
        </label>
        <label><span>持仓数量（股/份）*</span>
          <input id="pmInputQty" type="number" step="any" min="0.0001" required value="${esc(d.quantity)}" placeholder="例如 1000">
        </label>
        <label><span>买入成本价 *</span>
          <input id="pmInputCost" type="number" step="any" min="0.0001" required value="${esc(d.cost_price)}" placeholder="例如 3.88">
        </label>
      </div>
      ${datalistHtml}
      <div class="pm-form-actions">
        <button type="submit" class="primary-button" id="pmFormSubmitBtn">${isEdit ? '保存修改' : '保存到实盘持仓'}</button>
        <output id="pmFormMsg" class="pm-form-msg" role="status"></output>
      </div>
    </form>`;
  }

  function render() {
    ensurePortfolioMount();
    const host = document.getElementById('portfolioNativeHost');
    if (!host) return;

    const accounts = pmState.watchAccounts || [];
    const manualPos = Array.isArray(pmState.manualPortfolio?.positions) ? pmState.manualPortfolio.positions : [];

    const watchInit = accounts.reduce((s, a) => s + Number(a.initial_cash || 0), 0);
    const watchEq = accounts.reduce((s, a) => s + Number(a.equity ?? a.initial_cash ?? 0), 0);
    const watchCash = accounts.reduce((s, a) => s + Number(a.cash || 0), 0);
    const watchMv = accounts.reduce((s, a) => s + Number(a.market_value ?? Math.max(0, Number(a.equity || 0) - Number(a.cash || 0))), 0);
    const watchPnl = watchEq - watchInit;
    const watchRet = watchInit > 0 ? (watchPnl / watchInit) * 100 : 0;
    const watchPosCount = accounts.reduce((s, a) => s + (Array.isArray(a.positions) ? a.positions.length : 0), 0);

    let manualTotalVal = 0;
    let manualTotalCost = 0;
    let manualPriced = 0;
    manualPos.forEach(p => {
      const qty = Number(p.quantity || 0);
      const cost = Number(p.cost_price || 0);
      manualTotalCost += qty * cost;
      if (p.has_reliable_price && num(p.market_value) !== null) {
        manualTotalVal += p.market_value;
        manualPriced += 1;
      } else {
        manualTotalVal += qty * cost;
      }
    });
    const combinedAssets = watchEq + manualTotalVal;

    const aggRows = accounts.length >= 2 ? aggregateWatchedHoldings(accounts) : [];
    const aggSection = aggRows.length
      ? `<details class="pm-agg-details">
          <summary>跨策略汇总持仓明细（共合并 ${aggRows.length} 只标的）</summary>
          <div class="pm-table-wrap" role="region" tabindex="0" aria-label="跨策略汇总持仓">
            <table class="pm-table">
              <thead>
                <tr>
                  <th>标的</th>
                  <th class="pm-num">合计数量</th>
                  <th class="pm-num">加权成本</th>
                  <th class="pm-num">最新价</th>
                  <th class="pm-num">合计市值</th>
                  <th class="pm-num">合计盈亏</th>
                  <th>所属策略</th>
                </tr>
              </thead>
              <tbody>${aggRows.map(r => `<tr>
                <td data-label="标的"><strong>${esc(r.name)}</strong><div class="pm-sub">${esc(r.symbol)}</div></td>
                <td data-label="合计数量" class="pm-num">${r.quantity.toLocaleString('zh-CN')}</td>
                <td data-label="加权成本" class="pm-num">${price(r.cost_price)}</td>
                <td data-label="最新价" class="pm-num">${price(r.current_price)}</td>
                <td data-label="合计市值" class="pm-num"><strong>${money(r.market_value)}</strong></td>
                <td data-label="合计盈亏" class="pm-num ${tone(r.profit)}"><strong>${r.profit >= 0 ? '+' : ''}${money(r.profit)}</strong> (${pct(r.return_pct)})</td>
                <td data-label="所属策略">${esc(r.strategies.join('、'))}</td>
              </tr>`).join('')}</tbody>
            </table>
          </div>
        </details>`
      : '';

    const manualTableRows = manualPos.map(p => {
      const qty = Number(p.quantity || 0);
      const costPx = Number(p.cost_price || 0);
      const priced = Boolean(p.has_reliable_price);
      const curPx = priced ? Number(p.current_price) : null;
      const mv = priced ? Number(p.market_value) : qty * costPx;
      const prof = priced ? (curPx - costPx) * qty : null;
      const ret = priced ? num(p.pnl_pct) : null;
      const discText = p.discipline?.reason || (priced ? '纪律区间内' : '已保存，待行情同步后自动生成纪律线');
      return `<tr>
        <td data-label="标的"><strong>${esc(p.name || p.symbol)}</strong><div class="pm-sub">${esc(p.symbol)} · ${esc(p.market || 'CN')}</div></td>
        <td data-label="持仓数量" class="pm-num">${qty.toLocaleString('zh-CN')}</td>
        <td data-label="成本价" class="pm-num">${price(costPx)}</td>
        <td data-label="最新价" class="pm-num">${curPx !== null ? price(curPx) : '<span class="pm-muted">待同步</span>'}<div class="pm-sub">${esc(p.price_source || '手工登记')}</div></td>
        <td data-label="市值" class="pm-num"><strong>${money(mv)}</strong>${priced ? '' : '<div class="pm-sub">按成本估算</div>'}</td>
        <td data-label="浮动盈亏" class="pm-num ${tone(prof)}">${prof !== null ? `<strong>${prof >= 0 ? '+' : ''}${money(prof)}</strong><div class="pm-sub">${pct(ret)}</div>` : '—'}</td>
        <td data-label="风控状态"><span class="pm-status-chip">${esc(discText)}</span></td>
        <td data-label="操作" class="pm-row-actions">
          <button type="button" class="secondary-button pm-mini-btn" data-pm-edit="${esc(p.symbol)}">编辑</button>
          <button type="button" class="secondary-button pm-mini-btn pm-del-btn" data-pm-delete="${esc(p.symbol)}">删除</button>
        </td>
      </tr>`;
    }).join('');

    host.innerHTML = `<section class="panel pm-panel">
      <header class="pm-header">
        <div>
          <p class="eyebrow">PORTFOLIO &amp; AUTO-WATCH HOLDINGS</p>
          <h2>持仓管理</h2>
          <p class="pm-subtitle">统一查看运行中的自动盯盘策略持仓与手工登记实盘持仓，所有变动实时同步至「总览」。</p>
        </div>
        <div class="pm-header-actions">
          <button type="button" class="secondary-button" id="pmRefreshBtn"${pmState.loading ? ' disabled' : ''}>${pmState.loading ? '刷新中…' : '🔄 刷新持仓'}</button>
          <button type="button" class="secondary-button" id="pmGotoOverviewBtn">前往「总览」</button>
          <button type="button" class="primary-button" id="pmAddManualBtn">＋ 登记手工持仓</button>
        </div>
      </header>

      ${pmState.error ? `<div class="pm-alert is-error" role="alert">持仓加载失败：${esc(pmState.error)}</div>` : ''}
      ${pmState.statusText ? `<div class="pm-alert is-ok" role="status">${esc(pmState.statusText)}</div>` : ''}

      <div class="pm-kpi-grid">
        <article class="pm-kpi-card">
          <span>合计持仓与策略总资产</span>
          <strong>${money(combinedAssets)}</strong>
          <small>自动盯盘 ${accounts.length} 个策略 · 手工实盘 ${manualPos.length} 只标的</small>
        </article>
        <article class="pm-kpi-card">
          <span>自动盯盘策略总市值（含现金）</span>
          <strong>${money(watchEq)}</strong>
          <small>持仓市值 ${money(watchMv)} · 可用现金 ${money(watchCash)}</small>
        </article>
        <article class="pm-kpi-card">
          <span>自动盯盘策略累计浮动盈亏</span>
          <strong class="${tone(watchPnl)}">${accounts.length ? `${watchPnl >= 0 ? '+' : ''}${money(watchPnl)}` : '—'}</strong>
          <small>${accounts.length ? `综合收益率 ${pct(watchRet)} · 初始本金 ${money(watchInit)}` : '尚未启动自动盯盘策略'}</small>
        </article>
        <article class="pm-kpi-card">
          <span>手工登记实盘持仓</span>
          <strong>${manualPos.length ? money(manualTotalVal) : '无记录'}</strong>
          <small>${manualPos.length ? `共 ${manualPos.length} 只标的（${manualPriced} 只已接入实时估值）` : '点击右上角「＋ 登记手工持仓」添加'}</small>
        </article>
      </div>

      <section class="pm-section" aria-labelledby="pmWatchedHeading">
        <div class="pm-section-head">
          <div>
            <h3 id="pmWatchedHeading">自动盯盘策略持仓（实时同步）</h3>
            <small>当前运行中 ${accounts.length} / 10 个策略，共持有 ${watchPosCount} 只标的</small>
          </div>
          <button type="button" class="secondary-button" id="pmGotoLibraryBtn">前往插件设置 · 因子&amp;策略市场</button>
        </div>
        ${accounts.length
          ? `<div class="pm-strategy-list">${accounts.map(renderWatchedStrategyCard).join('')}</div>${aggSection}`
          : `<div class="pm-empty">当前暂无运行中的自动盯盘策略。前往「<strong>插件设置 · 因子&amp;策略市场</strong>」收藏并使用策略、设定初始本金启动自动盯盘后，所有持仓标的与现金余额将自动同步展示在此处。</div>`}
      </section>

      <section class="pm-section" aria-labelledby="pmManualHeading">
        <div class="pm-section-head">
          <div>
            <h3 id="pmManualHeading">手工登记实盘持仓</h3>
            <small>本地 SQLite 持久化保存，支持随时录入、修改成本与数量或删除</small>
          </div>
          ${!pmState.formOpen ? '<button type="button" class="secondary-button" id="pmAddManualBtn2">＋ 新增持仓</button>' : ''}
        </div>
        ${renderManualForm()}
        ${manualPos.length
          ? `<div class="pm-table-wrap" role="region" tabindex="0" aria-label="手工实盘持仓列表">
              <table class="pm-table">
                <thead>
                  <tr>
                    <th>标的</th>
                    <th class="pm-num">持仓数量</th>
                    <th class="pm-num">成本价</th>
                    <th class="pm-num">最新价</th>
                    <th class="pm-num">市值</th>
                    <th class="pm-num">浮动盈亏</th>
                    <th>风控状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>${manualTableRows}</tbody>
              </table>
            </div>`
          : `<div class="pm-empty">尚未登记手工实盘持仓。如你有券商实盘持仓需要纳入总览风控监测，可点击「<strong>＋ 登记手工持仓</strong>」录入代码、数量与成本价。</div>`}
      </section>
    </section>`;

    // Bind actions
    host.querySelector('#pmRefreshBtn')?.addEventListener('click', () => {
      pmState.statusText = '';
      void loadPortfolioManager();
    });
    host.querySelector('#pmGotoOverviewBtn')?.addEventListener('click', () => window.navigateWorkspace?.('overview'));
    host.querySelector('#pmGotoLibraryBtn')?.addEventListener('click', () => window.navigateWorkspace?.('strategyrefs'));

    const openAddForm = () => {
      pmState.formOpen = true;
      pmState.editingSymbol = '';
      pmState.formDraft = { symbol: '', name: '', quantity: '', cost_price: '', current_price: '' };
      render();
      host.querySelector('#pmInputSymbol')?.focus();
    };
    host.querySelector('#pmAddManualBtn')?.addEventListener('click', openAddForm);
    host.querySelector('#pmAddManualBtn2')?.addEventListener('click', openAddForm);

    host.querySelectorAll('[data-pm-goto-overview]').forEach(btn => {
      btn.addEventListener('click', () => {
        const accId = btn.dataset.pmGotoOverview;
        window.navigateWorkspace?.('overview');
        setTimeout(() => {
          document.querySelector(`[data-strategy-card="${CSS.escape(accId)}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 120);
      });
    });

    host.querySelectorAll('[data-pm-archive]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const sid = btn.dataset.pmArchive;
        if (!sid || !confirm('确定归档停止该策略并卖出全部持有资产吗？清仓记录将保存到总览的历史运行记录中。')) return;
        btn.disabled = true;
        try {
          await fetchJson('/api/overview/strategies/archive', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ strategy_id: sid }),
          });
          pmState.statusText = '✓ 策略已归档并完成清仓结算，总览与持仓列表已同步更新。';
          await loadPortfolioManager();
          await window.OverviewStrategies?.refresh?.();
        } catch (err) {
          pmState.error = err.message;
          render();
        }
      });
    });

    host.querySelectorAll('[data-pm-edit]').forEach(btn => {
      btn.addEventListener('click', () => {
        const sym = btn.dataset.pmEdit;
        const pos = manualPos.find(p => p.symbol === sym);
        if (!pos) return;
        pmState.formOpen = true;
        pmState.editingSymbol = sym;
        pmState.formDraft = {
          symbol: pos.symbol,
          name: pos.name || '',
          quantity: String(pos.quantity ?? ''),
          cost_price: String(pos.cost_price ?? ''),
          current_price: pos.current_price ? String(pos.current_price) : '',
        };
        render();
        host.querySelector('#pmInputQty')?.focus();
      });
    });

    host.querySelectorAll('[data-pm-delete]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const sym = btn.dataset.pmDelete;
        if (!sym || !confirm(`确定删除手工持仓「${sym}」吗？`)) return;
        btn.disabled = true;
        try {
          const res = await fetchJson('/api/portfolio/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol: sym }),
          });
          pmState.manualPortfolio = res.portfolio || pmState.manualPortfolio;
          pmState.statusText = `✓ 已删除手工持仓 ${sym}。`;
          syncOverviewAfterManualChange(res.portfolio);
          render();
        } catch (err) {
          pmState.error = err.message;
          render();
        }
      });
    });

    host.querySelector('#pmFormCancelBtn')?.addEventListener('click', () => {
      pmState.formOpen = false;
      pmState.editingSymbol = '';
      render();
    });

    const form = host.querySelector('#pmManualForm');
    if (form) {
      form.addEventListener('submit', async ev => {
        ev.preventDefault();
        const msgEl = host.querySelector('#pmFormMsg');
        const submitBtn = host.querySelector('#pmFormSubmitBtn');
        const symbol = (host.querySelector('#pmInputSymbol')?.value || '').trim().toUpperCase();
        const name = (host.querySelector('#pmInputName')?.value || '').trim();
        const quantity = Number(host.querySelector('#pmInputQty')?.value);
        const cost_price = Number(host.querySelector('#pmInputCost')?.value);
        if (!symbol || !Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(cost_price) || cost_price <= 0) {
          if (msgEl) msgEl.textContent = '请填写有效的证券代码、正数持仓数量和成本价';
          return;
        }
        if (submitBtn) submitBtn.disabled = true;
        if (msgEl) msgEl.textContent = '正在保存…';
        try {
          const res = await fetchJson('/api/portfolio/upsert', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol, name, quantity, cost_price }),
          });
          pmState.manualPortfolio = res.portfolio || pmState.manualPortfolio;
          pmState.formOpen = false;
          pmState.editingSymbol = '';
          pmState.error = '';
          pmState.statusText = `✓ 已保存手工持仓 ${res.symbol || symbol}，总览估值已同步。`;
          syncOverviewAfterManualChange(res.portfolio);
          render();
        } catch (err) {
          if (msgEl) msgEl.textContent = `保存失败：${err.message}`;
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }
  }

  function syncOverviewAfterManualChange(portfolio) {
    try {
      const s = typeof state !== 'undefined' ? state : window.state;
      if (s?.dashboard && portfolio) {
        s.dashboard.portfolio = portfolio;
      }
      window.OverviewStrategies?.updatePortfolio?.(portfolio || { positions: [] });
      window.OverviewStrategies?.refresh?.();
    } catch { /* ignore */ }
  }

  async function loadPortfolioManager() {
    ensurePortfolioMount();
    pmState.loading = true;
    pmState.error = '';
    render();
    try {
      const [stratData, portData] = await Promise.all([
        fetchJson('/api/overview/strategies'),
        fetchJson('/api/portfolio'),
      ]);
      pmState.watchAccounts = Array.isArray(stratData?.accounts) ? stratData.accounts : [];
      pmState.historyLogs = Array.isArray(stratData?.history_logs) ? stratData.history_logs : [];
      pmState.manualPortfolio = portData?.portfolio || { positions: [] };
    } catch (err) {
      pmState.error = err.message || '网络请求失败';
    } finally {
      pmState.loading = false;
      render();
    }
  }

  // Mount container eagerly on DOM ready so navigation finds #portfolioView immediately
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => ensurePortfolioMount());
  } else {
    ensurePortfolioMount();
  }

  window.loadPortfolioManager = loadPortfolioManager;
  window.openWorkbenchView = async key => {
    if (key === 'portfolio') {
      await loadPortfolioManager();
    }
  };
})();
