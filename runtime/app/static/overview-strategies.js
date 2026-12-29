/* Overview cards for running auto-watch strategies (each rendered as a user's exclusive fund with
 * 当前收益 / 纪律线与图表 (total strategy equity + cash K-line) / 持仓风控).
 * The standalone A-share market index box (#overviewActualPortfolio) is shown ONLY when no strategy is being watched.
 */
(()=>{
const WATCH_STORAGE_KEY='rooftop.user_watch_strategies.v1';
const HISTORY_STORAGE_KEY='rooftop.user_strategy_history_logs.v1';
const watchState={
  accounts:[],
  watchStrategies:[],
  historyLogs:[],
  summary:null,
  tab:{},        // account.id -> 'chart' | 'returns' | 'risk'
  period:{},     // account.id -> '1d' | '1w' | '1mo' | '1q' | '1y'
  riskAsset:{},  // account.id -> symbol
  chartData:{},  // `${account.id}::${period}` -> payload
  chartStates:{},// account.id -> isolated chart state for renderChart()
  loadingChart:{},
  lastSig:'',
};
const appState=()=>typeof state!=='undefined'?state:window.state;
const esc=v=>String(v??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const num=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
const money=v=>num(v)===null?'—':'¥'+v.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const price=v=>num(v)===null?'—':v.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4});
const pct=v=>num(v)===null?'—':`${v>=0?'+':''}${v.toFixed(2)}%`;
const tone=v=>num(v)===null||v===0?'':v>0?'up':'down';
const safePrefix=id=>'sf_'+String(id||'').replace(/[^a-zA-Z0-9]/g,'_')+'_';

function formatWatchModeBadge(account){
  const wc=account?.watch_config||{};
  const gran=String(account?.bar_granularity||wc.bar_granularity||'1d').toLowerCase();
  const rebDays=Math.max(1,Number(account?.rebalance_days??wc.rebalance_days??5)||5);
  const rebBars=Math.max(1,Number(account?.rebalance_bars??wc.rebalance_bars??1)||1);
  const minIv={ '5m':5, '15m':15, '30m':30, '60m':60 }[gran];
  const atMostOnceDaily=!minIv||(rebBars*minIv>=240);
  const timing=String(account?.execution_timing||wc.execution_timing||(atMostOnceDaily?'pre_close':'next_bar_open')).toLowerCase();
  if(minIv){
    if(atMostOnceDaily){
      return timing==='next_open'
        ? `${gran} · 次日开盘 · 每${rebBars}根K线`
        : `${gran} · 停盘前15分钟 14:45 · 每${rebBars}根K线`;
    }
    return rebBars>1?`${gran}分钟线 · 盘中实时买卖点 · 每${rebBars}根K线`:`${gran}分钟线 · 盘中实时买卖点`;
  }
  return timing==='next_open'?`日线 · 次日开盘 · 每${rebDays}日`:`日线 · 停盘前15分钟 14:45 · 每${rebDays}日`;
}

function readLocalJson(key,fallback=[]){
  try{const r=localStorage.getItem(key);return r?JSON.parse(r):fallback;}catch{return fallback;}
}
function writeLocalJson(key,val){
  try{localStorage.setItem(key,JSON.stringify(val));}catch{/* ignore */}
}

function renderTotalUserReturnCard(){
  const metricsEl=document.getElementById('overviewTotalReturnMetrics');
  const quotaEl=document.getElementById('overviewWatchQuotaBadge');
  const summaryEl=document.getElementById('overviewHistoryLogSummary');
  const bodyEl=document.getElementById('overviewHistoryLogBody');
  const gotoBtn=document.querySelector('[data-goto-strategyrefs]');
  if(gotoBtn){
    gotoBtn.onclick=e=>{
      if(window.navigateWorkspace){e.preventDefault();window.navigateWorkspace('strategyrefs');}
    };
  }
  const activeList=watchState.accounts||[];
  const logs=watchState.historyLogs||[];
  const activeInit=activeList.reduce((s,a)=>s+(Number(a.initial_cash)||0),0);
  const activeEq=activeList.reduce((s,a)=>s+(Number(a.equity)||Number(a.initial_cash)||0),0);
  const activePnl=activeEq-activeInit;
  const archInit=logs.reduce((s,h)=>s+(Number(h.initial_cash)||0),0);
  const archFinal=logs.reduce((s,h)=>s+(Number(h.final_cash)||0),0);
  const archPnl=logs.reduce((s,h)=>s+(Number(h.realized_profit)||0),0);
  const totalCap=activeInit+archInit;
  const totalPnl=activePnl+archPnl;
  const totalRetPct=totalCap>0?(totalPnl/totalCap)*100:0;

  if(quotaEl)quotaEl.textContent=`自动盯盘策略配额：${activeList.length} / 10`;
  if(metricsEl){
    metricsEl.innerHTML=`
      <article class="overview-total-kpi">
        <span>用户策略累计总收益（含运行中+已归档）</span>
        <strong class="${tone(totalPnl)}">${totalPnl>=0?'+':''}${money(totalPnl)}</strong>
        <small>累计综合收益率：<b class="${tone(totalRetPct)}">${pct(totalRetPct)}</b> · 累计投入总本金 ${money(totalCap)}</small>
      </article>
      <article class="overview-total-kpi">
        <span>当前运行中策略总净值（${activeList.length} / 10 个）</span>
        <strong>${money(activeEq)}</strong>
        <small>运行中初始总资金 ${money(activeInit)} · 浮动盈亏 <b class="${tone(activePnl)}">${activePnl>=0?'+':''}${money(activePnl)}</b></small>
      </article>
      <article class="overview-total-kpi">
        <span>已归档策略落袋收益（共 ${logs.length} 条记录）</span>
        <strong class="${tone(archPnl)}">${archPnl>=0?'+':''}${money(archPnl)}</strong>
        <small>已归档策略总结算现金 ${money(archFinal)}（已全部卖出变现）</small>
      </article>`;
  }
  if(summaryEl)summaryEl.textContent=`历史运行记录 (${logs.length})`;
  if(bodyEl){
    if(!logs.length){
      bodyEl.innerHTML='<div class="overview-empty">暂无已归档的策略历史运行记录。当您在下方「运行中的策略」点击「归档」时，系统将停止该策略并卖出全部持有资产，完整运行记录将自动保存在此处。</div>';
    }else{
      bodyEl.innerHTML=`<div class="table-wrap"><table>
        <thead><tr><th>策略名称</th><th>开始时间</th><th>归档停止时间</th><th>初始资金量</th><th>清仓结算现金</th><th>实现盈亏 / 收益率</th><th>清仓卖出全部持有资产明细 (Log)</th></tr></thead>
        <tbody>${logs.map(h=>{
          const rp=Number(h.realized_profit||0),rr=Number(h.realized_return_pct||0);
          return `<tr>
            <td><strong>${esc(h.title)}</strong><div class="overview-subline">${esc(h.relative_path||h.cluster_label||'')}</div></td>
            <td>${esc(h.started_at||'—')}</td>
            <td>${esc(h.archived_at||'—')}</td>
            <td>${money(Number(h.initial_cash||0))}</td>
            <td><strong>${money(Number(h.final_cash||0))}</strong></td>
            <td class="${tone(rp)}"><strong>${rp>=0?'+':''}${money(rp)}</strong> (${pct(rr)})</td>
            <td><div class="overview-log-detail">${esc(h.liquidation_summary||'已停止策略并卖出全部持有资产')}</div></td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>`;
    }
  }
}

function renderStrategyReturnsPanel(account){
  const eq=Math.max(Number(account.equity||account.initial_cash||1),1);
  const cashVal=Number(account.cash||0);
  const cashWeight=(cashVal/eq)*100;
  const posList=Array.isArray(account.positions)?account.positions:[];
  const rows=posList.length
    ? posList.map(p=>{
        const mv=Number(p.market_value??(Number(p.quantity||0)*Number(p.current_price??p.cost_price??0)));
        const wt=(mv/eq)*100;
        return `<tr>
      <td><a class="pos-kline-link" href="./?view=marketquote&asset=${encodeURIComponent(p.symbol)}&period=1d" title="点击查看 ${esc(p.name)} (${esc(p.symbol)}) 近3年多周期 K 线"><strong>${esc(p.name)}</strong></a><div class="overview-subline">${esc(p.symbol)}</div></td>
      <td>${esc(p.quantity)}</td>
      <td>${price(p.cost_price)}</td>
      <td>${price(p.current_price??p.lines?.cost)}</td>
      <td>${money(mv)}</td>
      <td>${wt.toFixed(1)}%</td>
      <td class="${tone(p.profit)}">${p.profit!==undefined?`${p.profit>=0?'+':''}${money(p.profit)} (${pct(p.return_pct)})`:'—'}</td>
      <td>止损 ${price(p.lines?.stop_loss)} / 移动止损 ${price(p.lines?.trailing_stop)}</td>
    </tr>`;
      }).join('')
    : '<tr><td colspan="8" class="overview-subline" style="text-align:center;padding:10px">当前持仓为 0（100% 纯现金待命 · 待策略触发调仓通知并收到您的「收到」确认后更新持仓）</td></tr>';
  const cashRow=`<tr class="overview-cash-row">
    <td><strong>可用现金余额</strong><div class="overview-subline">CASH · 计入策略总市值</div></td>
    <td>—</td><td>1.0000</td><td>1.0000</td>
    <td><strong>${money(cashVal)}</strong></td>
    <td>${cashWeight.toFixed(1)}%</td>
    <td>—</td>
    <td>随时待命 / 风险缓冲</td>
  </tr>`;

  return `<div class="overview-watch-meta-strip">
    <span>🕒 <strong>开始时间：</strong>${esc(account.started_at||account.as_of||'—')}</span>
    <span>📊 <strong>执行模式：</strong>${esc(formatWatchModeBadge(account))}</span>
    <span>🛡️ <strong>组合硬止损：</strong>${esc(account.stop_loss_pct??10)}%</span>
    <span>⚡ <strong>盯盘频率：</strong>${esc(account.check_interval||'实时 5 秒级盯盘')}</span>
    <span>🔔 <strong>通知渠道：</strong>${esc(account.notify_channels||'未绑定通知通道')}</span>
  </div>
  <div class="table-wrap"><table>
    <thead><tr><th>组合构成标的</th><th>持仓数量</th><th>成本价</th><th>最新价</th><th>市值</th><th>占比</th><th>浮动盈亏</th><th>纪律线</th></tr></thead>
    <tbody>${rows}${cashRow}</tbody>
  </table></div>`;
}

function renderStrategyChartPanel(account){
  const period=watchState.period[account.id]||'1d';
  const prefix=safePrefix(account.id);
  const periods=[['1d','日K'],['1w','周K'],['1mo','月K'],['1q','季K'],['1y','年K']];
  const eq=Number(account.equity??account.initial_cash??0);
  const initCash=Number(account.initial_cash||1);
  const retPct=num(account.return_pct)??(((eq/initCash)-1)*100);
  return `<div class="strat-fund-chart-shell" data-fund-shell="${esc(account.id)}">
    <div class="quote-row strat-fund-quote-row">
      <div><span>总市值（含现金）</span><strong>${money(eq)}</strong></div>
      <span class="change-pill ${tone(retPct)}">${pct(retPct)}</span>
      <div class="legend">
        <span class="current">总市值 K 线</span>
        <span class="cost">初始本金线</span>
        <span class="stop">组合止损红线</span>
        <span class="profit">组合止盈线</span>
      </div>
      <div class="period-selector" role="group" aria-label="策略总市值图表周期" style="margin-left:auto">
        ${periods.map(([k,lbl])=>`<button type="button" class="period-button ${k===period?'active':''}" data-fund-period="${esc(k)}" data-fund-acc="${esc(account.id)}">${esc(lbl)}</button>`).join('')}
      </div>
    </div>
    <div id="${esc(prefix)}chart" class="chart strat-fund-chart-host" role="img" aria-label="${esc(account.name)} 策略总市值 K 线">
      <div class="empty-state">正在合成策略总市值（持仓 + 现金）K 线…</div>
    </div>
    <p class="chart-help">鼠标滚轮缩放横轴 · 按住左键拖动 · 悬停查看策略总市值 OHLC / 区间涨幅与组合纪律线</p>
  </div>`;
}

function renderStrategyRiskPanel(account){
  const positions=account.positions||[];
  const selSym=watchState.riskAsset[account.id]&&positions.some(p=>p.symbol===watchState.riskAsset[account.id])
    ? watchState.riskAsset[account.id]
    : (positions[0]?.symbol||'');
  watchState.riskAsset[account.id]=selSym;
  const selPos=positions.find(p=>p.symbol===selSym)||null;

  const initCash=Number(account.initial_cash||100000);
  const eq=Number(account.equity??initCash);
  const stopPct=Number(account.stop_loss_pct??10);
  const stopLine=initCash*(1-stopPct/100);
  const trailLine=Math.max(eq,initCash)*(1-(stopPct*0.6)/100);
  const tpLine=initCash*(1+(stopPct*2.2)/100);
  const fundSeverity=eq<=stopLine?'danger':eq>=tpLine?'positive':'normal';
  const fundStatus=eq<=stopLine?'已触及组合止损红线 · 建议复核减仓':eq>=tpLine?'已触及组合止盈目标 · 可分批锁定收益':'组合运行在纪律安全区间内';

  const rules=(account.risk||[]).map(r=>`<div class="line-item"><span>${esc(r.label)}</span><strong>${esc(r.value)}${esc(r.unit)}</strong></div>`).join('');
  const tableRows=positions.map(p=>{
    const cur=Number(p.current_price??p.cost_price??0);
    const sl=num(p.lines?.stop_loss),tl=num(p.lines?.trailing_stop),tp=num(p.lines?.take_profit);
    const hitSl=sl!==null&&cur<=sl;
    const hitTp=tp!==null&&cur>=tp;
    const statusTxt=hitSl?'触及止损线':hitTp?'触及止盈线':'纪律区间内';
    return `<tr class="${p.symbol===selSym?'is-selected-row':''}">
      <td><a class="pos-kline-link" href="./?view=marketquote&asset=${encodeURIComponent(p.symbol)}&period=1d" title="点击查看 ${esc(p.name)} (${esc(p.symbol)}) 近3年多周期 K 线"><strong>${esc(p.name)}</strong></a><div class="overview-subline">${esc(p.symbol)}</div></td>
      <td>${esc(p.quantity)}</td>
      <td>${price(p.cost_price)}</td>
      <td>${price(cur)}</td>
      <td>${sl!==null?price(sl):'—'}</td>
      <td>${tl!==null?price(tl):'—'}</td>
      <td>${tp!==null?price(tp):'—'}</td>
      <td><span class="status-tag">${statusTxt}</span></td>
    </tr>`;
  }).join('');

  const posDetail=selPos?`
    <div class="discipline-card ${num(selPos.lines?.stop_loss)!==null&&Number(selPos.current_price)<=selPos.lines.stop_loss?'danger':'normal'}">
      <div class="status">${esc(selPos.name)}（${esc(selPos.symbol)}）· ${num(selPos.lines?.stop_loss)!==null&&Number(selPos.current_price)<=selPos.lines.stop_loss?'卖出红线复核':'纪律区间内'}</div>
      <p>当前持仓 ${esc(selPos.quantity)} 股，成本 ${price(selPos.cost_price)}，最新价 ${price(selPos.current_price)}，市值 ${money(selPos.market_value)}，盈亏 ${pct(selPos.return_pct)}。</p>
    </div>
    <div class="line-list">
      <div class="line-row"><i style="background:#ff5e6c"></i><span>止损红线</span><strong>¥ ${price(selPos.lines?.stop_loss)}</strong></div>
      <div class="line-row"><i style="background:#f59e0b"></i><span>移动止损线</span><strong>¥ ${price(selPos.lines?.trailing_stop)}</strong></div>
      <div class="line-row"><i style="background:#68a9ff"></i><span>持仓成本线</span><strong>¥ ${price(selPos.lines?.cost??selPos.cost_price)}</strong></div>
      <div class="line-row"><i style="background:#31d6a0"></i><span>止盈目标线</span><strong>¥ ${price(selPos.lines?.take_profit)}</strong></div>
    </div>`
    :'<div class="overview-mini-empty">当前策略空仓待命，暂无单个标的持仓纪律线。</div>';

  return `<div class="strat-risk-layout">
    <div class="strat-risk-fund-box">
      <div class="panel-head"><h4>策略整体风控纪律</h4></div>
      <div class="discipline-card ${fundSeverity}">
        <div class="status">${esc(fundStatus)}</div>
        <p>当前组合总市值（含现金）${money(eq)}，初始本金 ${money(initCash)}，硬止损阈值 ${stopPct}%。</p>
      </div>
      <div class="line-list">
        <div class="line-row"><i style="background:#ff5e6c"></i><span>组合硬止损红线</span><strong>${money(stopLine)}</strong></div>
        <div class="line-row"><i style="background:#f59e0b"></i><span>组合移动止损线</span><strong>${money(trailLine)}</strong></div>
        <div class="line-row"><i style="background:#68a9ff"></i><span>初始本金基准线</span><strong>${money(initCash)}</strong></div>
        <div class="line-row"><i style="background:#31d6a0"></i><span>组合止盈目标线</span><strong>${money(tpLine)}</strong></div>
      </div>
      <div class="strat-risk-params">
        <h5>风控与盯盘参数</h5>
        <div class="line-list">${rules||'<p class="overview-mini-empty">默认风控参数</p>'}</div>
      </div>
    </div>
    <div class="strat-risk-holdings-box">
      <div class="panel-head">
        <h4>持仓标的风控明细</h4>
        ${positions.length?`<label>标的 <select data-fund-risk-select="${esc(account.id)}" aria-label="选择持仓标的查看风控">${positions.map(p=>`<option value="${esc(p.symbol)}" ${p.symbol===selSym?'selected':''}>${esc(p.name)} (${esc(p.symbol)})</option>`).join('')}</select></label>`:''}
      </div>
      ${posDetail}
      <div class="table-wrap" style="margin-top:12px"><table>
        <thead><tr><th>标的</th><th>份额</th><th>成本</th><th>最新价</th><th>止损价</th><th>移动止损</th><th>止盈价</th><th>状态</th></tr></thead>
        <tbody>${tableRows||'<tr><td colspan="8">当前空仓待命</td></tr>'}</tbody>
      </table></div>
      <div style="margin-top:10px;display:flex;justify-content:flex-end">
        <button type="button" class="primary-button" data-fund-recheck="${esc(account.id)}">重新执行纪律检查</button>
      </div>
    </div>
  </div>`;
}

function renderPendingConfirmBanner(account){
  const list=Array.isArray(account.pending_confirmations)?account.pending_confirmations:[];
  if(!list.length)return '';
  const latest=list[0];
  const sendCount=Math.max(1,Number(latest.send_count||1));
  const resendInfo=sendCount>1?` · 已重发第 ${sendCount-1} 次`:'';
  const legs=Array.isArray(latest.legs)?latest.legs:[];
  const legsHtml=legs.map(lg=>{
    const isBuy=String(lg.action||'').toUpperCase()==='BUY';
    return `<span style="display:inline-flex;align-items:center;gap:4px;padding:3px 8px;border-radius:6px;font-size:12px;font-weight:600;background:${isBuy?'rgba(49,214,160,.14)':'rgba(255,94,108,.14)'};color:${isBuy?'#31d6a0':'#ff5e6c'}">${isBuy?'【买入】':'【卖出】'}${esc(lg.name||lg.symbol)}(${esc(lg.symbol)}) ¥${price(Number(lg.price||0))} × ${esc(lg.quantity)}股</span>`;
  }).join(' ');
  return `<div class="overview-pending-confirm-banner" style="margin:0 0 12px;padding:12px 14px;border-radius:10px;background:rgba(245,185,66,.10);border:1px solid rgba(245,185,66,.38);display:flex;flex-direction:column;gap:8px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <strong style="color:#f5b942;font-size:13px">📨 已向「${esc(account.notify_channels||'绑定通知渠道')}」发送调仓通知（确认号 ${esc(latest.confirm_id)}${esc(resendInfo)}）· 待回复「收到」同步持仓</strong>
      <span class="overview-subline">${esc(latest.reason||'')}</span>
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap">${legsHtml}</div>
    <div class="overview-subline">💡 交易时段内每 3 分钟未确认将自动重发；回复 <strong>「收到」</strong>（或 <code>收到 ${esc(latest.confirm_id)}</code>）同步持仓，回复 <strong>「不接受调仓内容」</strong>（或当日收盘前未回复）则今日持仓不变、下一交易日重新按策略判断。</div>
  </div>`;
}

function renderCard(account){
  const tab=watchState.tab[account.id]||'chart';
  const sid=account.strategy_id||String(account.id||'').replace(/^watch-/,'');
  const eq=Number(account.equity??account.initial_cash??0);
  const mv=Number(account.market_value??Math.max(0,eq-Number(account.cash||0)));
  const cashVal=Number(account.cash||0);
  const hasPending=Array.isArray(account.pending_confirmations)&&account.pending_confirmations.length>0;

  return `<article class="panel overview-account-card strat-fund-card" data-strategy-card="${esc(account.id)}">
    <header class="overview-account-head">
      <div>
        <span class="overview-account-kind">🟢 自动盯盘运行中 · 开始时间：${esc(account.started_at||account.as_of||'—')}</span>
        <h3>${esc(account.name||account.title)}</h3>
      </div>
      <div class="overview-card-head-actions">
        <span class="overview-watch-mode-badge" data-watch-mode-badge>${esc(formatWatchModeBadge(account))}</span>
        <span class="overview-init-cash-badge">初始资金：${money(account.initial_cash)}</span>
        <button type="button" class="primary-button" data-eval-strategy="${esc(sid)}" title="立即按最新行情截面评估策略目标权重并向已绑定通知渠道推送调仓通知">${hasPending?'🔄 重新检测并重发调仓通知':'📡 立即检测并推送调仓通知'}</button>
        <button type="button" class="secondary-button overview-archive-btn" data-archive-strategy="${esc(sid)}" title="停止该策略并卖出全部持有资产，转入策略历史运行记录 Log">⏹ 归档（停止并卖出全部资产）</button>
      </div>
    </header>
    ${renderPendingConfirmBanner(account)}
    <div class="overview-account-metrics">
      <div><span>策略总市值（含现金）</span><strong>${money(eq)}</strong></div>
      <div><span>持仓市值 / 可用现金</span><strong>${money(mv)}</strong><small class="overview-subline">现金 ${money(cashVal)}</small></div>
      <div><span>累计收益</span><strong class="${tone(account.profit)}">${Number(account.profit||0)>=0?'+':''}${money(account.profit)} · ${pct(account.return_pct)}</strong></div>
      <div><span>初始投入本金</span><strong>${money(account.initial_cash)}</strong></div>
    </div>
    <nav class="overview-card-tabs" role="tablist" aria-label="${esc(account.name)} 策略盯盘详情">
      <button type="button" role="tab" aria-selected="${tab==='returns'}" data-card-tab="returns">当前收益</button>
      <button type="button" role="tab" aria-selected="${tab==='chart'}" data-card-tab="chart">总市值（K线图）</button>
      <button type="button" role="tab" aria-selected="${tab==='risk'}" data-card-tab="risk">持仓风控</button>
    </nav>
    <div class="overview-card-body">
      ${tab==='returns'?renderStrategyReturnsPanel(account):tab==='risk'?renderStrategyRiskPanel(account):renderStrategyChartPanel(account)}
    </div>
  </article>`;
}

async function mountStrategyFundChart(account){
  const card=document.querySelector(`[data-strategy-card="${CSS.escape(account.id)}"]`);
  if(!card)return;
  const period=watchState.period[account.id]||'1d';
  const prefix=safePrefix(account.id);
  const host=card.querySelector(`#${CSS.escape(prefix+'chart')}`);
  if(!host)return;

  const cacheKey=`${account.id}::${period}`;
  let payload=watchState.chartData[cacheKey];
  if(!payload){
    if(watchState.loadingChart[cacheKey])return;
    watchState.loadingChart[cacheKey]=true;
    const isEn=Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken=window.RoofTopUiLoading?.begin?.({
      view:'overview',
      key:`strategy-chart:${cacheKey}`,
      label:isEn?'Loading strategy K-line history…':'正在加载盯盘策略完整 K 线历史…',
      sublabel:`${account.name||account.id} · ${period}`,
      maxMs:24000,
    })||0;
    const ctrl=window.RoofTopViewAbort?.begin?.(`overviewStrategyChart:${account.id}`);
    try{
      const r=await fetch(
        `/api/overview/strategy-chart?account=${encodeURIComponent(account.id)}&symbol=__FUND__&period=${encodeURIComponent(period)}`,
        ctrl?{signal:ctrl.signal}:undefined
      );
      const d=await r.json().catch(()=>({}));
      if(!r.ok)throw new Error(d.error||`HTTP ${r.status}`);
      payload=d;
      watchState.chartData[cacheKey]=payload;
    }catch(err){
      if(err?.name==='AbortError')return;
      host.innerHTML=`<div class="empty-state">策略总市值 K 线加载失败：${esc(err.message)}</div>`;
      return;
    }finally{
      delete watchState.loadingChart[cacheKey];
      window.RoofTopUiLoading?.end?.(loadToken);
    }
  }

  // Re-query host in case card re-rendered while fetching
  const freshCard=document.querySelector(`[data-strategy-card="${CSS.escape(account.id)}"]`);
  const freshHost=freshCard?.querySelector(`#${CSS.escape(prefix+'chart')}`);
  if(!freshCard||!freshHost)return;
  const chartState=watchState.chartStates[account.id]||(watchState.chartStates[account.id]={period,chartWindow:null});
  chartState.period=period;
  const context={
    root:freshCard,
    prefix,
    state:chartState,
    query:sel=>{
      if(sel==='#chart')return freshHost;
      if(sel.startsWith('#'))return freshCard.querySelector(sel)||freshCard.querySelector('#'+prefix+sel.slice(1));
      return freshCard.querySelector(sel);
    },
  };
  if(typeof window.renderChart==='function'){
    window.renderChart(payload,context);
  }
}

async function evaluateStrategyNow(strategyId,btnEl){
  if(!strategyId)return;
  const origTxt=btnEl?btnEl.textContent:'';
  if(btnEl){btnEl.disabled=true;btnEl.textContent='正在计算并推送…';}
  try{
    const r=await fetch('/api/overview/strategies/evaluate',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({strategy_id:strategyId,force:true})
    });
    const d=await r.json().catch(()=>({}));
    if(!r.ok)throw new Error(d.error||'调仓检测失败');
    watchState.accounts=d.accounts||[];
    watchState.watchStrategies=d.watch_strategies||watchState.accounts;
    watchState.historyLogs=d.history_logs||[];
    watchState.summary=d.user_return_summary||null;
    writeLocalJson(WATCH_STORAGE_KEY,watchState.watchStrategies);
    watchState.lastSig='';
    render();
    const disp=d.watch_eval?.dispatched||[];
    if(disp.length){
      const firstDisp=disp[0];
      window.showToast?.(
        firstDisp.resent
          ?`已重发调仓通知（确认号 ${firstDisp.confirm_id}，累计第 ${firstDisp.send_count||2} 次发送），回复「收到」后自动同步仓位`
          :`已向绑定通知渠道推送调仓通知（确认号 ${firstDisp.confirm_id}），回复「收到」后自动同步仓位`
      );
    }else{
      const skip0=d.watch_eval?.skipped?.[0]||{};
      const reason=skip0.reason||'';
      if(reason==='OUTSIDE_TRADING_HOURS'){
        const tradingSession=skip0.trading_session||'交易日可交易时段';
        window.showToast?.('当前不在对应标的可交易时段（'+tradingSession+'），调仓邮件仅在可交易时段内自动发出');
      }else if(reason==='AWAITING_PRE_CLOSE_WINDOW'){
        window.showToast?.('当前为日线尾盘调仓模式，常规调仓将在 14:45–14:57 触发，盘中仅对止损风控红线实时预警');
      }else if(reason==='REBALANCE_CADENCE_WAIT'){
        window.showToast?.('尚未到达设定调仓周期，当前持仓维持不变（盘中止损风控实时生效）');
      }else if(reason==='SAME_BAR_ALREADY_EVALUATED'||reason==='REBALANCE_BAR_CADENCE_WAIT'){
        window.showToast?.('当前K线周期已评估或未达调仓间隔，等待下一根完整K线收盘');
      }else if(reason==='DECLINED_TODAY'){
        window.showToast?.('今日已收到「不接受调仓内容」回复，今日持仓保持不变，下一交易日将继续按策略运行判断');
      }else if(reason==='ALREADY_REBALANCED_TODAY'){
        window.showToast?.('今日已完成调仓确认，受 A 股 T+1 与日频调仓纪律约束，今日不再重复调仓，下一交易日将继续按策略运行判断');
      }else if(reason==='ALREADY_ALIGNED'||reason==='BELOW_REBALANCE_BAND'){
        window.showToast?.('当前持仓与策略最新目标权重一致，暂无需调仓');
      }else{
        window.showToast?.('已完成盯盘检测，当前暂无新调仓信号');
      }
    }
  }catch(err){
    window.showToast?.(err.message||'调仓检测失败');
  }finally{
    if(btnEl){btnEl.disabled=false;if(origTxt)btnEl.textContent=origTxt;}
  }
}

async function archiveStrategy(strategyId,btnEl){
  if(!strategyId)return;
  if(btnEl)btnEl.disabled=true;
  try{
    const r=await fetch('/api/overview/strategies/archive',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({strategy_id:strategyId})
    });
    const d=await r.json();
    if(!r.ok)throw new Error(d.error||'归档失败');
    watchState.accounts=d.accounts||[];
    watchState.watchStrategies=d.watch_strategies||watchState.accounts;
    watchState.historyLogs=d.history_logs||[];
    watchState.summary=d.user_return_summary||null;
    writeLocalJson(WATCH_STORAGE_KEY,watchState.watchStrategies);
    writeLocalJson(HISTORY_STORAGE_KEY,watchState.historyLogs);
    watchState.lastSig='';
    render();
    const detailsEl=document.getElementById('overviewHistoryLogDetails');
    if(detailsEl)detailsEl.open=true;
  }catch(err){
    const curWatch=readLocalJson(WATCH_STORAGE_KEY,[]);
    const target=curWatch.find(x=>(x.strategy_id||String(x.id||'').replace(/^watch-/,''))===strategyId);
    if(target){
      const nowStr=new Date().toLocaleString('zh-CN',{hour12:false});
      const initCash=Number(target.initial_cash||100000);
      const finalCash=Number(target.equity||initCash);
      const profit=finalCash-initCash;
      const retPct=initCash>0?(profit/initCash)*100:0;
      const posNames=(target.positions||[]).map(p=>`卖出 ${p.symbol} ${p.name} ${p.quantity} 股`).join('；')||'无持仓标的';
      const newLog={
        strategy_id:strategyId,
        title:target.title||target.name||strategyId,
        cluster_label:target.cluster_label||'',
        relative_path:target.relative_path||'',
        initial_cash:initCash,
        final_cash:finalCash,
        realized_profit:profit,
        realized_return_pct:retPct,
        started_at:target.started_at||nowStr,
        archived_at:nowStr,
        liquidation_summary:`策略已停止并全仓卖出全部持有资产（${posNames}），结算现金 ¥${finalCash.toLocaleString('zh-CN',{minimumFractionDigits:2})}。`
      };
      const nextWatch=curWatch.filter(x=>(x.strategy_id||String(x.id||'').replace(/^watch-/,''))!==strategyId);
      const nextLogs=[newLog,...readLocalJson(HISTORY_STORAGE_KEY,[])];
      writeLocalJson(WATCH_STORAGE_KEY,nextWatch);
      writeLocalJson(HISTORY_STORAGE_KEY,nextLogs);
      watchState.accounts=nextWatch;
      watchState.watchStrategies=nextWatch;
      watchState.historyLogs=nextLogs;
      watchState.lastSig='';
      render();
    }
  }finally{
    if(btnEl)btnEl.disabled=false;
  }
}

function getWatchedHoldingsSnapshot(){
  const accounts=Array.isArray(watchState.accounts)?watchState.accounts:[];
  const bySymbol=new Map();
  let totalEquity=0,totalInitCash=0,totalMarketValue=0,totalProfit=0;
  accounts.forEach(acc=>{
    const initCash=Number(acc.initial_cash||0);
    const eq=Number(acc.equity??initCash);
    totalInitCash+=initCash;
    totalEquity+=eq;
    (Array.isArray(acc.positions)?acc.positions:[]).forEach(p=>{
      if(!p||!p.symbol)return;
      const qty=Number(p.quantity||0);
      const cost=Number(p.cost_price??p.lines?.cost??0);
      const cur=Number(p.current_price??p.lines?.cost??cost);
      const mv=Number(p.market_value??(qty*cur));
      const prof=Number(p.profit??(mv-qty*cost));
      totalMarketValue+=mv;
      totalProfit+=prof;
      const prev=bySymbol.get(p.symbol);
      if(!prev){
        bySymbol.set(p.symbol,{
          symbol:p.symbol,
          name:p.name||p.symbol,
          quantity:qty,
          cost_price:cost,
          current_price:cur,
          market_value:mv,
          profit:prof,
          pnl_pct:qty*cost>0?(prof/(qty*cost))*100:Number(p.return_pct||0),
          has_reliable_price:Number.isFinite(cur)&&cur>0,
          lines:p.lines||{cost,stop_loss:cost*0.92,trailing_stop:cur*0.92,take_profit:cost*1.2},
          discipline:{action:'HOLD_DISCIPLINE',severity:'normal',reason:`自动盯盘策略持仓（${acc.name||acc.title||'运行中策略'}）`},
          price_source:'自动盯盘策略',
          price_observed_at:acc.as_of||acc.started_at||'',
          session:{label:'自动盯盘'},
        });
      }else{
        const nextQty=prev.quantity+qty;
        const prevCostSum=prev.quantity*prev.cost_price;
        const nextCost=nextQty>0?(prevCostSum+qty*cost)/nextQty:prev.cost_price;
        const nextMv=prev.market_value+mv;
        const nextProf=prev.profit+prof;
        prev.quantity=nextQty;
        prev.cost_price=nextCost;
        prev.market_value=nextMv;
        prev.profit=nextProf;
        prev.pnl_pct=nextQty*nextCost>0?(nextProf/(nextQty*nextCost))*100:prev.pnl_pct;
      }
    });
  });
  const positions=[...bySymbol.values()];
  const totalPnl=totalEquity-totalInitCash;
  return {
    strategyCount:accounts.length,
    hasActiveStrategies:accounts.length>0,
    hasHoldings:positions.length>0||accounts.length>0,
    positions,
    totalMarketValue:totalEquity>0?totalEquity:totalMarketValue,
    totalEquity,
    totalInitCash,
    totalProfit:totalPnl,
  };
}

function syncSummaryCardsFromWatch(){
  const s=appState();
  const manualPortfolio=s?.dashboard?.portfolio;
  const manualPositions=Array.isArray(manualPortfolio?.positions)?manualPortfolio.positions:[];
  const snap=getWatchedHoldingsSnapshot();
  if(!manualPositions.length&&snap.hasHoldings){
    const valEl=document.getElementById('portfolioValue');
    const pnlEl=document.getElementById('portfolioPnl');
    if(valEl)valEl.textContent=money(snap.totalEquity);
    if(pnlEl){
      pnlEl.textContent=`${snap.totalProfit>=0?'+':''}${money(snap.totalProfit)}`;
      pnlEl.className=snap.totalProfit>=0?'positive':'negative';
    }
  }
  updatePortfolio(manualPortfolio||{positions:[]});
}

function bindCardBodyHandlers(card,acc){
  card.querySelectorAll('[data-fund-period]').forEach(btn=>{
    btn.onclick=()=>{
      const accId=btn.dataset.fundAcc;
      const per=btn.dataset.fundPeriod;
      if(!accId||!per)return;
      watchState.period[accId]=per;
      if(watchState.chartStates[accId])watchState.chartStates[accId].chartWindow=null;
      updateCardBodyInPlace(accId);
    };
  });
  card.querySelectorAll('[data-fund-risk-select]').forEach(sel=>{
    sel.onchange=()=>{
      watchState.riskAsset[sel.dataset.fundRiskSelect]=sel.value;
      updateCardBodyInPlace(sel.dataset.fundRiskSelect);
    };
  });
  card.querySelectorAll('[data-fund-recheck]').forEach(btn=>{
    btn.onclick=()=>{
      const target=watchState.accounts.find(a=>a.id===btn.dataset.fundRecheck)||acc;
      if(!target)return;
      const eq=Number(target.equity??target.initial_cash??0),init=Number(target.initial_cash||1);
      const stopLine=init*(1-Number(target.stop_loss_pct??10)/100);
      const msg=eq<=stopLine
        ?`纪律复检完成：「${target.name}」当前总市值 ${money(eq)} 已低于止损线 ${money(stopLine)}，请尽快复核！`
        :`纪律复检完成：「${target.name}」总市值 ${money(eq)} 及全部 ${(target.positions||[]).length} 只持仓均处于纪律安全区间内。`;
      if(typeof window.showToast==='function')window.showToast(msg);
    };
  });
}

function updateCardBodyInPlace(accId){
  const acc=watchState.accounts.find(a=>a.id===accId);
  const card=document.querySelector(`[data-strategy-card="${CSS.escape(accId)}"]`);
  if(!acc||!card){render();return;}
  const tab=watchState.tab[acc.id]||'chart';
  const topBefore=card.getBoundingClientRect().top;
  const prevScrollY=window.scrollY;
  const body=card.querySelector('.overview-card-body');

  card.querySelectorAll('[data-card-tab]').forEach(btn=>{
    const sel=btn.dataset.cardTab===tab;
    btn.setAttribute('aria-selected',String(sel));
    btn.tabIndex=sel?0:-1;
  });

  if(body){
    const prevH=body.offsetHeight;
    if(tab==='chart'){
      body.style.minHeight=`${Math.max(prevH,710)}px`;
    }
    body.innerHTML=tab==='returns'?renderStrategyReturnsPanel(acc):tab==='risk'?renderStrategyRiskPanel(acc):renderStrategyChartPanel(acc);
    bindCardBodyHandlers(card,acc);
    if(tab==='chart'){
      const period=watchState.period[acc.id]||'1d';
      const cached=watchState.chartData[`${acc.id}::${period}`];
      if(cached){
        void mountStrategyFundChart(acc);
        body.style.minHeight='';
      }else{
        void mountStrategyFundChart(acc).finally(()=>{body.style.minHeight='';});
      }
    }else{
      body.style.minHeight='';
    }
  }
  watchState.lastSig=JSON.stringify([watchState.accounts,watchState.historyLogs,watchState.tab,watchState.period,watchState.riskAsset]);

  const restoreAnchor=()=>{
    const freshCard=document.querySelector(`[data-strategy-card="${CSS.escape(accId)}"]`);
    if(!freshCard)return;
    const delta=freshCard.getBoundingClientRect().top-topBefore;
    if(Math.abs(delta)>1){
      window.scrollBy(0,delta);
    }else if(tab==='chart'&&window.scrollY<prevScrollY-2){
      window.scrollTo(0,prevScrollY);
    }
  };
  restoreAnchor();
  requestAnimationFrame(restoreAnchor);
}

function render(){
  const root=document.getElementById('overviewStrategyCards'),count=document.getElementById('overviewStrategyCount');
  const nextSig=JSON.stringify([watchState.accounts,watchState.historyLogs,watchState.tab,watchState.period,watchState.riskAsset]);
  if(watchState.lastSig===nextSig&&root?.children?.length){
    syncSummaryCardsFromWatch();
    return;
  }
  const prevScrollY=window.scrollY;
  const overviewActive=document.getElementById('overviewView')?.classList.contains('active');
  watchState.lastSig=nextSig;
  renderTotalUserReturnCard();
  if(!root||!count)return;
  count.hidden=false;
  count.textContent=`当前运行中 ${watchState.accounts.length} / 10 个自动盯盘策略`;
  root.innerHTML=watchState.accounts.length
    ? watchState.accounts.map(renderCard).join('')
    : `<div class="overview-empty">当前暂无运行中的自动盯盘策略（0 / 10）。请前往「<strong>因子&amp;策略市场</strong>」点击「收藏并使用」后启动自动盯盘；未启用策略盯盘时，下方显示 A 股大盘基准行情。</div>`;

  root.querySelectorAll('[data-strategy-card]').forEach(card=>{
    const id=card.dataset.strategyCard;
    const acc=watchState.accounts.find(a=>a.id===id);
    card.querySelectorAll('[data-card-tab]').forEach(btn=>{
      btn.onclick=()=>{
        watchState.tab[id]=btn.dataset.cardTab;
        updateCardBodyInPlace(id);
      };
    });
    const nav=card.querySelector('[role="tablist"]');
    if(nav){
      nav.addEventListener('keydown',event=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
        const buttons=[...nav.querySelectorAll('[role="tab"]')];
        const index=buttons.indexOf(document.activeElement);
        if(index<0)return;
        event.preventDefault();
        const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
        buttons[next].focus({preventScroll:true});
        buttons[next].click();
      });
    }
    if(acc)bindCardBodyHandlers(card,acc);
  });
  root.querySelectorAll('[data-eval-strategy]').forEach(btn=>{
    btn.onclick=()=>evaluateStrategyNow(btn.dataset.evalStrategy,btn);
  });
  root.querySelectorAll('[data-archive-strategy]').forEach(btn=>{
    btn.onclick=()=>archiveStrategy(btn.dataset.archiveStrategy,btn);
  });

  syncSummaryCardsFromWatch();

  // Mount interactive strategy total-equity K-line charts for any strategy card currently on the 'chart' tab
  watchState.accounts.forEach(acc=>{
    const tab=watchState.tab[acc.id]||'chart';
    if(tab==='chart'){
      void mountStrategyFundChart(acc);
    }
  });
  if(overviewActive&&prevScrollY>0&&Math.abs(window.scrollY-prevScrollY)>4){
    window.scrollTo(0,prevScrollY);
  }
}

async function loadOverviewStrategies(){
  try{
    const r=await fetch('/api/overview/strategies');
    if(!r.ok)throw new Error('HTTP '+r.status);
    const d=await r.json();
    const serverAccounts=Array.isArray(d.accounts)?d.accounts:[];
    const serverLogs=Array.isArray(d.history_logs)?d.history_logs:[];
    watchState.accounts=serverAccounts;
    watchState.watchStrategies=Array.isArray(d.watch_strategies)?d.watch_strategies:serverAccounts;
    watchState.historyLogs=serverLogs;
    watchState.summary=d.user_return_summary||null;
    writeLocalJson(WATCH_STORAGE_KEY,watchState.watchStrategies);
    writeLocalJson(HISTORY_STORAGE_KEY,watchState.historyLogs);
    render();
  }catch{
    watchState.accounts=readLocalJson(WATCH_STORAGE_KEY,[]);
    watchState.watchStrategies=watchState.accounts;
    watchState.historyLogs=readLocalJson(HISTORY_STORAGE_KEY,[]);
    render();
  }
}

function riskTable(positions){
  return positions.length?`<div class="table-wrap"><table><thead><tr><th>标的</th><th>份额</th><th>成本</th><th>止损价</th><th>移动止损价</th><th>止盈价</th></tr></thead><tbody>${positions.map(p=>`<tr><td><a class="pos-kline-link" href="./?view=marketquote&asset=${encodeURIComponent(p.symbol)}&period=1d" title="点击查看 ${esc(p.name)} (${esc(p.symbol)}) 近3年多周期 K 线"><strong>${esc(p.name)}</strong></a><div class="overview-subline">${esc(p.symbol)}</div></td><td>${esc(p.quantity)}</td>${['cost','stop_loss','trailing_stop','take_profit'].map(key=>`<td>${num(p.lines?.[key])!==null?price(p.lines[key]):'—'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'<div class="overview-empty">当前无持仓标的</div>';
}

function setActualTab(tabName){
  const actual=document.getElementById('overviewActualPortfolio');
  if(!actual)return;
  actual.dataset.actualTab=tabName;
  actual.querySelectorAll('button[data-actual-tab]').forEach(b=>{
    const selected=b.dataset.actualTab===tabName;
    b.setAttribute('aria-selected',String(selected));
    b.tabIndex=selected?0:-1;
  });
  const s=appState();
  if(tabName==='chart'&&s?.chart&&typeof renderChart==='function'){
    requestAnimationFrame(()=>renderChart(s.chart));
  }
  if(tabName==='risk'){
    const picker=document.getElementById('actualRiskAsset');
    const assetSelect=document.getElementById('assetSelect');
    if(picker?.value&&assetSelect&&typeof selectAsset==='function'){
      assetSelect.value=picker.value;
      void selectAsset(picker.value);
    }
  }
}

function updatePortfolio(portfolio){
  const manualPositions=Array.isArray(portfolio?.positions)?portfolio.positions:[];
  const hasActiveWatched=Array.isArray(watchState.accounts)&&watchState.accounts.length>0;
  const actual=document.getElementById('overviewActualPortfolio');
  const kindEl=document.getElementById('overviewActualKind');
  const titleEl=document.getElementById('overviewActualTitle');
  const chartTitleEl=document.getElementById('actualChartTitleText');

  // Show the standalone A-share market index box ONLY when there are NO active watched strategies!
  if(actual){
    actual.hidden=hasActiveWatched;
    if(hasActiveWatched)return;
  }

  const empty=manualPositions.length===0;
  if(actual){
    const wasEmpty=actual.dataset.emptyPositions==='true';
    const initialized=actual.dataset.tabInitialized==='true';
    actual.dataset.emptyPositions=empty?'true':'false';
    actual.dataset.tabInitialized='true';
    if(!initialized){
      if(empty)setActualTab('chart');
    }else if(wasEmpty!==empty){
      setActualTab(empty?'chart':'returns');
    }
  }
  if(kindEl)kindEl.textContent=empty?'A股大盘基准行情（当前未启用盯盘策略）':'真实持仓';
  if(titleEl)titleEl.textContent=empty?'上证大盘 (000001.SH) K 线走势':'当前持仓';
  if(chartTitleEl)chartTitleEl.textContent=empty?'上证指数日K与多周期走势':'总市值（K线图）';

  const picker=document.getElementById('actualRiskAsset');
  if(picker){
    const selected=picker.value;
    const optsHtml=manualPositions.map(p=>`<option value="${esc(p.symbol)}">${esc(p.name)}</option>`).join('');
    if(picker._lastOptsHtml!==optsHtml){
      picker._lastOptsHtml=optsHtml;
      picker.innerHTML=optsHtml;
    }
    if(manualPositions.some(p=>p.symbol===selected))picker.value=selected;
    picker.onchange=()=>{
      const assetSelect=document.getElementById('assetSelect');
      if(assetSelect&&typeof selectAsset==='function'){
        assetSelect.value=picker.value;
        void selectAsset(picker.value);
      }
    };
  }
  const summaryEl=document.getElementById('actualRiskSummary');
  if(summaryEl){
    const nextRiskHtml=riskTable(manualPositions);
    if(summaryEl._lastHtml!==nextRiskHtml){summaryEl._lastHtml=nextRiskHtml;summaryEl.innerHTML=nextRiskHtml;}
  }

  if(empty){
    const assetSelect=document.getElementById('assetSelect');
    if(assetSelect&&Array.from(assetSelect.options||[]).some(o=>o.value==='000001.SH')){
      if(!assetSelect.value)assetSelect.value='000001.SH';
    }
  }
}

function bindActualPortfolioTabs(){
  const actual=document.getElementById('overviewActualPortfolio');
  if(!actual||actual.dataset.tabsBound==='true')return;
  actual.dataset.tabsBound='true';
  actual.querySelectorAll('button[data-actual-tab]').forEach(button=>{
    button.onclick=()=>setActualTab(button.dataset.actualTab);
  });
  const nav=actual.querySelector('[role="tablist"]');
  if(nav){
    nav.addEventListener('keydown',event=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
      const buttons=[...nav.querySelectorAll('[role="tab"]')];
      const index=buttons.indexOf(document.activeElement);
      if(index<0)return;
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
      buttons[next].focus();
      buttons[next].click();
    });
  }
}

// Re-render strategy fund charts cleanly on container/window resize or color convention change
window.addEventListener('resize',()=>{
  watchState.accounts.forEach(acc=>{
    if((watchState.tab[acc.id]||'chart')==='chart'){
      void mountStrategyFundChart(acc);
    }
  });
});

window.loadOverviewStrategies=loadOverviewStrategies;
window.OverviewStrategies={
  refresh:loadOverviewStrategies,
  updatePortfolio,
  setActualTab,
  getWatchedHoldingsSnapshot,
  getAccounts:()=>watchState.accounts.slice(),
  archiveStrategy,
  redrawCharts:()=>watchState.accounts.forEach(acc=>{if((watchState.tab[acc.id]||'chart')==='chart')void mountStrategyFundChart(acc);}),
};
function initOverviewStrategies(){
  bindActualPortfolioTabs();
  const s=appState();
  if(s?.dashboard?.portfolio)updatePortfolio(s.dashboard.portfolio);
  void loadOverviewStrategies();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initOverviewStrategies);else initOverviewStrategies();
})();
