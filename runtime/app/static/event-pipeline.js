(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const stamp=v=>v&&Number.isFinite(Date.parse(v))?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'—';
  const statuses={QUEUED:'等待更新',RUNNING:'正在更新',COMPLETED:'更新完成',SUCCESS:'更新完成',PARTIAL:'部分完成',FAILED:'更新失败',EMPTY:'暂无新闻',INTERRUPTED:'更新已中断'};
  let timer=null,busy=false,lastState='';
  async function api(path='',body){const r=await fetch('/api/event-pipeline'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});const v=await r.json();if(!r.ok)throw Error(v.error||'请求失败');return v;}
  async function openGraph(id){
    let select=document.getElementById('graphSelect');
    if(!Array.from(select?.options||[]).some(option=>option.value===String(id))){await window.renderGraphPage?.();select=document.getElementById('graphSelect');}
    if(!Array.from(select?.options||[]).some(option=>option.value===String(id)))throw Error('事件图未载入，请刷新图列表');
    select.value=String(id);await select.onchange?.({target:select});
    document.getElementById('graphCanvas')?.scrollIntoView({behavior:'smooth',block:'start'});
  }
  async function refresh(){
    const box=document.getElementById('eventPipelineStatus');if(!box||busy)return;busy=true;
    try{
      const v=await api(),signature=JSON.stringify(v);if(signature===lastState)return;lastState=signature;
      const current=(v.runs||[])[0],active=current&&['QUEUED','RUNNING'].includes(current.status),config=v.settings||{};
      for(const id of ['eventCollect','eventRebuild'])document.getElementById(id).disabled=!!active||(id==='eventCollect'&&!config.network_enabled);
      const recent=[...new Map((v.predictions||[]).map(p=>[p.graph_id,p]).reverse()).values()].sort((a,b)=>String(b.issued_at).localeCompare(String(a.issued_at)));
      const total=current?.result?.rows;
      const activeGid=String(document.getElementById('graphSelect')?.value||'');
      box.innerHTML='<p class="event-update-status">'+esc(current?statuses[current.status]||current.status:'尚未更新')+(current?' · '+esc(stamp(current.finished_at||current.created_at)):'')+(Number.isFinite(total)?' · '+total+' 篇新闻':'')+'</p>'+
        (current?.result?.error?'<p role="alert">'+esc(current.result.error)+'</p>':'')+
        (!config.network_enabled?'<p>联网已关闭，仍可用本地新闻更新。</p>':'')+
        '<div class="event-topic-list">'+(recent.map(p=>{
          const isForecast=Number(p.payload?.scenario_count||0)>0||Number(p.graph_id)>=29;
          const isCurrent=String(p.graph_id)===activeGid;
          const badge=isForecast?'<em class="event-topic-badge is-forecast">条件预测专题</em>':'<em class="event-topic-badge">行业新闻图谱</em>';
          const scenMeta=Number(p.payload?.scenario_count||0)>0?` · ${Number(p.payload.scenario_count)} 种情景`:'';
          return '<button type="button" class="event-topic-link'+(isForecast?' is-featured':'')+(isCurrent?' is-active':'')+'" data-event-graph="'+esc(p.graph_id)+'">'+badge+'<strong>'+esc(p.topic)+'</strong><span>'+Number(p.payload?.sample_count||0)+' 篇信源'+esc(scenMeta)+' · '+esc(stamp(p.issued_at))+'</span><span class="event-topic-cta" aria-hidden="true">切换至该事件图 →</span></button>';
        }).join('')||'<p>暂无新闻事件图。采集新闻或用本地新闻更新后，主题会显示在这里。</p>')+'</div>';
      box.querySelectorAll('[data-event-graph]').forEach(button=>button.onclick=async()=>{try{box.querySelectorAll('[data-event-graph]').forEach(b=>b.classList?.toggle('is-active',b===button));await openGraph(button.dataset.eventGraph);}catch(error){document.getElementById('eventPipelineError').textContent=error.message;}});
    }catch(e){box.textContent=e.message;}finally{busy=false;}
  }
  window.mountEventPipeline=()=>{
    clearInterval(timer);lastState='';const root=document.getElementById('graphsView');if(!root)return;
    root.querySelector('.event-pipeline-panel')?.remove();
    root.insertAdjacentHTML('beforeend','<section class="panel event-pipeline-panel"><div class="panel-head"><h2>事件图构建</h2><button type="button" id="openEventGraphWorkflowSettings" class="secondary-button">⚙ 配置工作流各环节 LLM</button></div><div class="sync-toolbar"><button id="eventCollect" class="primary-button">采集自选新闻并更新图</button><button id="eventRebuild" class="secondary-button">用本地新闻更新图</button><button id="eventGraphsReload" class="secondary-button">刷新图列表</button></div><p id="eventPipelineError" role="alert"></p><div id="eventPipelineStatus" role="status">读取本地状态…</div></section>');
    for(const [id,kind] of [['eventCollect','network'],['eventRebuild','local']])document.getElementById(id).onclick=async e=>{
      const error=document.getElementById('eventPipelineError');error.textContent='';e.target.disabled=true;
      try{await api('/run',{kind});lastState='';await refresh();}catch(x){error.textContent=x.message;e.target.disabled=false;}
    };
    document.getElementById('openEventGraphWorkflowSettings').onclick=()=>window.navigateWorkspace?.('eventgraphworkflows');
    document.getElementById('eventGraphsReload').onclick=async()=>{try{await window.renderGraphPage?.();}catch(error){document.getElementById('eventPipelineError').textContent=error.message;}};
    refresh();timer=setInterval(()=>{if(root.classList.contains('active'))refresh();},5000);
  };
  const fmtPrice=(v,m={})=>{
    const num=Number(v||0),pre=m.unit_prefix!==undefined?m.unit_prefix:'¥',suf=m.unit_suffix||'';
    if(Math.abs(num)>=500)return pre+Math.round(num).toLocaleString('zh-CN')+suf;
    if(Math.abs(num)>=10)return pre+num.toFixed(2)+suf;
    return pre+num.toFixed(3)+suf;
  };
  const smoothCurvePath=pts=>{
    if(!pts.length)return '';
    let d=`M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    for(let i=0;i<pts.length-1;i++){
      const p0=pts[i],p1=pts[i+1],dx=(p1.x-p0.x)*0.38;
      d+=` C ${(p0.x+dx).toFixed(1)} ${p0.y.toFixed(1)}, ${(p1.x-dx).toFixed(1)} ${p1.y.toFixed(1)}, ${p1.x.toFixed(1)} ${p1.y.toFixed(1)}`;
    }
    return d;
  };
  const themeSeriesColor=(hex,isExp=false)=>{
    if(isExp)return 'var(--eg-c-gold)';
    const c=String(hex||'').toLowerCase();
    if(c==='#fbbf24'||c==='#f59e0b'||c==='#eab308')return 'var(--eg-c-gold)';
    if(c==='#ef4444'||c==='#f87171'||c==='#dc2626')return 'var(--eg-c-red)';
    if(c==='#38bdf8'||c==='#06b6d4'||c==='#0ea5e9'||c==='#3b82f6')return 'var(--eg-c-blue)';
    if(c==='#10b981'||c==='#34d399'||c==='#14b8a6')return 'var(--eg-c-green)';
    if(c==='#f97316'||c==='#fb923c')return 'var(--eg-c-orange)';
    if(c==='#6366f1'||c==='#8b5cf6'||c==='#a78bfa')return 'var(--eg-c-purple)';
    if(c==='#ec4899'||c==='#f472b6')return 'var(--eg-c-pink)';
    if(c==='#94a3b8'||c==='#64748b')return 'var(--eg-c-slate)';
    return hex||'var(--accent)';
  };
  const compactAxisDate=raw=>{
    const s=String(raw||'').trim();
    return s
      .replace(/\s+\d{1,2}:\d{2}(:\d{2})?$/,'')
      .replace(/^20(\d{2})[-/.]/,'$1-')
      .replace(/\(\+\d+M\)$/i,'')
      .replace(/10月27日收盘/,'10-27收盘')
      .replace(/中旬$/,'中');
  };
  const compactStageLabel=raw=>{
    const s=String(raw||'').trim();
    return s.length>9?s.slice(0,9):s;
  };
  window.renderGraphPriceCurve=(data,safe=esc)=>{
    const pc=data?.graph?.price_curves;if(!pc||!Array.isArray(pc.metrics)||!pc.metrics.length)return '';
    const ts=pc.timestamps||[],nowIdx=Number.isInteger(pc.now_index)?pc.now_index:4,nodes=Array.isArray(data?.nodes)?data.nodes:[];
    const nodeIdByKey=Object.fromEntries(nodes.map(n=>[n.node_key,n.id]));
    const W=1360,H=434,padL=86,padR=218,padT=38,padB=88,plotW=W-padL-padR,plotH=H-padT-padB;
    const xAt=i=>padL+(ts.length>1?(i/(ts.length-1))*plotW:plotW/2);
    const items=pc.metrics.map((m,idx)=>{
      const allSeries=[...(m.series||[]),...(m.expected?[m.expected]:[])];
      const allVals=allSeries.flatMap(s=>s.values||[]).concat(m.msrp?[m.msrp]:[],m.sell_band||[]).filter(v=>Number.isFinite(Number(v)));
      const rawMin=Math.min(...allVals),rawMax=Math.max(...allVals),span=Math.max(rawMax-rawMin,rawMax*0.08,0.02);
      const minV=rawMax>=500?Math.floor((rawMin-span*0.12)/100)*100:Math.max(0,Number((rawMin-span*0.14).toFixed(3)));
      const maxV=rawMax>=500?Math.ceil((rawMax+span*0.12)/100)*100:Number((rawMax+span*0.14).toFixed(3));
      const yAt=v=>padT+plotH-((v-minV)/Math.max(1e-6,maxV-minV))*plotH;
      const yTicks=5,gridLines=Array.from({length:yTicks+1},(_,k)=>{const v=minV+((maxV-minV)*k)/yTicks,y=yAt(v);return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W-padR}" y2="${y.toFixed(1)}" class="eg-pc-grid"/><text x="${padL-10}" y="${(y+4).toFixed(1)}" text-anchor="end" class="eg-pc-axis-txt">${safe(fmtPrice(v,m))}</text>`;}).join('');
      const xAxis=ts.map((t,i)=>{
        const x=xAt(i),isNow=i===nowIdx,dateTxt=compactAxisDate(t.label),stageTxt=compactStageLabel(t.stage||'');
        const dateY=padT+plotH+22,stageRow=i%2,stageY=padT+plotH+(stageRow===0?44:68),stemEndY=stageY-11;
        return `<line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${padT+plotH}" class="eg-pc-vgrid${isNow?' is-now':''}"/><line x1="${x.toFixed(1)}" y1="${padT+plotH}" x2="${x.toFixed(1)}" y2="${stemEndY}" class="eg-pc-tick-stem${isNow?' is-now':''}"/><text x="${x.toFixed(1)}" y="${dateY}" text-anchor="middle" class="eg-pc-axis-txt${isNow?' is-now':''}"><title>${safe(t.label||'')}</title>${safe(dateTxt)}</text><text x="${x.toFixed(1)}" y="${stageY}" text-anchor="middle" class="eg-pc-stage-txt${isNow?' is-now':''}"><title>${safe(t.stage||'')}</title>${safe(stageTxt)}</text>`;
      }).join('');
      const upper=m.series?.[0]?.values||[],lower=m.series?.[m.series.length-1]?.values||[];
      let fanPoly='';
      if(upper.length===ts.length&&lower.length===ts.length){
        const fPts=[];
        for(let i=nowIdx;i<ts.length;i++)fPts.push(`${xAt(i).toFixed(1)},${yAt(upper[i]).toFixed(1)}`);
        for(let i=ts.length-1;i>=nowIdx;i--)fPts.push(`${xAt(i).toFixed(1)},${yAt(lower[i]).toFixed(1)}`);
        fanPoly=`<polygon points="${fPts.join(' ')}" class="eg-pc-fan"/>`;
      }
      const band=Array.isArray(m.sell_band)&&m.sell_band.length===2?`<rect x="${xAt(nowIdx).toFixed(1)}" y="${yAt(m.sell_band[1]).toFixed(1)}" width="${(W-padR-xAt(nowIdx)).toFixed(1)}" height="${Math.max(2,yAt(m.sell_band[0])-yAt(m.sell_band[1])).toFixed(1)}" class="eg-pc-sell-band"/><text x="${(xAt(nowIdx)+8).toFixed(1)}" y="${(yAt(m.sell_band[1])+15).toFixed(1)}" class="eg-pc-band-txt">${safe(m.sell_band_label||'核心操作窗口')}</text>`:'';
      const msrpY=m.msrp?yAt(m.msrp):null;
      const msrpLine=msrpY!==null?`<line x1="${padL}" y1="${msrpY.toFixed(1)}" x2="${W-padR}" y2="${msrpY.toFixed(1)}" class="eg-pc-msrp"/><text x="${padL+8}" y="${(msrpY-6).toFixed(1)}" class="eg-pc-msrp-txt">${safe(m.msrp_label||'基准锚点')}</text>`:'';
      const nowX=xAt(nowIdx);
      const nowBanner=`<line x1="${nowX.toFixed(1)}" y1="${padT-8}" x2="${nowX.toFixed(1)}" y2="${padT+plotH}" class="eg-pc-now-line"/><rect x="${(nowX-58).toFixed(1)}" y="6" width="116" height="20" rx="10" class="eg-pc-now-pill"/><text x="${nowX.toFixed(1)}" y="20" text-anchor="middle" class="eg-pc-now-txt">当前实盘分界点</text>`;
      const endSlots=(m.series||[]).concat(m.expected?[m.expected]:[]).map(s=>({s,y:yAt(s.values[s.values.length-1])})).sort((a,b)=>a.y-b.y);
      for(let i=1;i<endSlots.length;i++)if(endSlots[i].y-endSlots[i-1].y<16)endSlots[i].y=endSlots[i-1].y+16;
      const labelYByCode=Object.fromEntries(endSlots.map(e=>[e.s.code,e.y]));
      const renderLine=(s,isExp=false)=>{
        const pts=(s.values||[]).map((v,i)=>({x:xAt(i),y:yAt(v),v,i})),histPts=pts.slice(0,nowIdx+1),forePts=pts.slice(nowIdx);
        const nid=s.node_key&&nodeIdByKey[s.node_key]?` data-focus-graph-node="${safe(nodeIdByKey[s.node_key])}"`:'';
        const last=pts[pts.length-1],ly=labelYByCode[s.code]??last.y,clr=themeSeriesColor(s.color,isExp);
        const dots=pts.map(p=>`<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${isExp?4.5:p.i===nowIdx?4.2:3.2}" style="fill:${clr}" class="eg-pc-dot"><title>${safe(s.name)} · ${safe(ts[p.i]?.label||'')}: ${safe(fmtPrice(p.v,m))}</title></circle>`).join('');
        return `<g class="eg-pc-series${isExp?' is-expected':''}" data-series-code="${safe(s.code)}"${nid}><path d="${smoothCurvePath(histPts)}" style="stroke:${clr}" class="eg-pc-path-hist${isExp?' is-exp':''}"/><path d="${smoothCurvePath(forePts)}" style="stroke:${clr}" class="eg-pc-path-fore${isExp?' is-exp':''}"/>${dots}<text x="${(W-padR+10).toFixed(1)}" y="${(ly+4).toFixed(1)}" style="fill:${clr}" class="eg-pc-end-label${isExp?' is-exp':''}">${safe(s.code)} ${safe(fmtPrice(last.v,m))} (${safe(s.prob)})</text></g>`;
      };
      const paths=(m.series||[]).map(s=>renderLine(s,false)).join('')+(m.expected?renderLine(m.expected,true):'');
      const legendHtml=allSeries.map(s=>{const isExp=s===m.expected,clr=themeSeriesColor(s.color,isExp);return `<span class="eg-pc-legend-item${isExp?' is-exp':''}"><i style="background:${clr}"></i><b>${safe(s.code)}</b><span>${safe(s.name||s.code)}</span><em>(${safe(s.prob)})</em></span>`;}).join('');
      const nowVal=m.expected?.values?.[nowIdx]??m.series?.[0]?.values?.[nowIdx]??0;
      const foreExp=m.expected?.values?.slice(nowIdx)||[nowVal];
      const peakExp=Math.max(...foreExp),troughExp=Math.min(...foreExp),endExp=m.expected?.values?.[ts.length-1]??nowVal;
      const peakG1=Math.max(...(m.series?.[0]?.values?.slice(nowIdx)||[nowVal]));
      const troughG3=Math.min(...(m.series?.[m.series.length-1]?.values?.slice(nowIdx)||[nowVal]));
      const chgPct=nowVal?((endExp-nowVal)/nowVal)*100:0;
      const isBear=chgPct<-1.5;
      const stageTag=m.stage_judgement||(chgPct>2?'分阶段看涨 · 中枢上移':isBear?'受制抽血/证伪 · 重心下移寻底':'存量博弈 · 箱体区间震荡');
      const stageCls=chgPct>2?'is-up':isBear?'is-down':'is-flat';
      const titleText=m.label||m.name||m.title||`预测标的 #${idx+1}`;
      const midStatHtml=isBear?`<span>期望探底 <b class="is-red">${safe(fmtPrice(troughExp,m))}</b></span>`:`<span>期望峰值 <b class="is-gold">${safe(fmtPrice(peakExp,m))}</b></span>`;
      const kpi2Html=isBear?`<div class="eg-pc-kpi"><span>阶段期望探底低点</span><strong class="is-red">${safe(fmtPrice(troughExp,m))}</strong><small>情绪退潮/估值压缩下沿</small></div>`:`<div class="eg-pc-kpi"><span>短中期期望峰值</span><strong class="is-gold">${safe(fmtPrice(peakExp,m))}</strong><small>概率加权阶段高点</small></div>`;
      const kpi3Html=isBear?`<div class="eg-pc-kpi"><span>悲观情景极值下沿 (G3)</span><strong class="is-red">${safe(fmtPrice(troughG3,m))}</strong><small>流动性踩踏/业绩爆雷极限位</small></div>`:`<div class="eg-pc-kpi"><span>乐观情景上沿峰值 (G1)</span><strong class="is-red">${safe(fmtPrice(peakG1,m))}</strong><small>上行分支极值上限</small></div>`;
      return `<details class="eg-price-curve-item"${idx===0?' open':''} data-price-metric-pane="${safe(m.id)}"><summary class="eg-price-curve-summary"><div class="eg-pcs-left"><span class="eg-pcs-index">#${idx+1}</span><span class="eg-pcs-title">${safe(titleText)}</span><span class="eg-pcs-stage ${stageCls}">${safe(stageTag)}</span></div><div class="eg-pcs-right"><span>当前实盘 <b>${safe(fmtPrice(nowVal,m))}</b></span>${midStatHtml}<span>远期目标 <b class="${chgPct>=0?'is-emerald':'is-red'}">${safe(fmtPrice(endExp,m))} (${chgPct>=0?'+':''}${chgPct.toFixed(1)}%)</b></span><em class="eg-pcs-toggle-hint">点击展开/收起价格趋势图</em></div></summary><div class="eg-price-pane"><div class="eg-pc-kpi-row"><div class="eg-pc-kpi"><span>当前实盘基准 (${safe(ts[nowIdx]?.label||'2026-10-27')})</span><strong>${safe(fmtPrice(nowVal,m))}</strong><small>${safe(m.msrp_label||'基准锚点')} ${safe(fmtPrice(m.msrp||nowVal,m))}</small></div>${kpi2Html}${kpi3Html}<div class="eg-pc-kpi"><span>远期 (${safe(ts[ts.length-1]?.key||'1Y')}) 期望稳态价</span><strong class="${chgPct>=0?'is-emerald':'is-red'}">${safe(fmtPrice(endExp,m))} (${chgPct>=0?'+':''}${chgPct.toFixed(1)}%)</strong><small>${safe(m.sell_band_label||'多情景加权终局均值')}</small></div></div><div class="eg-pc-svg-wrap"><div class="eg-pc-chart-head"><div class="eg-pc-chart-title"><strong>${safe(titleText)}</strong><span>分阶段“时间-价格”预测曲线</span></div><div class="eg-pc-chart-legend">${legendHtml}</div></div><svg viewBox="0 0 ${W} ${H}" class="eg-pc-svg" role="img" aria-label="${safe(titleText)} 时间-价格预测曲线">${gridLines}${xAxis}${fanPoly}${band}${msrpLine}${nowBanner}${paths}</svg></div></div></details>`;
    }).join('');
    return `<section class="eg-price-curve-panel"><div class="eg-pc-header"><div><span class="eg-pc-kicker">STAGE DIRECTION & TIME-PRICE FORECAST CURVES</span><h3>${safe(pc.title||'分阶段方向判断与“时间-价格”预测曲线')}</h3></div></div><div class="eg-price-curve-accordion">${items}</div></section>`;
  };
  window.renderGraphStageChips=()=>'';
  window.renderGraphScenarioMatrix=()=>'';
})();
