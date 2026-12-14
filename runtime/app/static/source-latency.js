(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const names={RUNNING:'正在测试',COMPLETED:'测试完成',FAILED:'测试失败',INTERRUPTED:'上次测试被服务重启中断',IDLE:'尚未测试'};
  const regions={domestic:'境内',overseas:'境外'};
  let report={status:'IDLE',results:[]},timer=null,loaded=false;
  function draw(){
    const rows=new Map((report.results||[]).map(r=>[r.code,r]));
    document.querySelectorAll('[data-latency-code]').forEach(el=>{
      const r=rows.get(el.dataset.latencyCode),ms=r?.median_ms;
      const value=typeof ms==='number'&&Number.isFinite(ms)&&ms>=0?`${ms.toFixed(1)} ms`:'N/A';
      el.innerHTML=`<span>请求延迟</span><strong>${esc(value)}</strong>`;
    });
    const state=document.getElementById('sourceLatencyState');
    for(const region of Object.keys(regions)){
      const button=document.getElementById('sourceLatencyTest-'+region);
      if(button)button.disabled=report.status==='RUNNING';
    }
    const measured=(report.results||[]).filter(r=>!report.tested_codes||report.tested_codes.includes(r.code));
    if(state)state.textContent=`${regions[report.region]||(report.total?'历史全量':'')}${names[report.status]||report.status}${report.total?` · ${report.completed}/${report.total}`:''}${report.status==='COMPLETED'?` · 成功 ${measured.filter(r=>r.status==='SUCCESS').length} / 失败 ${measured.filter(r=>r.status==='FAILED').length} / 部分成功 ${measured.filter(r=>r.status==='PARTIAL').length} / 未测得 ${measured.filter(r=>['SKIPPED','UNMEASURED'].includes(r.status)).length}`:''}`;
  }
  async function refresh(){
    clearTimeout(timer);
    try{const res=await fetch('/api/source-latency');if(!res.ok)throw Error('无法读取延迟测试');report=await res.json();draw();if(report.status==='RUNNING')timer=setTimeout(refresh,1500);}
    catch(e){const el=document.getElementById('sourceLatencyState');if(el)el.textContent=e.message;}
  }
  window.mountSourceLatency=()=>{
    const panel=document.querySelector('.source-catalog');if(!panel)return;
    if(!document.getElementById('sourceLatencyTest-domestic')){
      panel.querySelector('.panel-head').insertAdjacentHTML('beforeend','<div class="source-latency-actions"><button id="sourceLatencyTest-domestic" class="secondary-button">境内数据延迟检测</button><button id="sourceLatencyTest-overseas" class="secondary-button">境外数据延迟检测</button></div>');
      panel.querySelector('.panel-head').insertAdjacentHTML('afterend','<p class="source-latency-state"><span id="sourceLatencyState" role="status"></span> · 3 次完整响应耗时的中位数；仅检测所选分组，使用当前网络</p>');
      for(const region of Object.keys(regions))document.getElementById('sourceLatencyTest-'+region).onclick=async e=>{
        e.target.disabled=true;
        try{const r=await fetch('/api/source-latency',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({region})});const v=await r.json();if(!r.ok)throw Error(v.error||'测试启动失败');report=v;draw();timer=setTimeout(refresh,600);}
        catch(x){document.getElementById('sourceLatencyState').textContent=x.message;e.target.disabled=false;}
      };
    }
    draw();if(!loaded){loaded=true;refresh();}
  };
})();
