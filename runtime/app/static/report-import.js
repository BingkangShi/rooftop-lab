/* One manual, bounded ingestion control in the existing report library. */
(() => {
  const base='/workbench/api/reports/import';
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const labels={RUNNING:'正在入库',PAUSING:'当前页完成后暂停',PAUSED:'已暂停',FAILED:'失败 · 等待人工核查',BATCH_LIMIT:'本批完成 · 仍有未覆盖页',INTERRUPTED:'工作进程已停止 · 可手动续跑',SUCCESS:'该查询区间已遍历'};
  let timer=null,loading=false,lastPayload=null,shownProgress='';
  function jobsHtml(data){
    return (data.jobs||[]).map(job=>{
      const status=job.effective_status||job.status,total=job.total_pages!==null&&job.total_pages!==undefined&&Number.isFinite(Number(job.total_pages))?Math.max(0,Number(job.total_pages)):null,done=Math.max(0,Number(job.processed_pages)||0);
      const remaining=total===null||total===undefined?'总页数未知':`未覆盖 ${Math.max(0,total-done)} 页`;
      const active=['RUNNING','PAUSING'].includes(status),resumable=['PAUSED','FAILED','BATCH_LIMIT','INTERRUPTED'].includes(status);
      return `<article class="report-import-job"><header><strong>${escape(job.scope_label||job.stock||'全市场股票研报')} · ${escape(labels[status]||status)}</strong><small>${escape(job.begin_date)} → ${escape(job.end_date)}</small></header><progress max="${Math.max(1,Number(total)||1)}" value="${done}" aria-label="已保存分页进度"></progress><div>已保存 ${done}${total===null||total===undefined?'':` / ${total}`} 页 · ${remaining} · 已处理 ${Number(job.fetched_rows||0)} 条（新增及更新）</div><small>下次从第 ${Number(job.next_page||1)} 页开始 · 每批最多 ${Number(job.pages_per_batch)} 页 · ${escape(job.updated_at||'')}</small>${job.last_error?`<div class="report-import-error">${escape(job.last_error)}</div>`:''}<div class="report-import-actions">${active?`<button type="button" class="secondary-button" data-ri-pause="${escape(job.id)}" ${status==='PAUSING'?'disabled':''}>暂停入库</button>`:''}${resumable?`<button type="button" class="secondary-button" data-ri-resume="${escape(job.id)}" ${data.active?'disabled':''}>继续下一批</button>`:''}</div></article>`;
    }).join('')||'<p>尚无手动入库任务。展开本面板不会访问外部数据源。</p>';
  }
  async function api(path,payload){
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
    try{
      const response=await fetch(base+path,{signal:controller.signal,headers:{'Content-Type':'application/json',Accept:'application/json'},...(payload?{method:'POST',body:JSON.stringify(payload)}:{})});
      const data=await response.json();
      if(!response.ok)throw new Error(response.status===404?'后台尚未加载入库接口，请重启项目服务。':data.error||'入库请求暂不可用。');
      return data;
    }finally{clearTimeout(timeout);}
  }
  function visible(panel){return panel.isConnected&&panel.open&&panel.closest('#researchView')?.classList.contains('active');}
  function schedule(panel){
    clearTimeout(timer);
    if(visible(panel)&&lastPayload?.active)timer=setTimeout(()=>load(panel),3000);
  }
  async function load(panel){
    if(loading)return;
    loading=true;
    const state=panel.querySelector('[data-ri-status]');
    try{
      const data=await api('/status');
      if(!Array.isArray(data.jobs))throw new Error('任务状态格式异常，未启动新采集。');
      lastPayload=data;
      panel.querySelector('[data-ri-jobs]').innerHTML=jobsHtml(data);
      panel.querySelector('[data-ri-start]').disabled=!!data.active;
      state.textContent=`本地券商研报 ${Number(data.documents||0)} 条 · 现有免费东财源 · 全部未完成任务及最近 30 个完成任务 · 不调用 LLM`;
      panel.querySelectorAll('[data-ri-pause]').forEach(button=>button.onclick=()=>action(panel,'pause',{job_id:button.dataset.riPause}));
      panel.querySelectorAll('[data-ri-resume]').forEach(button=>button.onclick=()=>action(panel,'resume',{job_id:button.dataset.riResume}));
      const progress=data.jobs.map(job=>`${job.id}:${job.stored_rows||0}`).join('|');
      if(progress!==shownProgress&&typeof window!=='undefined'&&typeof window.loadReportLibrary==='function')window.loadReportLibrary();
      shownProgress=progress;
    }catch(error){state.textContent=error.name==='AbortError'?'状态读取超时；不能据此判断任务停止，请手动读取状态。':error.message;}
    finally{loading=false;schedule(panel);}
  }
  async function action(panel,kind,payload){
    if(panel.dataset.busy==='1')return;
    panel.dataset.busy='1';
    panel.querySelectorAll('button').forEach(button=>button.disabled=true);
    const state=panel.querySelector('[data-ri-status]');
    let outcome='';
    try{
      const data=await api('/'+kind,payload);
      if(kind==='start')panel.dataset.requestId='';
      outcome=data.message||'任务状态已更新。';
    }catch(error){
      outcome=error.name==='AbortError'?'请求结果尚未确认；不会自动重发，请先读取任务状态。':error.message;
    }finally{
      panel.dataset.busy='0';
      panel.querySelectorAll('button').forEach(button=>button.disabled=false);
      // A GET checks an ambiguous POST; it never launches or repeats a job.
      await load(panel);
      state.textContent=outcome+' '+state.textContent;
    }
  }
  function localDay(date){return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;}
  function mount(){
    const host=document.getElementById('researchView'),anchor=host?.querySelector('#manualReportImportAnchor');
    if(!anchor||host.querySelector('#manualReportImport'))return;
    const end=new Date(),begin=new Date();begin.setDate(begin.getDate()-30);
    const panel=document.createElement('details');panel.id='manualReportImport';panel.className='report-import';
    panel.innerHTML=`<summary>高级 · 指定股票 / 批量研报入库</summary><p>从东方财富导入股票券商研报索引。默认近 30 天，每页最多 100 条，每批 1–20 页；失败可手动重试。</p><form class="report-import-form"><label>查询范围<select data-ri-scope aria-label="研报查询范围"><option value="stock">指定 A 股股票</option><option value="market">全市场股票研报</option></select></label><label>股票代码<input data-ri-stock aria-label="研报股票代码" inputmode="numeric" maxlength="6" pattern="[0-9]{6}" placeholder="例如 600519" required></label><label>开始日期<input data-ri-begin aria-label="研报开始日期" type="date" value="${localDay(begin)}" max="${localDay(end)}" required></label><label>结束日期<input data-ri-end aria-label="研报结束日期" type="date" value="${localDay(end)}" max="${localDay(end)}" required></label><label>每批页数<input data-ri-pages aria-label="研报每批页数" type="number" min="1" max="20" step="1" value="3" required></label><button type="submit" class="primary-button" data-ri-start>开始本批入库</button><button type="button" class="secondary-button" data-ri-read>读取任务状态</button></form><p role="status" aria-live="polite" data-ri-status>仅在点击开始或继续时采集；展开只读取本地任务状态。</p><div data-ri-jobs></div>`;
    panel.querySelector('[data-ri-scope]').onchange=event=>{const input=panel.querySelector('[data-ri-stock]');input.disabled=event.target.value==='market';input.required=!input.disabled;panel.dataset.requestId='';};
    panel.querySelector('form').addEventListener('input',()=>{panel.dataset.requestId='';});
    panel.querySelector('form').onsubmit=event=>{
      event.preventDefault();
      if(!panel.dataset.requestId)panel.dataset.requestId=crypto.randomUUID();
      const scope=panel.querySelector('[data-ri-scope]').value;
      action(panel,'start',{scope,stock:scope==='stock'?panel.querySelector('[data-ri-stock]').value.trim():'',begin_date:panel.querySelector('[data-ri-begin]').value,end_date:panel.querySelector('[data-ri-end]').value,pages_per_batch:Number(panel.querySelector('[data-ri-pages]').value),request_id:panel.dataset.requestId});
    };
    panel.querySelector('[data-ri-read]').onclick=()=>load(panel);
    panel.addEventListener('toggle',()=>{clearTimeout(timer);if(panel.open)load(panel);});
    anchor.before(panel);
  }
  const host=document.getElementById('researchView');
  if(host){new MutationObserver(()=>{mount();const panel=host.querySelector('#manualReportImport');if(panel&&!visible(panel))clearTimeout(timer);}).observe(host,{childList:true,attributes:true,attributeFilter:['class']});mount();}
})();
