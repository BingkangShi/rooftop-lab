(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const stamp=v=>v&&Number.isFinite(Date.parse(v))?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'—';
  const statuses={QUEUED:'等待更新',RUNNING:'正在更新',COMPLETED:'更新完成',SUCCESS:'更新完成',PARTIAL:'部分完成',FAILED:'更新失败',EMPTY:'暂无新闻',INTERRUPTED:'更新已中断'};
  let timer=null,busy=false,lastState='';
  const resolveUrl=u=>(typeof window!=='undefined'&&typeof window.__rooftopUrl==='function')?window.__rooftopUrl(u):u;
  async function api(path='',body){const r=await fetch(resolveUrl('/api/event-pipeline'+path),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});const v=await r.json();if(!r.ok)throw Error(v.error||'请求失败');return v;}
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
    root.insertAdjacentHTML('beforeend','<section class="panel event-pipeline-panel"><div class="panel-head"><h2>事件图构建</h2><span class="demo-pill" title="事件预测统一由 RoofTop 数据后端工作流与后端模型 API 驱动">● 数据后端工作流驱动</span></div><div class="sync-toolbar"><button id="eventCollect" class="primary-button">采集自选新闻并更新图</button><button id="eventRebuild" class="secondary-button">用本地新闻更新图</button><button id="eventGraphsReload" class="secondary-button">刷新图列表</button></div><p id="eventPipelineError" role="alert"></p><div id="eventPipelineStatus" role="status">读取本地状态…</div></section>');
    for(const [id,kind] of [['eventCollect','network'],['eventRebuild','local']])document.getElementById(id).onclick=async e=>{
      const error=document.getElementById('eventPipelineError');error.textContent='';e.target.disabled=true;
      try{await api('/run',{kind});lastState='';await refresh();}catch(x){error.textContent=x.message;e.target.disabled=false;}
    };
    document.getElementById('eventGraphsReload').onclick=async()=>{try{await window.renderGraphPage?.();}catch(error){document.getElementById('eventPipelineError').textContent=error.message;}};
    refresh();timer=setInterval(()=>{if(root.classList.contains('active'))refresh();},5000);
  };
  const fmtPrice=(v,m={})=>{
    const num=Number(v||0),pre=m.unit_prefix!==undefined?m.unit_prefix:'¥',suf=m.unit_suffix||'';
    if(Math.abs(num)>=500)return pre+Math.round(num).toLocaleString('zh-CN')+suf;
    if(Math.abs(num)>=10)return pre+num.toFixed(2)+suf;
    return pre+num.toFixed(3)+suf;
  };
  const computeMonotoneTangents=pts=>{
    const n=pts.length;
    if(n<=1)return new Array(n).fill(0);
    const deltas=new Array(n-1);
    for(let k=0;k<n-1;k++){
      const dx=pts[k+1].x-pts[k].x;
      deltas[k]=(pts[k+1].y-pts[k].y)/(Math.abs(dx)>1e-6?dx:1e-6);
    }
    const m=new Array(n);
    m[0]=deltas[0];
    m[n-1]=deltas[n-2];
    for(let i=1;i<n-1;i++){
      const d0=deltas[i-1],d1=deltas[i];
      if(d0*d1<=0){
        m[i]=0;
      }else{
        const spanX=pts[i+1].x-pts[i-1].x;
        let rawM=(pts[i+1].y-pts[i-1].y)/(Math.abs(spanX)>1e-6?spanX:1e-6);
        const alpha=rawM/d0,beta=rawM/d1,norm=Math.hypot(alpha,beta);
        if(norm>2.7)rawM*=2.7/norm;
        m[i]=rawM;
      }
    }
    return m;
  };
  const naturalSplinePath=pts=>{
    if(!Array.isArray(pts)||!pts.length)return '';
    if(pts.length===1)return `M ${pts[0].x.toFixed(2)} ${pts[0].y.toFixed(2)}`;
    const m=computeMonotoneTangents(pts);
    let d=`M ${pts[0].x.toFixed(2)} ${pts[0].y.toFixed(2)}`;
    for(let k=0;k<pts.length-1;k++){
      const p0=pts[k],p1=pts[k+1],h=p1.x-p0.x;
      const cx1=p0.x+h/3,cy1=p0.y+(m[k]*h)/3;
      const cx2=p1.x-h/3,cy2=p1.y-(m[k+1]*h)/3;
      d+=` C ${cx1.toFixed(2)} ${cy1.toFixed(2)}, ${cx2.toFixed(2)} ${cy2.toFixed(2)}, ${p1.x.toFixed(2)} ${p1.y.toFixed(2)}`;
    }
    return d;
  };
  const buildSmoothSvgPath=pts=>naturalSplinePath(pts);
  const buildLinearSmoothedForecastPoints=(xs,ys,nowIdx,yAt=v=>v)=>{
    const n=Math.min(Array.isArray(xs)?xs.length:0,Array.isArray(ys)?ys.length:0);
    if(!n)return {denseForePts:[],stageForePts:[],sub:12};
    const startIdx=Math.max(0,Math.min(Number.isInteger(nowIdx)?nowIdx:0,n-1));
    const stages=n-1-startIdx;
    if(stages<=0){
      const singleVal=Number(ys[startIdx]||0);
      const pt={x:Number(xs[startIdx]),y:yAt(singleVal),v:singleVal,rawV:singleVal,i:startIdx};
      return {denseForePts:[pt],stageForePts:[pt],sub:12};
    }
    const SUB=12,PASSES=6,M=stages*SUB+1;
    const xDense=new Array(M),vLinear=new Array(M);
    for(let k=0;k<stages;k++){
      const x0=Number(xs[startIdx+k]),x1=Number(xs[startIdx+k+1]);
      const v0=Number(ys[startIdx+k]),v1=Number(ys[startIdx+k+1]);
      for(let s=0;s<SUB;s++){
        const t=s/SUB,idx=k*SUB+s;
        xDense[idx]=x0+(x1-x0)*t;
        vLinear[idx]=v0+(v1-v0)*t;
      }
    }
    xDense[M-1]=Number(xs[n-1]);
    vLinear[M-1]=Number(ys[n-1]);
    let cur=vLinear.slice();
    const sampleMirror=(arr,idx)=>{
      if(idx<0){
        const r=Math.min(M-1,-idx);
        return 2*arr[0]-arr[r];
      }
      if(idx>=M){
        const r=Math.min(M-1,idx-(M-1));
        return 2*arr[M-1]-arr[M-1-r];
      }
      return arr[idx];
    };
    for(let pass=0;pass<PASSES;pass++){
      const next=new Array(M);
      next[0]=vLinear[0];
      next[M-1]=vLinear[M-1];
      for(let j=1;j<M-1;j++){
        next[j]=(
          sampleMirror(cur,j-2)+
          4*sampleMirror(cur,j-1)+
          6*cur[j]+
          4*sampleMirror(cur,j+1)+
          sampleMirror(cur,j+2)
        )/16;
      }
      cur=next;
    }
    const denseForePts=cur.map((v,j)=>({x:xDense[j],y:yAt(v),v,j}));
    const stageForePts=Array.from({length:stages+1},(_,k)=>{
      const dp=denseForePts[k*SUB];
      return {x:dp.x,y:dp.y,v:dp.v,rawV:Number(ys[startIdx+k]),i:startIdx+k};
    });
    return {denseForePts,stageForePts,sub:SUB};
  };
  const buildFanSvgPath=(upperPts,lowerPts)=>{
    if(!Array.isArray(upperPts)||upperPts.length<2||!Array.isArray(lowerPts)||lowerPts.length<2)return '';
    const mUp=computeMonotoneTangents(upperPts),mLow=computeMonotoneTangents(lowerPts);
    let d=`M ${upperPts[0].x.toFixed(2)} ${upperPts[0].y.toFixed(2)}`;
    for(let k=0;k<upperPts.length-1;k++){
      const p0=upperPts[k],p1=upperPts[k+1],h=p1.x-p0.x;
      d+=` C ${(p0.x+h/3).toFixed(2)} ${(p0.y+(mUp[k]*h)/3).toFixed(2)}, ${(p1.x-h/3).toFixed(2)} ${(p1.y-(mUp[k+1]*h)/3).toFixed(2)}, ${p1.x.toFixed(2)} ${p1.y.toFixed(2)}`;
    }
    const lastLow=lowerPts[lowerPts.length-1];
    d+=` L ${lastLow.x.toFixed(2)} ${lastLow.y.toFixed(2)}`;
    for(let k=lowerPts.length-2;k>=0;k--){
      const p0=lowerPts[k],p1=lowerPts[k+1],h=p1.x-p0.x;
      const cx1=p0.x+h/3,cy1=p0.y+(mLow[k]*h)/3;
      const cx2=p1.x-h/3,cy2=p1.y-(mLow[k+1]*h)/3;
      d+=` C ${cx2.toFixed(2)} ${cy2.toFixed(2)}, ${cx1.toFixed(2)} ${cy1.toFixed(2)}, ${p0.x.toFixed(2)} ${p0.y.toFixed(2)}`;
    }
    return d+' Z';
  };
  window.buildLinearSmoothedForecastPoints=buildLinearSmoothedForecastPoints;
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
  let priceCurveLazySeq=0;
  const deferredPriceCurveBuilders=new Map();
  if(typeof document!=='undefined'&&typeof document.addEventListener==='function'&&!document._egPriceCurveLazyBound){
    document._egPriceCurveLazyBound=true;
    document.addEventListener('toggle',event=>{
      const det=event.target;
      if(!det||!det.open||!det.classList?.contains?.('eg-price-curve-item'))return;
      const pane=det.querySelector?.('[data-eg-pc-lazy]');
      if(!pane)return;
      const key=pane.getAttribute('data-eg-pc-lazy');
      pane.removeAttribute('data-eg-pc-lazy');
      const builder=deferredPriceCurveBuilders.get(key);
      if(typeof builder==='function'){
        deferredPriceCurveBuilders.delete(key);
        pane.innerHTML=builder();
      }
    },true);
  }
  window.renderGraphPriceCurve=(data,safe=esc)=>{
    const pc=data?.graph?.price_curves;if(!pc||!Array.isArray(pc.metrics)||!pc.metrics.length)return '';
    deferredPriceCurveBuilders.clear();
    const renderBatch=++priceCurveLazySeq;
    const ts=pc.timestamps||[],nowIdx=Number.isInteger(pc.now_index)?pc.now_index:4,nodes=Array.isArray(data?.nodes)?data.nodes:[];
    const nodeIdByKey=Object.fromEntries(nodes.map(n=>[n.node_key,n.id]));
    const W=1360,H=434,padL=86,padR=218,padT=38,padB=88,plotW=W-padL-padR,plotH=H-padT-padB;
    const xAt=i=>padL+(ts.length>1?(i/(ts.length-1))*plotW:plotW/2);
    const xs=ts.map((_,i)=>xAt(i));
    const stripSeriesCodePrefix=(code,name)=>{
      const c=String(code||'').trim();
      let n=String(name||'').trim();
      if(c){
        const escCode=c.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
        n=n.replace(new RegExp('^'+escCode+'(?:\\s*[·:：\\-—/|]\\s*|\\s+|$)','i'),'').trim();
        const baseMatch=c.match(/^([A-Za-z]+\d+)/);
        if(baseMatch){
          const escBase=baseMatch[1].replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
          n=n.replace(new RegExp('^'+escBase+'(?:上沿|下沿|基准|中枢|乐观|悲观|中性)?(?:\\s*[·:：\\-—/|]\\s*|\\s+|$)','i'),'').trim();
        }
      }
      n=n.replace(/\s*[（(]\s*\d+(?:\.\d+)?%\s*[)）]\s*$/,'').trim();
      return n;
    };
    const buildMetricPaneBody=(m,idx,meta)=>{
      const {allSeries,nowVal,peakExp,troughExp,endExp,topSeriesCode,bottomSeriesCode,peakG1,troughG3,chgPct,isBear,titleText}=meta;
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
        const upSmooth=buildLinearSmoothedForecastPoints(xs,upper,nowIdx,yAt).denseForePts;
        const lowSmooth=buildLinearSmoothedForecastPoints(xs,lower,nowIdx,yAt).denseForePts;
        const fanD=buildFanSvgPath(upSmooth,lowSmooth);
        if(fanD)fanPoly=`<path d="${fanD}" class="eg-pc-fan"/>`;
      }
      const band=Array.isArray(m.sell_band)&&m.sell_band.length===2?`<rect x="${xAt(nowIdx).toFixed(1)}" y="${yAt(m.sell_band[1]).toFixed(1)}" width="${(W-padR-xAt(nowIdx)).toFixed(1)}" height="${Math.max(2,yAt(m.sell_band[0])-yAt(m.sell_band[1])).toFixed(1)}" class="eg-pc-sell-band"/><text x="${(xAt(nowIdx)+8).toFixed(1)}" y="${(yAt(m.sell_band[1])+15).toFixed(1)}" class="eg-pc-band-txt">${safe(m.sell_band_label||'核心操作窗口')}</text>`:'';
      const showMsrpLine=Boolean(m.msrp&&(m.msrp_label||Math.abs(Number(m.msrp)-Number(nowVal))/Math.max(Math.abs(Number(nowVal)),1e-6)>0.015));
      const msrpY=showMsrpLine?yAt(m.msrp):null;
      const msrpLine=msrpY!==null?`<line x1="${padL}" y1="${msrpY.toFixed(1)}" x2="${W-padR}" y2="${msrpY.toFixed(1)}" class="eg-pc-msrp"/><text x="${padL+8}" y="${(msrpY-6).toFixed(1)}" class="eg-pc-msrp-txt">${safe(m.msrp_label||'基准锚点')}</text>`:'';
      const nowX=xAt(nowIdx);
      const nowBanner=`<line x1="${nowX.toFixed(1)}" y1="${padT-8}" x2="${nowX.toFixed(1)}" y2="${padT+plotH}" class="eg-pc-now-line"/><rect x="${(nowX-58).toFixed(1)}" y="6" width="116" height="20" rx="10" class="eg-pc-now-pill"/><text x="${nowX.toFixed(1)}" y="20" text-anchor="middle" class="eg-pc-now-txt">当前实盘分界点</text>`;
      const endSlots=(m.series||[]).concat(m.expected?[m.expected]:[]).map(s=>({s,y:yAt(s.values[s.values.length-1])})).sort((a,b)=>a.y-b.y);
      for(let i=1;i<endSlots.length;i++)if(endSlots[i].y-endSlots[i-1].y<16)endSlots[i].y=endSlots[i-1].y+16;
      const labelYByCode=Object.fromEntries(endSlots.map(e=>[e.s.code,e.y]));
      const renderLine=(s,isExp=false)=>{
        const rawValues=(s.values||[]).map(v=>Number(v));
        const histIdxEnd=Math.min(rawValues.length,nowIdx+1);
        const histPts=rawValues.slice(0,histIdxEnd).map((v,i)=>({x:xs[i],y:yAt(v),v,rawV:v,i}));
        const {denseForePts,stageForePts}=buildLinearSmoothedForecastPoints(xs,rawValues,nowIdx,yAt);
        const markerPts=histPts.slice(0,Math.max(0,nowIdx)).concat(stageForePts);
        const nid=s.node_key&&nodeIdByKey[s.node_key]?` data-focus-graph-node="${safe(nodeIdByKey[s.node_key])}"`:'';
        const last=stageForePts[stageForePts.length-1]||histPts[histPts.length-1],ly=labelYByCode[s.code]??last.y,clr=themeSeriesColor(s.color,isExp);
        const dots=markerPts.map(p=>`<circle cx="${p.x.toFixed(2)}" cy="${p.y.toFixed(2)}" r="${isExp?4.5:p.i===nowIdx?4.2:3.2}" style="fill:${clr}" class="eg-pc-dot"><title>${safe(s.name)} · ${safe(ts[p.i]?.label||'')}: ${safe(fmtPrice(p.rawV??p.v,m))}</title></circle>`).join('');
        return `<g class="eg-pc-series${isExp?' is-expected':''}" data-series-code="${safe(s.code)}"${nid}><path d="${naturalSplinePath(histPts)}" style="stroke:${clr}" class="eg-pc-path-hist${isExp?' is-exp':''}"/><path d="${buildSmoothSvgPath(denseForePts)}" style="stroke:${clr}" class="eg-pc-path-fore${isExp?' is-exp':''}"/>${dots}<text x="${(W-padR+10).toFixed(1)}" y="${(ly+4).toFixed(1)}" style="fill:${clr}" class="eg-pc-end-label${isExp?' is-exp':''}">${safe(s.code)} ${safe(fmtPrice(last.rawV??last.v,m))} (${safe(s.prob)})</text></g>`;
      };
      const paths=(m.series||[]).map(s=>renderLine(s,false)).join('')+(m.expected?renderLine(m.expected,true):'');
      const legendHtml=allSeries.map(s=>{const isExp=s===m.expected,clr=themeSeriesColor(s.color,isExp),cleanDesc=stripSeriesCodePrefix(s.code,s.name);return `<span class="eg-pc-legend-item${isExp?' is-exp':''}"><i style="background:${clr}"></i><b>${safe(s.code)}</b>${cleanDesc?`<span>${safe(cleanDesc)}</span>`:''}<em>(${safe(s.prob)})</em></span>`;}).join('');
      const kpi2Html=isBear?`<div class="eg-pc-kpi"><span>阶段期望探底低点</span><strong class="is-red">${safe(fmtPrice(troughExp,m))}</strong><small>情绪退潮/估值压缩下沿</small></div>`:`<div class="eg-pc-kpi"><span>短中期期望峰值</span><strong class="is-gold">${safe(fmtPrice(peakExp,m))}</strong><small>概率加权阶段高点</small></div>`;
      const kpi3Html=isBear?`<div class="eg-pc-kpi"><span>悲观情景极值下沿 (${safe(bottomSeriesCode)})</span><strong class="is-red">${safe(fmtPrice(troughG3,m))}</strong><small>流动性踩踏/业绩爆雷极限位</small></div>`:`<div class="eg-pc-kpi"><span>乐观情景上沿峰值 (${safe(topSeriesCode)})</span><strong class="is-red">${safe(fmtPrice(peakG1,m))}</strong><small>上行分支极值上限</small></div>`;
      return `<div class="eg-pc-kpi-row"><div class="eg-pc-kpi"><span>当前实盘基准 (${safe(ts[nowIdx]?.label||'2026-10-27')})</span><strong>${safe(fmtPrice(nowVal,m))}</strong><small>${safe(m.msrp_label||'基准锚点')} ${safe(fmtPrice(m.msrp||nowVal,m))}</small></div>${kpi2Html}${kpi3Html}<div class="eg-pc-kpi"><span>远期 (${safe(ts[ts.length-1]?.key||'1Y')}) 期望稳态价</span><strong class="${chgPct>=0?'is-emerald':'is-red'}">${safe(fmtPrice(endExp,m))} (${chgPct>=0?'+':''}${chgPct.toFixed(1)}%)</strong><small>${safe(m.sell_band_label||'多情景加权终局均值')}</small></div></div><div class="eg-pc-svg-wrap"><div class="eg-pc-chart-head"><div class="eg-pc-chart-title"><strong>${safe(titleText)}</strong><span>分阶段“时间-价格”预测曲线</span></div><div class="eg-pc-chart-legend">${legendHtml}</div></div><svg viewBox="0 0 ${W} ${H}" class="eg-pc-svg" role="img" aria-label="${safe(titleText)} 时间-价格预测曲线">${gridLines}${xAxis}${fanPoly}${band}${msrpLine}${nowBanner}${paths}</svg></div>`;
    };
    const items=pc.metrics.map((m,idx)=>{
      const allSeries=[...(m.series||[]),...(m.expected?[m.expected]:[])];
      const nowVal=m.expected?.values?.[nowIdx]??m.series?.[0]?.values?.[nowIdx]??0;
      const foreExp=m.expected?.values?.slice(nowIdx)||[nowVal];
      const peakExp=Math.max(...foreExp),troughExp=Math.min(...foreExp),endExp=m.expected?.values?.[ts.length-1]??nowVal;
      const topSeriesCode=m.series?.[0]?.code||'G1';
      const bottomSeriesCode=m.series?.[m.series.length-1]?.code||'G3';
      const peakG1=Math.max(...(m.series?.[0]?.values?.slice(nowIdx)||[nowVal]));
      const troughG3=Math.min(...(m.series?.[m.series.length-1]?.values?.slice(nowIdx)||[nowVal]));
      const chgPct=nowVal?((endExp-nowVal)/nowVal)*100:0;
      const isBear=chgPct<-1.5;
      const stageTag=m.stage_judgement||(chgPct>2?'分阶段看涨 · 中枢上移':isBear?'受制抽血/证伪 · 重心下移寻底':'存量博弈 · 箱体区间震荡');
      const stageCls=chgPct>2?'is-up':isBear?'is-down':'is-flat';
      const titleText=m.label||m.name||m.title||`预测标的 #${idx+1}`;
      const midStatHtml=isBear?`<span>期望探底 <b class="is-red">${safe(fmtPrice(troughExp,m))}</b></span>`:`<span>期望峰值 <b class="is-gold">${safe(fmtPrice(peakExp,m))}</b></span>`;
      const meta={allSeries,nowVal,peakExp,troughExp,endExp,topSeriesCode,bottomSeriesCode,peakG1,troughG3,chgPct,isBear,titleText};
      if(idx===0){
        const bodyHtml=buildMetricPaneBody(m,idx,meta);
        return `<details class="eg-price-curve-item" open data-price-metric-pane="${safe(m.id)}"><summary class="eg-price-curve-summary"><div class="eg-pcs-left"><span class="eg-pcs-index">#${idx+1}</span><span class="eg-pcs-title">${safe(titleText)}</span><span class="eg-pcs-stage ${stageCls}">${safe(stageTag)}</span></div><div class="eg-pcs-right"><span>当前实盘 <b>${safe(fmtPrice(nowVal,m))}</b></span>${midStatHtml}<span>远期目标 <b class="${chgPct>=0?'is-emerald':'is-red'}">${safe(fmtPrice(endExp,m))} (${chgPct>=0?'+':''}${chgPct.toFixed(1)}%)</b></span><em class="eg-pcs-toggle-hint">点击展开/收起价格趋势图</em></div></summary><div class="eg-price-pane">${bodyHtml}</div></details>`;
      }
      const lazyKey=`${renderBatch}:${idx}`;
      deferredPriceCurveBuilders.set(lazyKey,()=>buildMetricPaneBody(m,idx,meta));
      return `<details class="eg-price-curve-item" data-price-metric-pane="${safe(m.id)}"><summary class="eg-price-curve-summary"><div class="eg-pcs-left"><span class="eg-pcs-index">#${idx+1}</span><span class="eg-pcs-title">${safe(titleText)}</span><span class="eg-pcs-stage ${stageCls}">${safe(stageTag)}</span></div><div class="eg-pcs-right"><span>当前实盘 <b>${safe(fmtPrice(nowVal,m))}</b></span>${midStatHtml}<span>远期目标 <b class="${chgPct>=0?'is-emerald':'is-red'}">${safe(fmtPrice(endExp,m))} (${chgPct>=0?'+':''}${chgPct.toFixed(1)}%)</b></span><em class="eg-pcs-toggle-hint">点击展开/收起价格趋势图</em></div></summary><div class="eg-price-pane" data-eg-pc-lazy="${safe(lazyKey)}"></div></details>`;
    }).join('');
    const isLocalModified=Boolean(data?.graph?.local_cache_modified);
    const localNotes=String(data?.graph?.user_notes||'').trim();
    const cacheBadgeHtml=isLocalModified?`<div class="eg-local-cache-bar" style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:6px;padding:6px 10px;border-radius:7px;background:rgba(49,214,160,0.10);border:1px solid rgba(49,214,160,0.38);font-size:12px"><span class="eg-local-cache-badge" style="font-weight:700;color:var(--green,#31d6a0)">✎ 本地缓存已修订</span>${localNotes?`<span style="color:var(--text,#edf6f7)">${safe(localNotes)}</span>`:''}<button type="button" class="secondary-button" data-reset-event-forecast-cache="1" data-reset-graph-id="${safe(data?.graph?.id||'')}" style="margin-left:auto;padding:3px 10px;font-size:11.5px">恢复后端原始预测</button></div>`:'';
    return `<section class="eg-price-curve-panel"><div class="eg-pc-header"><div><span class="eg-pc-kicker">STAGE DIRECTION & TIME-PRICE FORECAST CURVES</span><h3>${safe(pc.title||'分阶段方向判断与“时间-价格”预测曲线')}</h3>${cacheBadgeHtml}</div></div><div class="eg-price-curve-accordion">${items}</div></section>`;
  };
  if(typeof document!=='undefined'&&typeof document.addEventListener==='function'&&!document._egCacheResetBound){
    document._egCacheResetBound=true;
    document.addEventListener('click',async event=>{
      const btn=event.target?.closest?.('[data-reset-event-forecast-cache]');
      if(!btn)return;
      const gid=Number(btn.getAttribute('data-reset-graph-id')||document.getElementById('graphSelect')?.value||0);
      if(!gid)return;
      btn.disabled=true;
      try{
        const r=await fetch(resolveUrl('/api/event-forecast/cache/reset'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({graph_id:gid})});
        if(!r.ok){const err=await r.json().catch(()=>({}));throw Error(err.error||'恢复失败');}
        if(typeof window!=='undefined'&&window.state?.eventGraphBundles){
          for(const k of Object.keys(window.state.eventGraphBundles)){if(k.endsWith(':'+gid))delete window.state.eventGraphBundles[k];}
        }
        const sel=document.getElementById('graphSelect');
        if(sel&&String(sel.value)===String(gid)&&typeof sel.onchange==='function')await sel.onchange({target:sel});
        else await window.renderGraphPage?.();
      }catch(err){
        const errEl=document.getElementById('eventPipelineError')||document.getElementById('simulationError');
        if(errEl)errEl.textContent=err.message;
        btn.disabled=false;
      }
    });
  }
  window.renderGraphStageChips=()=>'';
  window.renderGraphScenarioMatrix=()=>'';
})();
