/* DeepSeek-API-Platform Inspired API Usage & Product Account Balance Panel */
(() => {
  'use strict';

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));

  const RANGES = [
    ['24h', '今日 (24h)'],
    ['7d', '近 7 天'],
    ['14d', '近 14 天'],
    ['30d', '近 30 天'],
    ['month', '本月'],
  ];

  const METRICS = [
    ['cost', '消费金额 (¥)'],
    ['tokens', 'Token 用量'],
    ['calls', '调用次数'],
  ];

  let uiState = {
    range: '7d',
    metric: 'cost',
    model: 'all',
    detailTab: 'models',
    data: null,
    loading: false,
    error: '',
  };

  function fmtCny(val, minDigits = 2, maxDigits = 4) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return '¥0.00';
    if (n === 0) return '¥0.00';
    const d = n < 0.01 ? Math.max(4, maxDigits) : minDigits;
    return '¥' + n.toLocaleString('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: Math.max(d, maxDigits) });
  }

  function fmtInt(val) {
    const n = Math.round(Number(val || 0));
    if (!Number.isFinite(n)) return '0';
    return n.toLocaleString('zh-CN');
  }

  function fmtCompactTokens(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n) || n <= 0) return '0';
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
    if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
    return String(Math.round(n));
  }

  function fmtAxisTick(val, metric) {
    if (metric === 'cost') {
      if (val === 0) return '¥0';
      if (val < 0.01) return `¥${val.toFixed(4)}`;
      if (val < 1) return `¥${val.toFixed(2)}`;
      return `¥${val.toFixed(val >= 100 ? 0 : 1)}`;
    }
    if (metric === 'tokens') return fmtCompactTokens(val);
    return String(Math.round(val));
  }

  function niceCeiling(rawMax, metric) {
    if (!Number.isFinite(rawMax) || rawMax <= 0) {
      return metric === 'cost' ? 1.0 : metric === 'tokens' ? 10000 : 10;
    }
    const exp = Math.pow(10, Math.floor(Math.log10(rawMax)));
    const frac = rawMax / exp;
    const nice = frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 5 ? 5 : 10;
    return nice * exp;
  }

  function bucketMetricValue(bucket, metric) {
    if (metric === 'cost') return Number(bucket.total_cost_cny || 0);
    if (metric === 'tokens') return Number(bucket.total_tokens || 0);
    return Number(bucket.total_calls || 0);
  }

  function modelMetricValue(entry, metric) {
    if (!entry) return 0;
    if (metric === 'cost') return Number(entry.cost_cny || 0);
    if (metric === 'tokens') return Number(entry.tokens || 0);
    return Number(entry.calls || 0);
  }

  function formatMetricValue(val, metric) {
    if (metric === 'cost') return fmtCny(val, 2, 6);
    if (metric === 'tokens') return `${fmtInt(val)} tokens`;
    return `${fmtInt(val)} 次`;
  }

  function renderBarChartSvg(data) {
    const series = data.series || [];
    const models = data.available_models || [];
    const metric = uiState.metric;
    const W = 920;
    const H = 270;
    const padL = 62;
    const padR = 16;
    const padT = 18;
    const padB = 38;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const totals = series.map(b => bucketMetricValue(b, metric));
    const maxVal = Math.max(0, ...totals);
    const hasData = maxVal > 0;
    const ceilVal = niceCeiling(maxVal * 1.12, metric);
    const tickCount = 4;

    let gridSvg = '';
    for (let i = 0; i <= tickCount; i++) {
      const ratio = i / tickCount;
      const y = padT + plotH * (1 - ratio);
      const tickVal = ceilVal * ratio;
      gridSvg += `<line class="${i === 0 ? 'apiu-axis-line' : 'apiu-grid-line'}" x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"/>`;
      gridSvg += `<text class="apiu-axis-text" x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end">${esc(fmtAxisTick(tickVal, metric))}</text>`;
    }

    const n = Math.max(1, series.length);
    const slotW = plotW / n;
    const barW = Math.max(6, Math.min(34, slotW * 0.56));
    const labelStep = n > 20 ? 3 : n > 12 ? 2 : 1;

    let barsSvg = '';
    series.forEach((bucket, idx) => {
      const xCenter = padL + slotW * (idx + 0.5);
      const xBar = xCenter - barW / 2;
      const xSlot = padL + slotW * idx;

      let stackY = padT + plotH;
      let rects = '';
      if (hasData) {
        const activeModels = models.filter(m => modelMetricValue(bucket.by_model?.[m.id], metric) > 0);
        activeModels.forEach((m, mIdx) => {
          const v = modelMetricValue(bucket.by_model?.[m.id], metric);
          const rawH = (v / ceilVal) * plotH;
          const segH = Math.max(2, rawH);
          stackY -= segH;
          const isTop = mIdx === activeModels.length - 1;
          rects += `<rect class="apiu-bar-rect" x="${xBar.toFixed(1)}" y="${stackY.toFixed(1)}" width="${barW.toFixed(1)}" height="${segH.toFixed(1)}" rx="${isTop ? 3 : 0}" fill="${esc(m.color)}"/>`;
        });
      }

      const showTick = (idx % labelStep === 0) || idx === n - 1;
      const xLabel = showTick
        ? `<text class="apiu-axis-text" x="${xCenter.toFixed(1)}" y="${H - 12}" text-anchor="middle">${esc(bucket.short_label)}</text>`
        : '';

      barsSvg += `<g class="apiu-bar-group" data-bar-idx="${idx}" tabindex="0" role="img" aria-label="${esc(bucket.label)} ${esc(formatMetricValue(bucketMetricValue(bucket, metric), metric))}">
        <rect class="apiu-bar-hover-bg" x="${xSlot.toFixed(1)}" y="${padT}" width="${slotW.toFixed(1)}" height="${plotH}" rx="4"/>
        ${rects}
        ${xLabel}
      </g>`;
    });

    return {
      hasData,
      svg: `<svg class="apiu-chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="按时间周期统计的模型 API 用量柱状图">
        ${gridSvg}
        ${barsSvg}
      </svg>`,
    };
  }

  function renderDetailTable(data) {
    const tab = uiState.detailTab;
    if (tab === 'models') {
      const rows = data.model_breakdown || [];
      return `
        <div tabindex="0" role="region" aria-labelledby="apiuTableCapModels" class="apiu-table-wrapper">
          <table class="apiu-table" style="--label-2:'调用次数';--label-3:'缓存未命中输入';--label-4:'缓存命中输入';--label-5:'输出 Tokens';--label-6:'区间费用';--label-7:'费用占比'">
            <caption id="apiuTableCapModels">按模型汇总（${esc(data.range_label)} · ${esc(data.start_date)} 至 ${esc(data.end_date)}）</caption>
            <thead>
              <tr>
                <th>模型名称</th>
                <th>调用次数</th>
                <th>缓存未命中输入</th>
                <th>缓存命中输入</th>
                <th>输出 Tokens</th>
                <th>区间费用 (¥)</th>
                <th>费用占比</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => `
                <tr>
                  <th><span class="apiu-legend-dot" style="background:${esc(r.color)};margin-right:7px"></span>${esc(r.label)}</th>
                  <td>${fmtInt(r.calls)} 次</td>
                  <td>${fmtInt(r.miss_tokens)}</td>
                  <td>${fmtInt(r.cached_tokens)}</td>
                  <td>${fmtInt(r.completion_tokens)}</td>
                  <td><strong>${fmtCny(r.cost_cny, 2, 6)}</strong></td>
                  <td>
                    <span class="apiu-share-bar">
                      <span class="apiu-share-track"><span class="apiu-share-fill" style="width:${Math.min(100, Number(r.share_pct || 0))}%;background:${esc(r.color)}"></span></span>
                      <span>${Number(r.share_pct || 0).toFixed(1)}%</span>
                    </span>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
    }

    if (tab === 'pricing') {
      const rows = data.pricing_table || [];
      return `
        <div tabindex="0" role="region" aria-labelledby="apiuTableCapPricing" class="apiu-table-wrapper">
          <table class="apiu-table" style="--label-2:'缓存未命中输入';--label-3:'缓存命中输入';--label-4:'输出单价';--label-5:'上下文 / 输出上限';--label-6:'计费说明'">
            <caption id="apiuTableCapPricing">客户端通过数据后端调用各模型的按量计费参考单价（单位：人民币元 / 百万 Tokens）</caption>
            <thead>
              <tr>
                <th>模型</th>
                <th>输入（缓存未命中）</th>
                <th>输入（缓存命中）</th>
                <th>输出单价</th>
                <th>上下文 / 输出上限</th>
                <th>计费说明</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(m => `
                <tr>
                  <th><span class="apiu-legend-dot" style="background:${esc(m.color)};margin-right:7px"></span>${esc(m.label)}</th>
                  <td>¥${Number(m.input_cny_per_1m).toFixed(2)} / 1M</td>
                  <td>¥${Number(m.cached_input_cny_per_1m).toFixed(2)} / 1M</td>
                  <td>¥${Number(m.output_cny_per_1m).toFixed(2)} / 1M</td>
                  <td>${esc(m.context_window)} / ${esc(m.max_output)}</td>
                  <td>${esc(m.billing_note)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
    }

    const records = data.recent_records || [];
    if (!records.length) {
      return '<p class="empty-state" style="margin:6px 0">选定周期内暂无 API 调用计费流水。通过 DSH Coding Agent 或事件推演工作流调用模型后，每次调用都会自动记录于此。</p>';
    }
    return `
      <div tabindex="0" role="region" aria-labelledby="apiuTableCapRecords" class="apiu-table-wrapper">
        <table class="apiu-table" style="--label-2:'模型';--label-3:'模式';--label-4:'输入(命中)';--label-5:'输出 Tokens';--label-6:'费用 (¥)';--label-7:'计费说明'">
          <caption id="apiuTableCapRecords">最近 ${records.length} 条模型 API 按量调用流水（北京时间）</caption>
          <thead>
            <tr>
              <th>调用时间</th>
              <th>模型</th>
              <th>Agent 模式</th>
              <th>输入 Tokens（含缓存命中）</th>
              <th>输出 Tokens</th>
              <th>本次费用 (¥)</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            ${records.map(r => `
              <tr>
                <th>${esc(r.time_cn)}</th>
                <td>${esc(r.model_label)}</td>
                <td>${esc(r.preset)}</td>
                <td>${fmtInt(r.prompt_tokens)}（命中 ${fmtInt(r.cached_tokens)}）</td>
                <td>${fmtInt(r.completion_tokens)}</td>
                <td><strong>${fmtCny(r.cost_cny, 4, 6)}</strong></td>
                <td>${esc(r.source_note)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function ensurePurchaseDialog(account) {
    let dialog = document.getElementById('apiUsagePurchaseDialog');
    if (!dialog) {
      dialog = document.createElement('dialog');
      dialog.id = 'apiUsagePurchaseDialog';
      dialog.className = 'apiu-dialog';
      dialog.setAttribute('closedby', 'any');
      dialog.setAttribute('aria-labelledby', 'apiUsagePurchaseTitle');
      document.body.appendChild(dialog);

      // Safari/WKWebView fallback for light dismiss on dialog[closedby="any"]
      if (!('closedBy' in HTMLDialogElement.prototype)) {
        const isOutside = (ev, dlg) => {
          const r = dlg.getBoundingClientRect();
          return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
        };
        let pressedOutside = false;
        dialog.addEventListener('pointerdown', ev => { pressedOutside = isOutside(ev, dialog); });
        dialog.addEventListener('pointerup', ev => { if (pressedOutside && isOutside(ev, dialog)) dialog.close(); });
      }
      dialog.addEventListener('close', () => { dialog.returnValue = ''; });
    }

    const policy = account.payment_policy || {};
    const productName = account.product_name || 'RoofTop Lab';
    const macAddr = account.mac_address || '未检测';
    const promoCredit = Number(account.promo_api_credit_cny || 0);
    const balanceHint = promoCredit > 0
      ? `含赠送额度 ${fmtCny(promoCredit, 2, 2)}`
      : '按实际 Token 用量独立计费';
    const copyPayload = `产品：${productName}\n账户标识：${account.account_id}\n用户名：${account.username}\n设备MAC：${macAddr}\n当前账户余额：${fmtCny(account.balance_cny, 2, 4)}\n需求：申请补充数据后端 API 额度`;

    dialog.innerHTML = `
      <header class="apiu-dialog-head">
        <h1 id="apiUsagePurchaseTitle">数据后端 API 额度与账户信息</h1>
        <form method="dialog" style="margin:0"><button type="submit" class="apiu-dialog-close" aria-label="关闭弹窗">×</button></form>
      </header>
      <div class="apiu-dialog-body">
        <div class="apiu-dialog-alert">
          <strong>💡 ${esc(policy.headline || '数据后端 API 按实际 Token 用量独立统计')}</strong>
          <span>如需补充数据后端模型路由配额，可复制下方账户与设备标识发送给管理员处理。</span>
        </div>
        <dl class="apiu-account-box">
          <dt>所属账户</dt><dd>${esc(account.account_type_label || `${productName} 账户`)}</dd>
          <dt>账户标识</dt><dd>${esc(account.account_id || '未注册本地账户')}</dd>
          <dt>当前用户名</dt><dd>${esc(account.username || '本地用户')}</dd>
          <dt>本机设备 MAC</dt><dd style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace">${esc(macAddr)}</dd>
          <dt>当前剩余配额</dt><dd>${fmtCny(account.balance_cny, 2, 4)}（${esc(balanceHint)}）</dd>
        </dl>
        <ol class="apiu-dialog-steps">
          ${(policy.instructions || []).map(s => `<li>${esc(s)}</li>`).join('')}
        </ol>
      </div>
      <footer class="apiu-dialog-foot">
        <span class="apiu-copy-status" id="apiuCopyStatus" role="status"></span>
        <button type="button" class="primary-button" id="apiuCopyAccountBtn" autofocus>复制账户与 MAC 信息</button>
        <form method="dialog" style="margin:0"><button type="submit" class="secondary-button">关闭</button></form>
      </footer>
    `;

    const copyBtn = dialog.querySelector('#apiuCopyAccountBtn');
    const copyStatus = dialog.querySelector('#apiuCopyStatus');
    copyBtn.onclick = async () => {
      try {
        await navigator.clipboard.writeText(copyPayload);
        copyStatus.textContent = '✓ 已复制账户信息，发给开发者即可购买额度';
      } catch (_e) {
        copyStatus.textContent = `请手动复制账户标识：${account.account_id}`;
      }
    };

    const supportBtn = dialog.querySelector('#apiuOpenSupportBtn');
    if (supportBtn) {
      supportBtn.onclick = () => { dialog.close(); };
    }

    return dialog;
  }

  function renderPanel() {
    const host = document.getElementById('apiusageView');
    if (!host) return;
    if (uiState.loading && !uiState.data) {
      host.innerHTML = '<section class="panel apiu-page"><p role="status">正在读取后端状态、账户配额与 API 用量统计…</p></section>';
      return;
    }
    if (uiState.error && !uiState.data) {
      host.innerHTML = `<section class="panel apiu-page"><h2>后端状态与用量</h2><p role="alert">${esc(uiState.error)}</p><button type="button" class="primary-button" id="apiuRetryBtn">重新读取</button></section>`;
      const retry = host.querySelector('#apiuRetryBtn');
      if (retry) retry.onclick = () => void loadApiUsagePanel(true);
      return;
    }

    const data = uiState.data;
    if (!data) return;
    const acc = data.account || {};
    const promoCredit = Number(acc.promo_api_credit_cny || 0);
    const balanceUnitNote = promoCredit > 0
      ? `含赠送额度 ${fmtCny(promoCredit, 2, 2)}`
      : '按实际 Token 用量独立计费';
    const sum = data.summary || {};
    const models = data.available_models || [];
    const chartObj = renderBarChartSvg(data);

    host.innerHTML = `
      <section class="panel apiu-page" id="apiUsageDashboard">
        <header class="apiu-header">
          <div>
            <p class="eyebrow">BACKEND TELEMETRY &amp; API USAGE</p>
            <h2>后端状态与用量</h2>
            <p class="apiu-header-sub">${esc(acc.account_notice || '本页面展示数据后端配额、大模型 API 按量消耗明细，以及 RoofTop Lab 本地并行内核状态。')}</p>
          </div>
          <div class="apiu-header-actions">
            <button type="button" class="secondary-button" id="apiuExportCsvBtn">导出 CSV 账单</button>
            <button type="button" class="secondary-button" id="apiuRefreshBtn">刷新用量</button>
          </div>
        </header>

        <section class="apiu-top-grid" aria-label="产品账户资金与区间用量概览">
          <article class="apiu-card apiu-balance-card" id="apiuBalanceCard">
            <div class="apiu-balance-top">
              <span class="apiu-account-badge">💳 ${esc(acc.account_type_label || 'RoofTop Lab 账户（非投资账户）')}</span>
              <small style="color:var(--muted)">账户 ID：${esc(acc.account_id || '—')}</small>
            </div>
            <div class="apiu-balance-main">
              <strong class="apiu-balance-amount" id="apiuBalanceValue">${fmtCny(acc.balance_cny, 2, 4)}</strong>
              <span class="apiu-balance-unit">可用余额 (CNY) · ${esc(balanceUnitNote)}</span>
            </div>
            <div class="apiu-balance-meta">
              <span>今日消费 <strong>${fmtCny(acc.today_spent_cny, 2, 4)}</strong></span>
              <span>本月累计 <strong>${fmtCny(acc.month_spent_cny, 2, 4)}</strong></span>
              <span>累计调用 <strong>${fmtInt(acc.month_calls)} 次</strong></span>
            </div>
            <div class="apiu-balance-actions">
              <button type="button" class="primary-button" id="apiuPurchaseBtn">联系开发者充值 / 购买 API 额度</button>
              <span class="apiu-pay-warning">按实际 Token 用量独立计费</span>
            </div>
          </article>

          <article class="apiu-card">
            <span class="apiu-kpi-label">${esc(data.range_label)}消费金额</span>
            <strong class="apiu-kpi-value">${fmtCny(sum.total_cost_cny, 2, 4)}</strong>
            <span class="apiu-kpi-sub">单次调用均值 ${fmtCny(sum.avg_cost_per_call_cny, 4, 6)}<br>统计区间：${esc(data.start_date)} ~ ${esc(data.end_date)}</span>
          </article>

          <article class="apiu-card">
            <span class="apiu-kpi-label">${esc(data.range_label)} Token 用量</span>
            <strong class="apiu-kpi-value">${fmtCompactTokens(sum.total_tokens)}</strong>
            <span class="apiu-kpi-sub">输入 ${fmtCompactTokens(sum.prompt_tokens)} · 输出 ${fmtCompactTokens(sum.completion_tokens)}<br>上下文缓存命中率 ${Number(sum.cache_hit_rate_pct || 0).toFixed(1)}%</span>
          </article>

          <article class="apiu-card">
            <span class="apiu-kpi-label">${esc(data.range_label)} API 调用次数</span>
            <strong class="apiu-kpi-value">${fmtInt(sum.total_calls)} 次</strong>
            <span class="apiu-kpi-sub">涵盖工作流节点与技能模型调用<br>按实际返回 Token 实时按量记账</span>
          </article>
        </section>

        <section class="apiu-chart-panel" id="apiuChartPanel" aria-label="多周期 API 用量柱状图">
          <div class="apiu-chart-toolbar">
            <div class="apiu-chart-title-group">
              <h3>多周期用量统计柱状图</h3>
              <span class="apiu-chart-range-hint">${esc(data.range_label)}（${esc(data.start_date)} 至 ${esc(data.end_date)} · 北京时间）· 鼠标悬停柱子查看每日/每小时分模型明细</span>
            </div>
            <div class="apiu-controls-row">
              <div class="apiu-segmented" role="group" aria-label="时间周期切换" id="apiuRangeSwitch">
                ${RANGES.map(([k, label]) => `<button type="button" class="apiu-seg-btn" data-apiu-range="${k}" aria-pressed="${uiState.range === k}">${label}</button>`).join('')}
              </div>
              <div class="apiu-segmented" role="group" aria-label="统计指标切换" id="apiuMetricSwitch">
                ${METRICS.map(([k, label]) => `<button type="button" class="apiu-seg-btn" data-apiu-metric="${k}" aria-pressed="${uiState.metric === k}">${label}</button>`).join('')}
              </div>
              <select class="apiu-model-select" id="apiuModelFilter" aria-label="按模型筛选">
                <option value="all" ${uiState.model === 'all' ? 'selected' : ''}>全部模型</option>
                ${models.map(m => `<option value="${esc(m.id)}" ${uiState.model === m.id ? 'selected' : ''}>${esc(m.label)}</option>`).join('')}
              </select>
            </div>
          </div>

          <div class="apiu-legend" aria-label="模型图例">
            ${models.map(m => `<span class="apiu-legend-item"><span class="apiu-legend-dot" style="background:${esc(m.color)}"></span>${esc(m.label)}</span>`).join('')}
          </div>

          <div class="apiu-chart-stage" id="apiuChartStage">
            ${chartObj.svg}
            ${chartObj.hasData ? '' : '<div class="apiu-empty-banner"><span class="apiu-empty-pill">选定周期内暂无 API 调用记录 · 运行事件推演或云端模型路由后将自动按量汇总展示</span></div>'}
            <div class="apiu-tooltip" id="apiuTooltip" hidden></div>
          </div>
        </section>

        <section class="apiu-detail-panel" id="apiuDetailPanel" aria-label="用量明细与按量单价">
          <div class="apiu-detail-tabs" role="tablist" aria-label="计费明细分类">
            <button type="button" role="tab" class="apiu-detail-tab" data-apiu-tab="models" aria-selected="${uiState.detailTab === 'models'}">按模型用量明细</button>
            <button type="button" role="tab" class="apiu-detail-tab" data-apiu-tab="pricing" aria-selected="${uiState.detailTab === 'pricing'}">按量计费单价参考</button>
            <button type="button" role="tab" class="apiu-detail-tab" data-apiu-tab="records" aria-selected="${uiState.detailTab === 'records'}">最近调用计费流水 (${(data.recent_records || []).length})</button>
          </div>
          <div id="apiuDetailBody">${renderDetailTable(data)}</div>
        </section>
      </section>
      <div id="apiusageRuntimeMount" style="margin-top:18px"></div>
    `;

    // Wire controls
    host.querySelectorAll('[data-apiu-range]').forEach(btn => {
      btn.onclick = () => {
        uiState.range = btn.dataset.apiuRange;
        void loadApiUsagePanel(true);
      };
    });
    host.querySelectorAll('[data-apiu-metric]').forEach(btn => {
      btn.onclick = () => {
        uiState.metric = btn.dataset.apiuMetric;
        renderPanel();
      };
    });
    const modelSel = host.querySelector('#apiuModelFilter');
    if (modelSel) {
      modelSel.onchange = () => {
        uiState.model = modelSel.value || 'all';
        void loadApiUsagePanel(true);
      };
    }
    host.querySelectorAll('[data-apiu-tab]').forEach(btn => {
      btn.onclick = () => {
        uiState.detailTab = btn.dataset.apiuTab;
        renderPanel();
      };
    });
    const refreshBtn = host.querySelector('#apiuRefreshBtn');
    if (refreshBtn) refreshBtn.onclick = () => void loadApiUsagePanel(true);

    const exportBtn = host.querySelector('#apiuExportCsvBtn');
    if (exportBtn) {
      exportBtn.onclick = () => {
        const rawUrl = `/api/api-usage/export?range=${encodeURIComponent(uiState.range)}&model=${encodeURIComponent(uiState.model)}`;
        const url = typeof window.__rooftopUrl === 'function' ? window.__rooftopUrl(rawUrl) : rawUrl;
        const a = document.createElement('a');
        a.href = url;
        a.download = `api-usage-${uiState.range}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
      };
    }

    const purchaseBtn = host.querySelector('#apiuPurchaseBtn');
    if (purchaseBtn) {
      purchaseBtn.onclick = () => {
        const dlg = ensurePurchaseDialog(acc);
        if (!dlg.open) dlg.showModal();
      };
    }

    const mshipBtn = host.querySelector('#apiuMembershipBtn');
    if (mshipBtn) {
      mshipBtn.onclick = () => {
        if (typeof window.openRoofTopMembershipModal === 'function') {
          window.openRoofTopMembershipModal();
        } else {
          document.getElementById('rtMembershipBadge')?.click();
        }
      };
    }

    // Wire bar chart hover tooltip
    const stage = host.querySelector('#apiuChartStage');
    const tooltip = host.querySelector('#apiuTooltip');
    if (stage && tooltip) {
      const series = data.series || [];
      const showTip = (idx, clientX, clientY) => {
        const b = series[idx];
        if (!b) return;
        const modelRows = models.map(m => {
          const entry = b.by_model?.[m.id] || { cost_cny: 0, tokens: 0, calls: 0 };
          const v = modelMetricValue(entry, uiState.metric);
          return `<div class="apiu-tooltip-row"><span class="apiu-tooltip-model"><span class="apiu-legend-dot" style="background:${esc(m.color)}"></span>${esc(m.short_label)}</span><strong>${esc(formatMetricValue(v, uiState.metric))}</strong></div>`;
        }).join('');
        tooltip.innerHTML = `
          <div class="apiu-tooltip-head"><span>${esc(b.label)}</span><strong>${esc(formatMetricValue(bucketMetricValue(b, uiState.metric), uiState.metric))}</strong></div>
          ${modelRows}
          <div class="apiu-tooltip-row" style="margin-top:5px;padding-top:5px;border-top:1px dashed var(--line);color:var(--muted)"><span>总 Tokens / 调用</span><span>${fmtCompactTokens(b.total_tokens)} · ${fmtInt(b.total_calls)} 次</span></div>
        `;
        tooltip.hidden = false;
        const rect = stage.getBoundingClientRect();
        const tipW = tooltip.offsetWidth || 220;
        const relX = (clientX ?? (rect.left + rect.width / 2)) - rect.left;
        const relY = (clientY ?? (rect.top + 80)) - rect.top;
        const left = relX + 14 + tipW > rect.width ? Math.max(8, relX - tipW - 14) : Math.max(8, relX + 14);
        const top = Math.max(8, Math.min(rect.height - (tooltip.offsetHeight || 120) - 8, relY - 24));
        tooltip.style.left = `${Math.round(left)}px`;
        tooltip.style.top = `${Math.round(top)}px`;
      };

      stage.querySelectorAll('[data-bar-idx]').forEach(g => {
        const idx = Number(g.dataset.barIdx);
        g.addEventListener('mouseenter', ev => showTip(idx, ev.clientX, ev.clientY));
        g.addEventListener('mousemove', ev => showTip(idx, ev.clientX, ev.clientY));
        g.addEventListener('focus', () => showTip(idx));
        g.addEventListener('mouseleave', () => { tooltip.hidden = true; });
        g.addEventListener('blur', () => { tooltip.hidden = true; });
      });
    }
  }

  let lastFetchedAt = 0;

  async function fetchApiUsageOverview(silent = false) {
    if (uiState.loading && !silent) return;
    const isEn = Boolean(window.RoofTopI18n?.isEn?.());
    const tok = !silent ? (window.RoofTopUiLoading?.begin?.({
      view: 'apiusage',
      key: 'apiusage-load',
      label: isEn ? 'Loading API usage & runtime stats…' : '正在加载用量统计与运行态…',
      maxMs: 22000,
    }) || 0) : 0;
    if (!silent) {
      uiState.loading = true;
      uiState.error = '';
      if (!uiState.data) renderPanel();
    }
    try {
      const qs = new URLSearchParams({
        range: uiState.range,
        metric: uiState.metric,
        model: uiState.model,
      });
      const res = await fetch('/api/api-usage/overview?' + qs.toString());
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error || `HTTP ${res.status}`);
      uiState.data = payload;
      uiState.error = '';
      lastFetchedAt = Date.now();
    } catch (err) {
      if (!uiState.data) uiState.error = `读取 API 用量失败：${err.message}`;
    } finally {
      if (!silent) uiState.loading = false;
      window.RoofTopUiLoading?.end?.(tok);
      if (document.getElementById('apiusageView')?.classList.contains('active') || !silent) {
        renderPanel();
      }
    }
  }

  async function loadApiUsagePanel(force = false) {
    if (!force && uiState.data) {
      renderPanel();
      if (Date.now() - lastFetchedAt > 30000) {
        void fetchApiUsageOverview(true);
      }
      return;
    }
    await fetchApiUsageOverview(false);
  }

  window.preloadApiUsagePanel = () => {
    if (uiState.data || uiState.loading) return Promise.resolve(uiState.data);
    return fetchApiUsageOverview(true);
  };
  window.loadApiUsagePanel = loadApiUsagePanel;
  if (document.getElementById('apiusageView')?.classList.contains('active')) {
    void loadApiUsagePanel();
  }
})();
