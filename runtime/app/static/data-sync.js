/* Research pool & polling interval settings (database sync belongs to the Data Backend). */
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const kinds={EQUITY:'股票',ETF:'ETF',FUND:'场外基金',BOND:'债券',INDEX:'指数',CRYPTO:'加密资产',YIELD:'国债收益率',SENTIMENT:'情绪指数'};
  const providers={emquant:'东财终端',fund_nav:'基金净值',csindex:'中证收盘值',em_index:'东财公开指数（日线）',em_global_index:'东财/新浪港股指数（日线）',ths_index:'同花顺指数（日线）',yahoo_chart:'Yahoo（日线/非正式接口）',cnn:'CNN（日频/非正式接口）',coinbase:'Coinbase（日线）',chinabond:'中债（日频收益率）',treasury:'美国财政部（日频收益率）'};
  let state=null,busy=false,reloadRequested=false,settingsReady=false;
  let poolType='ALL',poolPage=1;
  const poolPageSize=12;
  const poolTabs=[['ALL','全部'],['EQUITY','股票'],['ETF','ETF'],['FUND','场外基金'],['BOND','债券'],['INDEX','指数'],['OTHER','其他']];
  const poolGroup=r=>['EQUITY','ETF','FUND','BOND','INDEX'].includes(r.asset_type)?r.asset_type:'OTHER';
  const regions={domestic:'境内数据',overseas:'境外数据',all:'境内与境外数据'};
  async function api(path,body){
    const r=await fetch('/api/data-sync'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const v=await r.json();
    if(!r.ok)throw Error(v.error||'操作失败');
    return v;
  }
  function error(e){document.querySelectorAll('.sync-error').forEach(n=>n.textContent=e.message);}
  const settings=document.getElementById('syncsettingsView'),researchpool=document.getElementById('researchpoolView');
  if(researchpool){
    researchpool.innerHTML=`<section class="panel sync-panel pool-panel">
      <header class="pool-heading"><div><h2>研究池管理</h2><p id="syncPoolSummary">正在读取研究池…</p></div><button id="syncOpenAdd" type="button" class="primary-button">＋ 添加标的</button></header>
      <p class="sync-error" role="alert"></p>
      <output id="syncPoolStatus" class="pool-onboard-status" role="status" hidden></output>
      <nav id="syncPoolTabs" class="pool-type-tabs" role="tablist" aria-label="标的类型"></nav>
      <div class="pool-filters"><label class="pool-search-label">搜索当前分类<input id="syncSearch" type="search" placeholder="代码、名称或分组"></label><button id="syncSearchButton" type="button" class="secondary-button">搜索</button><label>显示范围<select id="syncPoolScope"><option value="all">全部研究池</option><option value="watchlist">仅自选</option></select></label></div>
      <details id="syncAddDetails" class="pool-add-details"><summary>添加标的</summary><div class="pool-add-fields"><label>证券代码<input id="syncSymbol" placeholder="588200 或完整终端代码"></label><label>名称<input id="syncName" placeholder="可选"></label><label>分组<input id="syncGroup" placeholder="自定义"></label><label>资产类型<select id="syncKind">${Object.entries(kinds).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label></div><p>股票、ETF和场外基金可填六位代码；指数与债券使用完整代码。</p><div class="pool-add-actions"><button id="syncPoolAdd" type="button" class="primary-button">加入研究池</button><button id="syncAdd" type="button" class="secondary-button">加入研究池并设为自选</button></div></details>
      <section id="syncPoolResults" role="tabpanel" tabindex="0" aria-label="研究池列表"><div class="pool-list-heading"><h3 id="syncCatalogueCount">研究池</h3><span id="syncWatchCount"></span></div><div id="syncCatalogue" class="table-wrap"></div><div class="pool-pagination"><span id="syncPoolPageInfo" role="status"></span><div><button id="syncPoolPrev" type="button" class="secondary-button">上一页</button><button id="syncPoolNext" type="button" class="secondary-button">下一页</button></div></div></section>
      </section>
      <section class="panel sync-panel source-catalog" style="margin-top:16px">
        <div class="panel-head"><h2>数据源连通性与延迟检测</h2></div>
      </section>`;
  }
  if(settings){
    settings.innerHTML=`<section class="panel sync-panel settings-content"><h2>数据更新与连接</h2><p class="sync-error" role="alert"></p>
      <div class="sync-setting" style="margin-bottom:16px;padding:14px 16px;border:1px solid var(--line);border-radius:10px;background:var(--panel-2);display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div>
          <strong style="display:block;font-size:14px">数据后端与运行连接状态</strong>
          <span id="backendConnectionState" style="font-size:13px;color:var(--muted)">正在检测数据后端连接…</span>
        </div>
        <button id="syncBackendCheckBtn" class="secondary-button" type="button">↻ 检测连接</button>
      </div>
      <form id="syncSettingsForm" class="poll-minimal-form">
        <div class="poll-minimal-card">
          <label class="poll-minimal-row">
            <span class="poll-minimal-label">实时行情轮询间隔</span>
            <span class="poll-minimal-control"><input id="syncSeconds" type="number" min="2" max="300" value="2" required><em>秒</em></span>
          </label>
          <label class="poll-minimal-row">
            <span class="poll-minimal-label">分钟 K 线轮询间隔</span>
            <span class="poll-minimal-control"><input id="syncMinuteSeconds" type="number" min="15" max="3600" value="30" required><em>秒</em></span>
          </label>
          <label class="poll-minimal-row">
            <span class="poll-minimal-label">日频与估值轮询间隔</span>
            <span class="poll-minimal-control"><input id="syncDailySeconds" type="number" min="60" max="86400" value="300" required><em>秒</em></span>
          </label>
          <label class="poll-minimal-row">
            <span class="poll-minimal-label">资讯与事件轮询间隔</span>
            <span class="poll-minimal-control"><input id="syncNewsSeconds" type="number" min="60" max="86400" value="300" required><em>秒</em></span>
          </label>
        </div>
        <div class="poll-minimal-actions">
          <button id="syncSettingsSave" class="primary-button" type="submit" disabled>保存设置</button>
          <span id="syncSaved" role="status">正在读取设置…</span>
          <button id="syncSettingsRetry" class="secondary-button" type="button" hidden>重新读取</button>
        </div>
      </form></section>`;
  }
  function settingsAvailability(ready,message='',retry=false){
    settingsReady=ready;
    for(const id of ['syncSettingsSave','syncSeconds','syncMinuteSeconds','syncDailySeconds','syncNewsSeconds']){const el=document.getElementById(id);if(el)el.disabled=!ready;}
    const saved=document.getElementById('syncSaved');if(saved)saved.textContent=message;
    const retryBtn=document.getElementById('syncSettingsRetry');if(retryBtn)retryBtn.hidden=!retry;
  }
  settingsAvailability(false,'正在读取设置…');
  function table(items){
    if(!items.length)return '<p class="empty-state">当前分类没有匹配标的。</p>';
    const watched=new Set((state?.watchlist||[]).map(r=>r.symbol));
    return `<table class="pool-table"><thead><tr><th>标的</th><th>类型 / 分组</th><th>来源</th><th>本地日频 / 截至</th><th>操作</th></tr></thead><tbody>${items.map(r=>{
      const watch=watched.has(r.symbol);
      return `<tr><td><strong>${esc(r.name)}</strong><small>${esc(r.symbol)}</small></td><td>${esc(kinds[r.asset_type]||r.asset_type)}<br><small>${esc(r.group||'')}</small></td><td>${esc(providers[r.provider]||r.provider||'数据后端')}<br><small>${esc(regions[r.access_region]||'')}</small></td><td>${r.coverage?.rows||0} 个日期<br><small>${esc(r.coverage?.last||'待更新')}</small></td><td><div class="pool-row-actions"><button type="button" class="secondary-button ${watch?'is-watched':''}" aria-pressed="${watch}" data-symbol="${esc(r.symbol)}" data-action="${watch?'remove':'add'}">${watch?'★ 已自选':'☆ 加自选'}</button><button type="button" class="secondary-button pool-remove" data-symbol="${esc(r.symbol)}" data-action="remove" data-pool="true">移出</button></div></td></tr>`;
    }).join('')}</tbody></table>`;
  }
  function renderPool(){
    if(!state||!researchpool)return;
    const all=state.pool||state.catalogue||[],watched=new Set((state.watchlist||[]).map(r=>r.symbol));
    const searchEl=document.getElementById('syncSearch'),scopeEl=document.getElementById('syncPoolScope');
    const query=(searchEl?.value||'').trim().toLowerCase(),onlyWatch=(scopeEl?.value||'all')==='watchlist';
    const rows=all.filter(r=>(poolType==='ALL'||poolGroup(r)===poolType)&&(!onlyWatch||watched.has(r.symbol))&&(!query||[r.symbol,r.name,r.group,kinds[r.asset_type]||r.asset_type].join(' ').toLowerCase().includes(query)));
    const pages=Math.max(1,Math.ceil(rows.length/poolPageSize));poolPage=Math.min(poolPage,pages);
    document.getElementById('syncPoolTabs').innerHTML=poolTabs.map(([key,label])=>`<button id="poolTab${key}" class="pool-type-tab" type="button" role="tab" aria-selected="${poolType===key}" tabindex="${poolType===key?0:-1}" aria-controls="syncPoolResults" data-pool-type="${key}">${label}<span>${key==='ALL'?all.length:all.filter(r=>poolGroup(r)===key).length}</span></button>`).join('');
    document.getElementById('syncPoolResults').setAttribute('aria-labelledby','poolTab'+poolType);
    document.getElementById('syncPoolSummary').textContent=`共 ${state.catalogue_count??all.length} 个标的 · ${watched.size} 个自选`;
    document.getElementById('syncCatalogue').innerHTML=table(rows.slice((poolPage-1)*poolPageSize,poolPage*poolPageSize));
    document.getElementById('syncCatalogueCount').textContent=`${poolTabs.find(([key])=>key===poolType)[1]} · ${rows.length} 项`;
    document.getElementById('syncWatchCount').textContent=onlyWatch?'仅显示已自选标的':'点击星标加入或移出自选';
    document.getElementById('syncPoolPageInfo').textContent=rows.length?`第 ${(poolPage-1)*poolPageSize+1}–${Math.min(poolPage*poolPageSize,rows.length)} 项，共 ${rows.length} 项 · ${poolPage} / ${pages} 页`:'共 0 项';
    document.getElementById('syncPoolPrev').disabled=poolPage<=1;
    document.getElementById('syncPoolNext').disabled=poolPage>=pages;
  }
  function selectPoolType(type){
    if(!poolTabs.some(([key])=>key===type))return;
    poolType=type;poolPage=1;
    const kindSel=document.getElementById('syncKind');
    if(kinds[type]&&kindSel)kindSel.value=type;
    renderPool();
  }
  function applyLoadedState(){
    document.querySelectorAll('.sync-error').forEach(n=>n.textContent='');
    renderPool();
    if(document.getElementById('syncSeconds'))document.getElementById('syncSeconds').value=state.settings?.poll_seconds??2;
    if(document.getElementById('syncMinuteSeconds'))document.getElementById('syncMinuteSeconds').value=state.settings?.minute_poll_seconds??30;
    if(document.getElementById('syncDailySeconds'))document.getElementById('syncDailySeconds').value=state.settings?.daily_poll_seconds??300;
    if(document.getElementById('syncNewsSeconds'))document.getElementById('syncNewsSeconds').value=state.settings?.news_poll_seconds??300;
    settingsAvailability(true);
  }
  async function load(){
    if(busy){reloadRequested=true;return;}
    busy=true;
    if(!state){
      settingsAvailability(false,'正在读取设置…');
    }else{
      applyLoadedState();
    }
    try{
      const q=document.getElementById('syncSearch')?.value||'';
      state=await api('?q='+encodeURIComponent(q));
      applyLoadedState();
    }catch(e){
      error(e);
      if(!state)settingsAvailability(false,'设置读取失败：'+e.message,true);
    }finally{
      busy=false;
      if(reloadRequested){reloadRequested=false;load();}
    }
  }
  async function preloadDataSync(){
    if(state||busy)return;
    try{
      state=await api('?q=');
      applyLoadedState();
    }catch{}
  }
  if(researchpool){
    researchpool.addEventListener('click',async e=>{
      const b=e.target.closest('[data-symbol]');if(!b||!state)return;
      if(b.dataset.pool&&!window.confirm(`将 ${b.dataset.symbol} 移出研究池并移出自选列表？旧历史和真实持仓会保留。`))return;
      b.disabled=true;
      try{
        const row=[...(state.pool||[]),...(state.watchlist||[]),...(state.catalogue||[])].find(r=>r.symbol===b.dataset.symbol);
        if(!row)throw Error('标的已变化，请刷新研究池');
        await api(b.dataset.pool?'/pool':'/watchlist',{...row,action:b.dataset.action});
        await load();
      }catch(e){error(e);b.disabled=false;}
    });
    async function addPoolItem(watch){
      const buttons=['syncPoolAdd','syncAdd'].map(id=>document.getElementById(id)).filter(Boolean);
      buttons.forEach(b=>b.disabled=true);
      const statusEl=document.getElementById('syncPoolStatus');
      const sumEl=document.getElementById('syncPoolSummary');
      const setPoolStatus=msg=>{
        if(statusEl){statusEl.textContent=msg;statusEl.hidden=!msg;}
      };
      setPoolStatus('正在请求数据后端纳入标的并同步近 3 年多周期数据…');
      if(sumEl)sumEl.textContent='正在请求数据后端纳入标的并同步近 3 年多周期数据…';
      try{
        const payload={symbol:document.getElementById('syncSymbol').value,name:document.getElementById('syncName').value,group:document.getElementById('syncGroup').value,asset_type:document.getElementById('syncKind').value};
        const res=await api('/pool',payload);
        if(watch)await api('/watchlist',payload);
        await load();
        if(res?.onboarding?.added_to_universe||res?.onboarding?.backfill_started){
          const okMsg='✓ 已纳入数据后端支持，日频近 3 年数据已就绪，多周期分钟线正在后台补全';
          setPoolStatus(okMsg);
          if(sumEl&&sumEl.textContent)sumEl.textContent=`${sumEl.textContent} · ${okMsg}`;
          if(typeof setTimeout==='function'){
            const timer=setTimeout(()=>{load();},6000);
            if(timer&&typeof timer.unref==='function')timer.unref();
          }
        }else if(res?.onboarding?.onboarded){
          setPoolStatus('✓ 已加入研究池，近 3 年数据已同步就绪');
        }else{
          setPoolStatus('');
        }
      }catch(e){setPoolStatus('');error(e);}finally{buttons.forEach(b=>b.disabled=false);}
    }
    document.getElementById('syncPoolAdd').onclick=()=>addPoolItem(false);
    document.getElementById('syncAdd').onclick=()=>addPoolItem(true);
    document.getElementById('syncSearchButton').onclick=()=>{poolPage=1;renderPool();};
    document.getElementById('syncSearch').oninput=()=>{poolPage=1;renderPool();};
    document.getElementById('syncPoolScope').onchange=()=>{poolPage=1;renderPool();};
    document.getElementById('syncPoolTabs').onclick=e=>{const b=e.target.closest('[data-pool-type]');if(b)selectPoolType(b.dataset.poolType);};
    document.getElementById('syncPoolTabs').onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
      e.preventDefault();const index=poolTabs.findIndex(([key])=>key===poolType);
      const next=e.key==='Home'?0:e.key==='End'?poolTabs.length-1:(index+(e.key==='ArrowRight'?1:-1)+poolTabs.length)%poolTabs.length;
      selectPoolType(poolTabs[next][0]);document.getElementById('poolTab'+poolType)?.focus();
    };
    document.getElementById('syncPoolPrev').onclick=()=>{poolPage=Math.max(1,poolPage-1);renderPool();};
    document.getElementById('syncPoolNext').onclick=()=>{poolPage++;renderPool();};
    document.getElementById('syncOpenAdd').onclick=()=>{document.getElementById('syncAddDetails').open=true;document.getElementById('syncSymbol').focus();};
    document.getElementById('syncSearch').onkeydown=e=>{if(e.key==='Enter'){poolPage=1;renderPool();}};
  }
  const form=document.getElementById('syncSettingsForm');
  if(form){
    form.onsubmit=async e=>{
      e.preventDefault();if(!settingsReady)return;
      settingsAvailability(false,'正在保存设置…');
      try{
        const poll=Math.max(2,Math.min(300,Number(document.getElementById('syncSeconds').value)||2));
        const minPoll=Math.max(15,Math.min(3600,Number(document.getElementById('syncMinuteSeconds').value)||30));
        const dailyPoll=Math.max(60,Math.min(86400,Number(document.getElementById('syncDailySeconds').value)||300));
        const newsPoll=Math.max(60,Math.min(86400,Number(document.getElementById('syncNewsSeconds').value)||300));
        try{await api('/settings',{poll_seconds:poll,minute_poll_seconds:minPoll,daily_poll_seconds:dailyPoll,news_poll_seconds:newsPoll});}
        catch(_err){await api('/settings',{poll_seconds:poll,news_poll_seconds:Math.max(300,newsPoll)});}
        await load();
        if(settingsReady)document.getElementById('syncSaved').textContent='已保存';
      }catch(e){error(e);settingsAvailability(true,'保存失败：'+e.message);}
    };
  }
  const retryBtn=document.getElementById('syncSettingsRetry');
  if(retryBtn)retryBtn.onclick=load;
  const checkBackendBtn=document.getElementById('syncBackendCheckBtn');
  if(checkBackendBtn)checkBackendBtn.onclick=()=>window.loadBackendSettings?.();
  window.preloadDataSync=preloadDataSync;
  window.loadDataSync=load;
  if(settings?.classList.contains('active')||researchpool?.classList.contains('active'))load();
})();
