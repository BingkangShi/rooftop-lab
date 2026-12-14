/* One advanced factor view. Reads the existing workbench only, never refreshes sources. */
(() => {
  const endpoint='/workbench/api/composite-factors';
  const profiles={aggressive:'激进',balanced:'均衡',conservative:'保守'};
  const groups={technical:'技术',fundamental:'基本面',alternative:'情绪',risk:'风险'};
  const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const numeric=value=>value!==null&&value!==undefined&&Number.isFinite(Number(value));
  const number=(value,digits=1)=>numeric(value)?Number(value).toFixed(digits):'—';
  const percent=value=>numeric(value)?`${(Number(value)*100).toFixed(0)}%`:'—';
  let cached=null,selected='balanced';

  function renderCompositeDiagnostics(payload,profile){
    const model=payload?.models?.[profile];
    if(!model)return '<p class="empty-state">本地尚无该档位的综合因子诊断。</p>';
    const regime=model.regime||payload.regime||{},cards=Array.isArray(model.scorecards)?model.scorecards:[];
    const weights=Object.entries(groups).map(([key,label])=>`<span>${label}<strong>${percent(model.weights?.[key])}</strong></span>`).join('');
    const stocks=cards.map(card=>{
      const entries=Array.isArray(card.groups)?card.groups:[],missing=entries.filter(group=>!group.available).map(group=>group.label||groups[group.key]||group.key);
      const details=entries.map(group=>`<section class="cf-group"><h4>${escape(group.label||groups[group.key]||group.key)} · ${percent(group.weight)}</h4><p>${group.available?`组分 ${number(group.score,3)} · 加权贡献 ${number(group.contribution,3)}`:'缺失 · 不计分'}</p>${(group.factors||[]).map(factor=>`<div class="cf-factor"><strong>${escape(factor.name)}</strong><span>${factor.available?escape(factor.value_label||number(factor.value)):'缺失 · 无可用数据'}</span><small>${escape(factor.as_of||'数据时点未知')}${factor.status_note?` · ${escape(factor.status_note)}`:''}</small></div>`).join('')}</section>`).join('');
      const gates=(card.risk_gates||[]).map(gate=>`<li><b>${({PASS:'通过',FAIL:'未通过',UNKNOWN:'待核验'})[gate.status]||'待核验'}</b> · ${escape(gate.label)}：${escape(gate.detail||'暂无核验详情')}</li>`).join('');
      return `<details class="cf-stock"><summary><span><strong>${escape(card.name||card.symbol)}</strong> <small>${escape(card.symbol)} · ${escape(card.data_asof||'数据时点未知')}</small></span><span>正式分 ${card.eligible?number(card.score):'—'} · 组覆盖 ${percent(card.coverage)}</span></summary><p class="cf-stock-status">${escape(card.status_label||'待核验')}${missing.length?` · 缺少：${escape(missing.join('、'))}`:''} · 最低组覆盖 ${percent(model.coverage_minimum)}${numeric(card.provisional_score)?` · 仅已覆盖部分参考分 ${number(card.provisional_score)}`:''}</p><div class="cf-groups">${details}</div><ul class="cf-gates">${gates}</ul></details>`;
    }).join('');
    const catalog=(payload.factor_catalog||[]).map(factor=>`<tr><td>${escape(factor.group_label)}</td><td>${escape(factor.name)}</td><td>${escape(factor.status_label)}</td><td>${escape(factor.formula)}</td><td>${escape(factor.data)}</td></tr>`).join('');
    return `<p class="cf-regime">（观点）规则判定：<strong>${escape(regime.label||'环境待判断')}</strong> · ${escape(regime.note||'尚无说明')}</p><div class="cf-weights">${weights}</div><p class="cf-note">${escape(model.note||'缺失数据不按 0 分处理。')} 组分范围为 −1 至 1，加权贡献 = 组分 × 权重。</p><p class="cf-note">组覆盖 = 可计算组的权重之和；子因子和流动性分别检查。</p><p class="cf-note">本次分析 ${cards.length} 只；展开标的查看数据日期、因子和风险门槛。</p>${stocks||'<p class="empty-state">没有足够的本地日线，未生成诊断。</p>'}<details class="cf-catalog"><summary>因子目录 · 可计算、条件计算与研究规划</summary><div class="table-wrap"><table><thead><tr><th>组别</th><th>因子</th><th>实现状态</th><th>公式</th><th>数据依据</th></tr></thead><tbody>${catalog||'<tr><td colspan="5">暂无目录</td></tr>'}</tbody></table></div></details>`;
  }

  async function load(panel){
    if(panel.dataset.loading==='1')return;
    panel.dataset.loading='1';
    const status=panel.querySelector('[data-cf-status]'),button=panel.querySelector('[data-cf-refresh]');
    button.disabled=true;status.textContent='正在读取本地综合因子…';
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
    try{
      const response=await fetch(endpoint,{signal:controller.signal,headers:{Accept:'application/json'}});
      if(!response.ok)throw new Error(response.status===404?'当前后台尚未载入综合因子接口，请重启项目服务。':'综合因子本地数据暂不可读，请稍后重试。');
      const payload=await response.json();
      if(!payload||!payload.models||!Array.isArray(payload.factor_catalog))throw new Error('综合因子接口返回结构不完整。');
      cached=payload;
      panel.querySelector('[data-cf-results]').innerHTML=renderCompositeDiagnostics(cached,selected);
      status.textContent='已读取本地快照；日期见各标的。';
    }catch(error){status.textContent=error.name==='AbortError'?'读取超时，请重试。':error.message;}
    finally{clearTimeout(timer);panel.dataset.loading='0';button.disabled=false;}
  }

  function mount(){
    const host=document.getElementById('strategyView'),anchor=host?.querySelector('.factor-lab');
    if(!host||!anchor||host.querySelector('#compositeFactorDiagnostics'))return;
    const panel=document.createElement('details');panel.id='compositeFactorDiagnostics';panel.className='panel cf-panel';
    panel.innerHTML=`<summary>高级 · 综合因子诊断</summary><div class="cf-toolbar"><label>研究档位 <select data-cf-profile aria-label="综合因子研究档位">${Object.entries(profiles).map(([key,label])=>`<option value="${key}" ${key===selected?'selected':''}>${label}</option>`).join('')}</select></label><button type="button" class="secondary-button" data-cf-refresh>读取本地快照</button></div><p class="cf-note" role="status" data-cf-status>展开后读取本地因子快照。</p><div data-cf-results></div>`;
    panel.querySelector('[data-cf-refresh]').onclick=()=>load(panel);
    panel.querySelector('[data-cf-profile]').onchange=event=>{selected=event.target.value;panel.querySelector('[data-cf-results]').innerHTML=renderCompositeDiagnostics(cached,selected);};
    panel.addEventListener('toggle',()=>{if(panel.open&&!cached)load(panel);});
    if(cached){
      panel.querySelector('[data-cf-results]').innerHTML=renderCompositeDiagnostics(cached,selected);
      panel.querySelector('[data-cf-status]').textContent='当前为本页缓存快照；点击“读取本地快照”重新读取。';
    }
    anchor.before(panel);
  }
  const host=null;
  if(host){new MutationObserver(mount).observe(host,{childList:true});mount();}
})();
