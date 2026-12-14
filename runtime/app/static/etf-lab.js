/* Local-only research UI. Historical evaluation and forward paper accounts are separate. */
(() => {
  let payload=null, paper=null, busy=false, polling=null, loading=false, selectedExperiment=null, curveObservers=[];
  const validNumber=n=>n!==null&&n!==undefined&&n!==''&&Number.isFinite(Number(n));
  const number=(n,d=2)=>validNumber(n)?Number(n).toFixed(d):'—';
  const percent=n=>validNumber(n)?`${number(n)}%`:'—';
  const statusText={QUEUED:'排队中',RUNNING:'正在计算',COMPLETE:'已完成',ARCHIVED_RESEARCH:'研究归档（未激活）',FAILED:'失败',INTERRUPTED:'进程已结束'};
  const isArchive=()=>payload?.latest?.status==='ARCHIVED_RESEARCH';
  function notice(text){const el=document.getElementById('etfJobStatus');if(el)el.textContent=text;}
  function historicalCurve(run){
    // A display-only opening balance, not a new stored trading session. Never
    // infer it from another run, the page's current capital input, or paper data.
    const points=Array.isArray(run?.curve)?run.curve:[];
    const unchanged=note=>({points,baseline:null,note});
    if(!points.length)return unchanged('');
    const realDate=value=>typeof value==='string'&&/^(?!0000)\d{4}-\d{2}-\d{2}$/.test(value)&&
      Number.isFinite(Date.parse(value+'T00:00:00Z'))&&new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
    const date=run?.metrics?.baseline_date,cash=run?.metrics?.initial_cash;
    if(!realDate(date)||typeof cash!=='number'||!Number.isFinite(cash)||cash<=0||
       points.some((p,i)=>!realDate(p?.date)||(i>0&&p.date<=points[i-1].date))){
      return unchanged('期初基准或曲线日期信息无效，未补基准点；仅显示已保存曲线。');
    }
    if(date>=points[0].date)return unchanged(date===points[0].date?
      '曲线已包含期初日期，未重复添加基准点。':'期初日期不早于曲线首日，未补基准点。');
    const baseline={date,equity:cash,value:cash,cash,exposure:0,drawdown:0,positions:{}};
    return {points:[baseline,...points],baseline,note:''};
  }
  function baselineLegend(run){
    const chart=historicalCurve(run);
    return chart.baseline?`<p class="etf-notice">○ 初始现金基准点：${safe(chart.baseline.date)} · ¥${number(chart.baseline.equity)}（期初资金，仅图示；缩放后可能在视野外）。</p>`:
      chart.note?`<p class="etf-notice">${safe(chart.note)}</p>`:'';
  }
  function reentryPolicyText(parameters,protocol){
    const policy=parameters?.reentry_policy,flag=protocol?.defensive_reentry_rearm;
    if(policy!==undefined){
      if(policy!=='STOP_EXIT_ELIGIBILITY_RESET_V1')return '未识别的冻结规则，待核验';
      if(flag!==undefined&&flag!==true)return '参数与研究协议不一致，待核验';
      return '启用';
    }
    if(flag===true)return '协议声明启用，但执行参数缺失，待核验';
    if(flag!==undefined&&flag!==false)return '研究协议字段无效，待核验';
    return '关闭（沿用原入场规则）';
  }
  function tradeTable(trades){return `<div class="table-wrap"><table><thead><tr><th>信号日 → 成交日</th><th>标的</th><th>方向 / 份额</th><th>成交价</th><th>佣金</th><th>成交后现金</th><th>原因</th></tr></thead><tbody>${trades.map(t=>`<tr><td>${safe(t.signal_date)} → ${safe(t.trade_date)}</td><td>${safe(t.symbol)}</td><td>${t.side==='BUY'?'买入':'卖出'} ${safe(t.quantity)}</td><td>${number(t.fill_price,4)}</td><td>${number(t.commission)}</td><td>${number(t.cash_after)}</td><td>${safe(t.reason)}</td></tr>`).join('')||'<tr><td colspan="7">暂无成交</td></tr>'}</tbody></table></div>`;}
  function paperCard(account,styles){
    return `<article><h3>${safe(styles.find(s=>s.key===account.model_key)?.name||account.model_key)}</h3><p>截至 ${safe(account.as_of)} · 现金 ¥${number(account.state.cash)}</p><p class="etf-notice">账户来源：组合研究 ${account.source_experiment_id==null?'未记录':'#'+safe(account.source_experiment_id)} · 运行 ${account.source_run_id==null?'未记录':'#'+safe(account.source_run_id)} · 原引擎 ${safe(account.source_engine||'未记录')}。不随当前查看的研究批次切换。</p>${account.model_key==='defensive'?`<p class="etf-notice">账户冻结规则 · 止损后重新确认入场：${safe(reentryPolicyText(account.parameters))}。</p>`:''}<div class="etf-curve" id="paperCurve-${safe(account.id)}"></div><output class="etf-curve-output" id="paperHover-${safe(account.id)}"></output><details class="etf-detail"><summary>模拟成交 · ${account.trades.length} 笔</summary>${tradeTable(account.trades)}</details></article>`;
  }
  function card(style, result){
    const m=result?.metrics||{}, weights=result?.parameters?.factor_weights||style.factor_weights;
    const definition=result||style;
    const control=payload.latest?.protocol?.control_summary?.metrics;
    const executionMode=payload.latest?.dataset?.execution_adjust_mode??payload.data?.execution_adjust_mode;
    return `<article class="panel etf-model"><span class="badge">研究目标 &gt; ${number(definition.target_annual_return*100,0)}% / 年</span><h3>${safe(definition.name)}</h3><p>${safe(definition.description)}</p>
      <div class="etf-metrics"><div><span>一年区间年化</span><strong style="color:${chartTrendColor(m.annualized_return_pct||0)}">${percent(m.annualized_return_pct)}</strong></div><div><span>最大回撤</span><strong>${percent(m.max_drawdown_pct)}</strong></div><div><span>成交笔数</span><strong>${m.trade_count??'—'}</strong></div></div>
      <div class="etf-curve" id="etfCurve-${safe(style.key)}"></div><output class="etf-curve-output" id="etfHover-${safe(style.key)}">滚轮缩放 · 左键拖动 · 悬停读数</output>
      ${baselineLegend(result)}
      <p class="etf-notice">${!result?'尚未运行':`${m.target_pass?'收益数字超过目标':'收益尚未达到目标'}；${m.risk_pass?'回撤检验通过':'回撤未通过'}。${executionMode==='qfq'?'前复权价格回测。':'收益口径仍需核对公司行动。'}`}</p>
      ${style.key==='defensive'?`<p class="etf-notice">本次研究冻结规则 · 止损后重新确认入场：${result?safe(reentryPolicyText(result.parameters,payload.latest?.protocol)):'尚未运行'}。</p>`:''}
      ${result?`<p class="etf-notice">佣金 ¥${number(m.commission_total)} · 滑点 ¥${number(m.slippage_total)} · 平均仓位 ${percent(m.average_exposure*100)} · 空仓 ${m.cash_days??'未记录'} 天</p>`:''}
      ${isArchive()&&control?`<p class="etf-notice">同窗原模型对照（运行 #${safe(payload.latest.protocol.control_run_id)}）：年化 ${percent(control.annualized_return_pct)} · 最大回撤 ${percent(control.max_drawdown_pct)} · 成交 ${safe(control.trade_count??'未记录')} 笔。</p>`:''}
      <details class="etf-detail"><summary>因子、风控与优缺点</summary><dl><dt>主观因子权重</dt><dd>${Object.entries(weights||{}).map(([k,v])=>`${safe(k)} ${number(v*100,0)}%`).join(' · ')}</dd><dt>独立风控</dt><dd>${Object.entries(result?.risk||definition.risk||{}).map(([k,v])=>`${safe(k)}: ${safe(v)}`).join(' · ')}</dd><dt>费用与交易</dt><dd>下一交易日开盘、T+1、100份整手；佣金万三、最低5元，单边滑点5bp。</dd>${result?.parameters?.rebalance_band?`<dt>费用过滤</dt><dd>仅普通部分调仓：金额不足净值 ${number(result.parameters.rebalance_band*100,0)}% 或佣金超过成交额 ${number(result.parameters.max_rebalance_fee_fraction*100,1)}% 时跳过；止损、清仓和超限减仓不受此过滤。</dd>`:''}</dl><strong>优点</strong><ul>${(definition.advantages||[]).map(t=>`<li>${safe(t)}</li>`).join('')}</ul><strong>局限</strong><ul>${(definition.limitations||[]).map(t=>`<li>${safe(t)}</li>`).join('')}</ul></details>
      ${result?`<details class="etf-detail"><summary>成交明细 · ${result.trades.length} 笔</summary>${tradeTable(result.trades)}</details>`:''}</article>`;
  }
  function render(){
    curveObservers.forEach(o=>o.disconnect());curveObservers=[];
    const root=document.getElementById('etflabView'),latest=payload.latest,models=latest?.models||[];
    const allStyles=payload.styles||[], archived=isArchive(), frozenStyles=latest?.protocol?.styles||{};
    const styles=archived?allStyles.filter(s=>Object.hasOwn(frozenStyles,s.key)&&models.some(m=>m.model_key===s.key)):allStyles;
    const meta=latest?.dataset||payload.data||{},controlsDisabled=busy||archived;
    const retained=root.querySelector('#etfSearchArea');
    root.innerHTML=`<div id="etfSearchArea"></div><section class="panel etf-panel etf-intro"><div><h2>${archived?'独立机制研究归档':'十只 ETF，三种投资风格'}</h2><p>${archived?'已归档组合研究结果，未启动模拟盘。':'训练选参 → 固定一年历史评价 → 独立前向模拟盘。'}</p><p>${safe(meta.holdout_baseline||'待准备')} → ${safe(meta.holdout_end||'待准备')} · ${meta.holdout_days||0} 个交易日 · ${safe(payload.data_status)}</p>${archived?'':`<label><input id="etfDefensiveReentry" type="checkbox" aria-describedby="etfDefensiveReentryHelp" ${busy?'disabled':''}> 稳健型：止损后重新确认入场</label><p id="etfDefensiveReentryHelp" class="etf-notice">止损清仓后，原趋势 / 60日动量入场条件须先失效再恢复；保留10日冷静期，可能错失反弹。仅用于新研究，不修改已有模拟盘。</p>`}</div><div class="etf-actions">${archived?'<button id="etfDefaultExperiment" class="secondary-button">返回常规组合研究</button>':`<label>初始资金（元）<input id="etfInitialCash" type="number" min="1000" max="100000000" step="100" value="9000" ${busy?'disabled':''}></label><button id="etfRunButton" class="primary-button" ${busy?'disabled':''}>运行一年研究</button>`}</div></section>
      <div id="etfJobStatus" class="etf-job-status" role="status">${payload.data_error?safe(payload.data_error):'使用本地行情计算。'}</div>
      ${!archived&&latest?.protocol?.audit_note?`<p class="etf-notice">（复核说明）${safe(latest.protocol.audit_note)}</p>`:''}
      ${archived?`<details class="panel etf-panel etf-detail"><summary>归档来源与复核范围</summary><p>${safe(latest.protocol.audit_note||'')}</p><p>原年度计算：${safe(latest.protocol.source_engine||'未记录')} + 冻结研究包装器；1.7移植仅复核训练期一致性，未重算年度。对照为研究批次 #${safe(latest.protocol.source_experiment_id)} / 运行 #${safe(latest.protocol.control_run_id)}。${latest.input_reference_verified===true?`已核对源研究批次的 ${safe(latest.input_reference_rows)} 条冻结输入引用`:'冻结输入引用尚未通过核验'}；本归档不复制行情，不作为模拟盘来源。</p></details>`:''}
      <section class="etf-model-grid${archived?' etf-archive-grid':''}">${styles.map(s=>card(s,models.find(m=>m.model_key===s.key))).join('')}</section>
      <section class="panel etf-panel"><div class="panel-head"><div><h2>前向模拟盘</h2><p>从创建时最新收盘开始。没有新交易日时不生成收益或成交；已有账户继续使用各自冻结参数，不跟随新研究开关。${archived?'当前显示的是既有账户，归档未替换其模型。':''}</p></div><button id="etfPaperButton" class="secondary-button" ${controlsDisabled||!models.length?'disabled':''}>创建 / 推进模拟盘</button></div><div class="etf-paper-grid">${(paper.accounts||[]).map(a=>paperCard(a,allStyles)).join('')||'<p>尚未创建模拟盘。</p>'}</div></section>
      <details class="panel etf-panel etf-detail"><summary>固定标的池与数据口径</summary><div class="etf-universe">${payload.universe.map(u=>`<span>${safe(u.symbol)} ${safe(u.name)}</span>`).join('')}</div><ul>${(meta.warnings||[]).map(w=>`<li>${safe(w)}</li>`).join('')}</ul><p>训练：${safe(meta.training_start)} → ${safe(meta.training_end)}；来源：${safe((meta.sources||[]).map(s=>s.source).filter((s,i,a)=>a.indexOf(s)===i).join(' / '))}；执行价格口径 ${safe(meta.execution_adjust_mode)}。</p></details>
      <details class="panel etf-panel etf-detail"><summary>历史组合研究记录 · ${payload.experiments.length} 条记录</summary><p>常规组合研究保存完整候选；独立研究归档保留自己的固定比较范围。</p><div class="table-wrap"><table><thead><tr><th>研究批次</th><th>时间</th><th>状态</th><th>错误</th></tr></thead><tbody>${payload.experiments.map(e=>`<tr><td><button class="secondary-button etf-inspect-experiment" data-id="${safe(e.id)}">查看 #${safe(e.id)}</button></td><td>${safe(e.created_at)}</td><td>${safe(statusText[e.status]||e.status)}</td><td>${safe(e.error||'—')}</td></tr>`).join('')}</tbody></table></div></details>`;
    const search=root.querySelector('#etfSearchArea');
    if(retained)search.replaceWith(retained);else{search.innerHTML=searchBar('etflab')+'<div id="etflabSearchResults"></div>';bindSearch('etflab');}
    styles.forEach(s=>{const chart=historicalCurve(models.find(m=>m.model_key===s.key));drawCurve(`etfCurve-${s.key}`,`etfHover-${s.key}`,chart.points,chart.baseline);});
    (paper.accounts||[]).forEach(a=>drawCurve(`paperCurve-${a.id}`,`paperHover-${a.id}`,a.curve));
    if(!archived)document.getElementById('etfRunButton').onclick=()=>submit('run');
    document.getElementById('etfPaperButton').onclick=()=>submit('paper/step');
    if(archived)document.getElementById('etfDefaultExperiment').onclick=()=>inspectExperiment(null);
    root.querySelectorAll('.etf-inspect-experiment').forEach(button=>button.onclick=()=>inspectExperiment(Number(button.dataset.id)));
    notice(archived?`正在展示研究归档 #${latest.id}（未激活）。不会替换常规组合研究或已有模拟盘。`:`正在展示组合研究 #${latest?.id??'—'}。仅使用本地数据；候选、失败、成本与成交记录留存。`);
  }
  async function inspectExperiment(id){
    if(loading)return;
    selectedExperiment=id;
    await window.loadEtfLab();
    document.getElementById('etfJobStatus')?.scrollIntoView({block:'start'});
  }
  async function poll(id){
    clearTimeout(polling);
    try{
      const job=await request('/api/etf-portfolio-research/jobs?id='+encodeURIComponent(id));
      notice(`任务 ${id.slice(0,8)} · ${statusText[job.status]||job.status}${job.error?'：'+job.error:''}`);
      if(['QUEUED','RUNNING'].includes(job.status)){polling=setTimeout(()=>poll(id),2000);return;}
      if(job.experiment_id)selectedExperiment=job.experiment_id;
      busy=false;await window.loadEtfLab();
      notice(`任务 ${statusText[job.status]||job.status}${job.error?'：'+job.error:''}`);
    }catch(error){notice(`状态暂不可读：${error.message}。不会重复启动任务。`);polling=setTimeout(()=>poll(id),5000);}
  }
  async function submit(action){
    if(busy)return;
    if(isArchive()){notice('研究归档仅供查看，不能启动研究或推进模拟盘；请先返回常规组合研究。');return;}
    const initial_cash=Number(document.getElementById('etfInitialCash').value);
    if(!Number.isFinite(initial_cash)||initial_cash<1000){notice('请输入不少于1000元的有限初始资金。');return;}
    const body={initial_cash,max_candidates:24};
    if(action==='run')body.defensive_reentry_rearm=document.getElementById('etfDefensiveReentry').checked===true;
    busy=true;document.querySelectorAll('#etfRunButton,#etfPaperButton,#etfInitialCash,#etfDefensiveReentry').forEach(b=>b.disabled=true);
    notice('正在创建本地任务…');
    try{const job=await request('/api/etf-portfolio-research/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});await poll(job.id);}
    catch(error){busy=false;await window.loadEtfLab();notice('无法启动：'+error.message);}
  }
  window.loadEtfLab=async()=>{
    if(loading)return;loading=true;
    try{
      const results=await Promise.all([request('/api/etf-portfolio-research'+(selectedExperiment?'?experiment='+selectedExperiment:'')),request('/api/etf-portfolio-research/paper'),request('/api/etf-portfolio-research/jobs')]);
      [payload,paper]=results;const active=results[2].jobs.find(j=>['RESEARCH','PAPER'].includes(j.kind)&&['QUEUED','RUNNING'].includes(j.status));
      busy=!!active;render();if(active)poll(active.id);
    }catch(error){const root=document.getElementById('etflabView');if(!payload){root.innerHTML='<section class="panel etf-panel"><h2>ETF 研究模块暂不可用</h2><p id="etfLoadError"></p><button id="etfRetry" class="secondary-button">重试</button></section>';document.getElementById('etfLoadError').textContent=error.message;document.getElementById('etfRetry').onclick=window.loadEtfLab;}else notice(error.message);}
    finally{loading=false;}
  };
  function drawCurve(id,outputId,points,baseline=null){
    const host=document.getElementById(id),output=document.getElementById(outputId);
    if(!points.length){host.innerHTML='<p class="empty-state">完成回测后显示净值曲线</p>';return;}
    let first=0,last=points.length,drag=null;
    const describe=p=>p===baseline?
      `${p.date} · 初始现金基准点 ¥${number(p.equity)} · 期初空仓，回撤 0.00%（仅图示，非新增成交记录）`:
      `${p.date} · 净值 ¥${number(p.equity??p.value)} · 回撤 ${percent(Number(p.drawdown||0)*100)}`;
    function paint(){
      const width=Math.max(host.clientWidth,240),height=host.clientHeight||180,left=55,right=12,top=12,bottom=27;
      const rows=points.slice(first,last),values=rows.map(r=>Number(r.equity??r.value));let lo=Math.min(...values),hi=Math.max(...values);const pad=(hi-lo||Math.max(hi*.02,1))*.12;lo-=pad;hi+=pad;
      const x=i=>left+i*(width-left-right)/Math.max(1,rows.length-1),y=v=>top+(hi-v)*(height-top-bottom)/(hi-lo);
      const path=rows.map((p,i)=>`${x(i)},${y(values[i])}`).join(' ');
      const baselineIndex=baseline?rows.indexOf(baseline):-1;
      const marker=baselineIndex<0?'':`<circle class="etf-cash-baseline" cx="${x(baselineIndex)}" cy="${y(baseline.equity)}" r="4" fill="var(--panel)" stroke="var(--accent)" stroke-width="2"><title>初始现金基准点（仅图示）</title></circle>`;
      host.innerHTML=`<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="净值曲线"><title>净值曲线，滚轮缩放、左键拖动、悬停读数</title>${Array.from({length:4},(_,i)=>{const v=lo+(hi-lo)*i/3;return `<line class="curve-grid" x1="${left}" x2="${width-right}" y1="${y(v)}" y2="${y(v)}"/><text x="2" y="${y(v)+4}">${number(v,0)}</text>`;}).join('')}<polygon class="curve-fill" points="${left},${height-bottom} ${path} ${x(rows.length-1)},${height-bottom}"/><polyline class="curve-line" points="${path}"/>${rows.length===1?`<circle cx="${x(0)}" cy="${y(values[0])}" r="3" fill="var(--accent)"/>`:''}${marker}<text x="${left}" y="${height-5}">${safe(rows[0].date)}</text><text text-anchor="end" x="${width-right}" y="${height-5}">${safe(rows[rows.length-1].date)}</text><line class="etf-cross" stroke="var(--text)" stroke-opacity=".35" stroke-dasharray="3 3" y1="${top}" y2="${height-bottom}" visibility="hidden"/></svg>`;
      const svg=host.querySelector('svg');
      host.onpointerdown=e=>{if(e.button===0){drag={x:e.clientX,first,last};host.setPointerCapture(e.pointerId);e.preventDefault();}};
      host.onpointerup=()=>drag=null;host.onpointercancel=()=>drag=null;
      host.onpointermove=e=>{
        if(drag){const delta=Math.round((drag.x-e.clientX)/(width-left-right)*(drag.last-drag.first)),span=drag.last-drag.first;first=Math.max(0,Math.min(points.length-span,drag.first+delta));last=first+span;paint();return;}
        const box=svg.getBoundingClientRect(),relative=(e.clientX-box.left)/box.width*width;
        const i=Math.max(0,Math.min(rows.length-1,Math.round((relative-left)/(width-left-right)*(rows.length-1)))),p=rows[i];
        output.textContent=describe(p);
        const cross=svg.querySelector('.etf-cross');cross.setAttribute('x1',x(i));cross.setAttribute('x2',x(i));cross.setAttribute('visibility','visible');
      };
      host.onwheel=e=>{e.preventDefault();const span=last-first,next=Math.max(Math.min(12,points.length),Math.min(points.length,Math.round(span*(e.deltaY>0?1.2:.8))));first=Math.max(0,last-next);last=Math.min(points.length,first+next);paint();};
      output.textContent=describe(rows[rows.length-1]);
    }
    // Stable wrapper receives pointer events even when the SVG is redrawn while dragging.
    host.onpointerup=()=>drag=null;
    paint();
    let previousWidth=host.clientWidth;
    const observer=new ResizeObserver(()=>{if(host.clientWidth!==previousWidth&&host.clientWidth>0){previousWidth=host.clientWidth;paint();}});
    observer.observe(host);curveObservers.push(observer);
  }
  if(state.currentView==='etflab')window.loadEtfLab();
})();
