/* Saved templates and forward accounts share the configurable backtest form. */
(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let selected=null,timer=null,root=null,creating=null,signature='',refreshing=false;
  async function api(path,body){
    const response=await fetch('/api/backtest-workflow'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
    const value=await response.json();if(!response.ok)throw new Error(value.error||'读取失败');return value;
  }
  function notice(text){const el=root?.querySelector('[data-library-status]');if(el)el.textContent=text;}
  async function list(){
    const data=await api('/templates'),select=root.querySelector('[data-template-select]');
    select.innerHTML='<option value="">选择已保存的策略版本</option>'+data.templates.flatMap(t=>t.versions.map(v=>`<option value="${esc(t.id)}:${v}" ${selected?.id===t.id&&selected?.revision===v?'selected':''}>${esc(t.name)} · v${v}${t.archived?' · 已归档':''}</option>`)).join('');
  }
  async function accounts(){
    if(!root?.isConnected)return;
    const data=await api('/paper'),box=root.querySelector('[data-paper-list]');
    const encoded=JSON.stringify(data);if(signature===encoded&&box.children.length)return;
    signature=encoded;const expanded=new Set([...box.querySelectorAll('[data-paper-id][open]')].map(e=>e.dataset.paperId));
    box.innerHTML=data.accounts.map(a=>{
      const m=a.result.metrics||{},money=v=>typeof v==='number'?v.toLocaleString('zh-CN',{maximumFractionDigits:2}):'—';
      return `<details data-paper-id="${esc(a.id)}" ${expanded.has(a.id)?'open':''}><summary>${esc(a.name)} v${a.template_revision} · ${a.status==='ACTIVE'?'持续跟踪':'暂停'} · ${esc(a.through_date?'记账至 '+a.through_date:'等待 '+a.start_date+' 起的新数据')}</summary>
      <p>${a.error?esc(a.error):'本地数据每60秒检查一次。'} · 初始本金 ${money(a.config.initial_cash)} 元 · 权益 ${money(m.final_equity??a.config.initial_cash)} 元 · 回撤 ${money(m.max_drawdown_pct??0)}%</p>
      <button type="button" class="secondary-button" data-paper-action="${a.status==='ACTIVE'?'pause':'resume'}">${a.status==='ACTIVE'?'暂停推进':'继续推进'}</button>
      <label><input type="checkbox" data-paper-mail ${a.notify?'checked':''}>该策略邮件提醒（入场候选与专属风控）</label>
      <div class="wf-columns"><section><h4>模拟权益（元）</h4><div data-paper-equity></div><p data-paper-equity-label></p></section><section><h4>回撤（%）</h4><div data-paper-dd></div><p data-paper-dd-label></p></section></div>
      <p>当前模拟持仓：${esc(Object.entries(a.result.held_at_end||{}).map(([s,p])=>s+' '+p.entry_quantity+'份，成本'+money(p.entry_price)).join('；')||'空仓')}</p>
      <details><summary>成交 / 未成交与原因</summary><div class="table-wrap"><table><thead><tr><th>时间</th><th>标的</th><th>方向</th><th>数量</th><th>价格 / 原因</th></tr></thead><tbody>
      ${(a.result.trades||[]).map(t=>`<tr><td>${esc(t.time)}</td><td>${esc(t.symbol)}</td><td>${t.side==='BUY'?'买入':'卖出'}</td><td>${money(t.quantity)}</td><td>${money(t.price)}</td></tr>`).join('')}
      ${(a.result.orders||[]).filter(o=>o.status==='BLOCKED').map(o=>`<tr><td>${esc(o.time||'—')}</td><td>${esc(o.symbol)}</td><td>${esc(o.side)}</td><td>${money(o.quantity)}</td><td>${esc(o.reason)}</td></tr>`).join('')}</tbody></table></div></details></details>`;
    }).join('')+(data.accounts.length?'':'<p>尚无持续模拟账户。先保存策略，再点击“以此版本创建模拟盘”。</p>');
    box.querySelectorAll('[data-paper-id]').forEach(el=>{
      const a=data.accounts.find(x=>x.id===el.dataset.paperId);
      el.ontoggle=()=>{if(!el.open||el.dataset.drawn)return;el.dataset.drawn='1';for(const [key,selector] of [['equity_curve','equity'],['drawdown_curve','dd']])window.WorkflowCurve.mount(el.querySelector('[data-paper-'+selector+']'),a.result[key]||[],el.querySelector('[data-paper-'+selector+'-label]'),selector==='dd'?'%':' 元');};
      if(el.open)el.ontoggle();
      el.querySelector('[data-paper-action]').onclick=async e=>{try{await api('/paper/control',{id:a.id,action:e.target.dataset.paperAction});await accounts();}catch(x){notice(x.message);}};
      el.querySelector('[data-paper-mail]').onchange=async e=>{try{await api('/paper/control',{id:a.id,action:'notifications',enabled:e.target.checked});notice('已保存该策略的提醒开关。');}catch(x){e.target.checked=!e.target.checked;notice(x.message);}};
    });
  }
  async function mount(host){
    clearTimeout(timer);signature='';root=host.querySelector('[data-strategy-library]');if(!root)return;
    root.innerHTML=`<details class="strategy-library" open><summary>我的策略库与持续模拟盘</summary><p>保存时包含标的、因子、费用和专属风控。新版本不改动已有回测或模拟盘。</p>
      <div class="wf-library-actions"><select data-template-select aria-label="已保存策略版本"></select><button type="button" class="secondary-button" data-template-load>载入编辑</button><button type="button" class="secondary-button" data-template-save>保存当前配置为新版本</button><button type="button" class="secondary-button" data-template-copy>另存为新策略</button><button type="button" class="secondary-button" data-template-archive>归档 / 恢复</button></div>
      <p data-library-status role="status">${selected?'正在编辑 '+esc(selected.name)+' v'+selected.revision:'当前为未保存草稿'}</p>
      <button type="button" class="secondary-button" data-paper-create>以选定版本创建模拟盘</button><button type="button" class="secondary-button" data-paper-refresh>读取模拟盘 / 检查新数据</button>
      <p>模拟盘从创建后的新交易日开始，历史收益不带入。邮件默认关闭；账户展开后可单独开启。需要先在设置中打开总邮件开关。</p><div data-paper-list></div></details>`;
    async function selectedVersion(){const v=root.querySelector('[data-template-select]').value.split(':');if(v.length!==2)throw new Error('请先选择已保存的策略版本');return api('/templates?id='+encodeURIComponent(v[0])+'&revision='+v[1]);}
    root.querySelector('[data-template-load]').onclick=async()=>{try{selected=await selectedVersion();window.BacktestWorkflow.loadConfig(selected.config);}catch(e){notice(e.message);}};
    for(const [selector,copy] of [['save',false],['copy',true]])root.querySelector('[data-template-'+selector+']').onclick=async e=>{
      e.target.disabled=true;try{selected=await api('/templates/save',{config:window.BacktestWorkflow.collect(),...(!copy&&selected?{id:selected.id,revision:selected.revision}:{})});await list();notice('已保存 '+selected.name+' v'+selected.revision+'，包含本次风控。');}catch(x){notice(x.message);}finally{e.target.disabled=false;}
    };
    root.querySelector('[data-template-archive]').onclick=async()=>{try{const v=await selectedVersion();await api('/templates/archive',{id:v.id,archived:!v.archived});await list();notice(v.archived?'策略已恢复。':'策略已归档；既有模拟账户保持原状态。');}catch(e){notice(e.message);}};
    root.querySelector('[data-paper-create]').onclick=async e=>{e.target.disabled=true;try{const v=await selectedVersion();if(!creating||creating.ref!==v.id+':'+v.revision)creating={ref:v.id+':'+v.revision,key:crypto.randomUUID().replaceAll('-','')};const a=await api('/paper/create',{template_id:v.id,revision:v.revision,request_key:creating.key,notify:false});creating=null;await accounts();notice('模拟盘已创建，起始日 '+a.start_date+'；当前为空仓。');}catch(x){notice(x.message);}finally{e.target.disabled=false;}};
    root.querySelector('[data-paper-refresh]').onclick=async()=>{try{await api('/paper/control',{action:'step'});await accounts();notice('已请求后台检查本地新数据；没有启动下载。');}catch(e){notice(e.message);}};
    try{await Promise.all([list(),accounts()]);}catch(e){notice(e.message);}
  }
  window.StrategyLibrary={mount};
  setInterval(async()=>{if(refreshing||!root?.isConnected||document.hidden||!root.getClientRects().length)return;refreshing=true;try{await accounts();}catch(e){notice(e.message);}finally{refreshing=false;}},15000);
  const host=document.getElementById('backtestWorkflow');if(host?.querySelector('[data-strategy-library]'))mount(host);
})();
