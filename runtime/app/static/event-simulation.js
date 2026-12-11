/* Manual scenario runs; reading job progress never starts collection or inference. */
(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const isEn=()=>Boolean(window.RoofTopI18n?.isEn?.());
  const getStatuses=()=>isEn()?{QUEUED:'Queued',RUNNING:'Running',COMPLETED:'Completed',FAILED:'Failed',CANCELLED:'Stopped',INTERRUPTED:'Interrupted'}:{QUEUED:'排队中',RUNNING:'推演中',COMPLETED:'已完成',FAILED:'失败',CANCELLED:'已停止',INTERRUPTED:'服务重启中断'};
  const getStances=()=>isEn()?{bullish:'Bullish',bearish:'Bearish',neutral:'Neutral',conditional:'Conditional'}:{bullish:'看多',bearish:'看空',neutral:'中性',conditional:'取决于条件'};
  const getDirections=()=>isEn()?{up:'Up',down:'Down',flat:'Flat'}:{up:'上涨',down:'下跌',flat:'横盘'};
  let timer,showingRoleTopology=false;
  async function api(path='',body){
    const lang=window.RoofTopI18n?.getLang?.()||'zh';
    let url='/api/event-simulation'+path;
    if(!body){url+=(url.includes('?')?'&':'?')+'lang='+encodeURIComponent(lang);}
    const r=await fetch(url,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,lang})}:{});
    const v=await r.json();if(!r.ok)throw Error(v.error||'请求失败');return v;
  }
  function request(){return {graph_id:Number(document.getElementById('graphSelect').value),rounds:Number(document.getElementById('simulationRounds').value),scenario:document.getElementById('simulationScenario').value};}
  const error=message=>{const e=document.getElementById('simulationError');if(e)e.textContent=message;};
  function splitColonOutsideBrackets(text){
    let depthParen=0,depthBook=0;
    for(let i=0;i<text.length;i++){
      const ch=text[i];
      if(ch==='（'||ch==='(')depthParen++;
      else if(ch==='）'||ch===')')depthParen=Math.max(0,depthParen-1);
      else if(ch==='《')depthBook++;
      else if(ch==='》')depthBook=Math.max(0,depthBook-1);
      else if((ch==='：'||ch===':')&&depthParen===0&&depthBook===0){
        return [text.slice(0,i).trim(),text.slice(i+1).trim()];
      }
    }
    return ['',text.trim()];
  }
  function parseReportConclusions(report){
    if(!report)return {targetMeta:'',leadText:'',points:[]};
    let raw=String(report.summary||'').trim();
    // Strip internal bracketed prefixes such as 【银行ETF · 土豆看财报Skill 11角色两轮博弈终审裁决】
    raw=raw.replace(/^【[^】]*】\s*/,'').trim();
    const sections=Array.isArray(report.sections)?report.sections:[];
    const firstNumMatch=raw.match(/(?:^|[：:\s])1\.\s+/);
    if(firstNumMatch){
      const splitIdx=firstNumMatch.index+(firstNumMatch[0].startsWith('1.')?0:1);
      let prefix=raw.slice(0,splitIdx).replace(/[：:]\s*$/,'').trim();
      prefix=prefix.replace(/^针对\s*/,'').trim();
      const bodyPart=raw.slice(splitIdx).trim();
      const itemRegex=/(?:^|\s+)(\d+)\.\s*([\s\S]*?)(?=(?:\s+\d+\.\s+)|$)/g;
      const points=[];
      let m;
      while((m=itemRegex.exec(bodyPart))!==null){
        const num=Number(m[1]);
        const content=m[2].trim();
        let [head,detail]=splitColonOutsideBrackets(content);
        if(!detail){detail=content;head=`要点 ${num}`;}
        // Clean overly verbose parenthetical policy lists in the sub-card title
        let subMeta='';
        const parenMatch=head.match(/^([^（(]{2,18})[（(](.{12,})[）)]$/);
        if(parenMatch){
          head=parenMatch[1].trim();
          subMeta=parenMatch[2].trim();
        }
        const secIdx=num<=2?0:1;
        const traceIds=sections[secIdx]?.trace_ids||[];
        points.push({num,title:head,subMeta,text:detail,trace_ids:traceIds});
      }
      if(points.length){
        return {targetMeta:prefix,leadText:'',points};
      }
    }
    const fallbackPoints=sections.map((s,idx)=>({
      num:idx+1,
      title:String(s.title||`要点 ${idx+1}`).replace(/^[一二三四五六七八九十]+、\s*/,'').trim(),
      subMeta:'',
      text:String(s.text||'').trim(),
      trace_ids:s.trace_ids||[]
    }));
    return {targetMeta:'',leadText:raw,points:fallbackPoints};
  }
  function buildSimulationGraph(run){
    const stances=getStances(),directions=getDirections();
    const nodes=[],edges=[];
    for(const s of (run.seed?.sources||[])){
      nodes.push({id:'sim-src-'+s.id,node_type:'source',label:s.title,fact_opinion:'事实',source_url:s.source_url,observed_at:s.published_at||s.captured_at,content:s.excerpt,properties_json:JSON.stringify(s)});
    }
    for(const t of (run.turns||[])){
      const stance=stances[t.output?.stance]||t.output?.stance||'';
      nodes.push({id:'sim-turn-'+t.turn_id,node_type:t.round===1?'factor':'hypothesis',label:`R${t.round} ${t.role_name}（${stance}）`,fact_opinion:'假设',observed_at:t.created_at,content:`动作：${t.output?.action||''}\n依据：${t.output?.rationale||''}\n失效条件：${t.output?.invalidation||''}`,properties_json:JSON.stringify(t.output||{})});
      for(const sid of (t.output?.source_ids||[]))edges.push({from_node_id:'sim-src-'+sid,to_node_id:'sim-turn-'+t.turn_id,relation_type:'引用资料'});
      for(const rid of (t.output?.responds_to||[]))edges.push({from_node_id:'sim-turn-'+rid,to_node_id:'sim-turn-'+t.turn_id,relation_type:'博弈回应'});
    }
    if(run.report){
      const parsed=parseReportConclusions(run.report);
      const secList=parsed.points.length?parsed.points:(run.report.sections||[]);
      for(const [idx,sec] of secList.entries()){
        const secId='sim-sec-'+(idx+1);
        nodes.push({id:secId,node_type:'report_section',label:`结论 ${idx+1} · ${sec.title}`,fact_opinion:'假设',observed_at:run.finished_at||run.created_at,content:sec.text,properties_json:JSON.stringify(sec)});
        for(const tid of (sec.trace_ids||[]))edges.push({from_node_id:'sim-turn-'+tid,to_node_id:secId,relation_type:'汇总推演'});
      }
      const labels=new Map((run.seed?.forecast_targets||[]).map(t=>[t.symbol,t.name]));
      for(const [idx,f] of (run.report.forecasts||[]).entries()){
        const fid='sim-fc-'+(idx+1);
        nodes.push({id:fid,node_type:'prediction',label:`${labels.get(f.symbol)||f.symbol} · ${directions[f.direction]||f.direction}`,fact_opinion:'假设',observed_at:f.date,content:`目标日期：${f.date}；方向判断：${directions[f.direction]||f.direction}`,properties_json:JSON.stringify(f)});
        if(secList.length)edges.push({from_node_id:'sim-sec-1',to_node_id:fid,relation_type:'方向预测'});
      }
    }
    return {graph:{title:`${run.seed?.title||'事件图'} · 11角色博弈拓扑图`,mode:'current_conditional_forecast',scenario_count:(run.report?.sections?.length||0)+(run.report?.forecasts?.length||0),forecast_as_of:run.seed?.frozen_at||run.created_at},nodes,edges};
  }
  async function show(id){
    clearTimeout(timer);
    const statuses=getStatuses(),stances=getStances();
    try{
      const run=await api('?id='+encodeURIComponent(id)),box=document.getElementById('simulationResult');if(!box)return;
      const active=['RUNNING','QUEUED'].includes(run.status),report=run.report;
      const historySelect=document.getElementById('simulationHistory'),option=[...(historySelect?.options||[])].find(o=>o.value===run.id);
      if(option)option.textContent=new Date(run.created_at).toLocaleString('zh-CN')+' · '+(run.seed?.title||('图 #'+run.graph_id))+' · '+(statuses[run.status]||run.status);
      const runBtn=document.getElementById('simulationRun');if(runBtn)runBtn.disabled=active;
      const parsed=parseReportConclusions(report);
      const projBtnText=showingRoleTopology?'在画布展示事件预测图':'在画布展示角色博弈拓扑';
      box.innerHTML=`<div class="simulation-status"><strong>多角色情景推演 · ${esc(statuses[run.status]||run.status)}</strong><span>已完成 ${run.completed_calls}/${run.request.rounds*11+1} 次角色与汇总响应</span>${run.turns.length?`<button id="simulationProjectGraph" class="secondary-button${showingRoleTopology?' is-active-topology':''}">${projBtnText}</button>`:''}${active?'<button id="simulationCancel" class="secondary-button">停止后续调用</button>':''}</div>
        ${run.error?`<p role="alert">${esc(run.error)}</p>`:''}
        ${report?`<section class="simulation-report">
          <div class="simulation-summary-card">
            <div class="sim-summary-head">
              <strong>多角色博弈核心结论</strong>
              ${parsed.targetMeta?`<span class="sim-summary-target">${esc(parsed.targetMeta)}</span>`:''}
            </div>
            ${parsed.leadText?`<p class="sim-summary-lead">${esc(parsed.leadText)}</p>`:''}
            ${parsed.points.length?`<div class="sim-nested-points-grid">${parsed.points.map(p=>`<article class="sim-nested-point-card">
              <header class="sim-point-head">
                <span class="sim-point-index">${String(p.num).padStart(2,'0')}</span>
                <h5>${esc(p.title)}</h5>
              </header>
              ${p.subMeta?`<p class="sim-point-submeta">${esc(p.subMeta)}</p>`:''}
              <p class="sim-point-body">${esc(p.text)}</p>
              ${p.trace_ids?.length?`<p class="simulation-refs">关联角色交锋：${p.trace_ids.map(x=>`<a href="#sim-${esc(x)}">${esc(x)}</a>`).join(' · ')}</p>`:''}
            </article>`).join('')}</div>`:''}
          </div>
        </section>`:''}
        <details class="sim-turns-details"><summary>角色发言（${run.turns.length} · 默认收起，点击展开）</summary><div class="simulation-turns">${run.turns.map(t=>`<article id="sim-${esc(t.turn_id)}"><h4><span>第 ${t.round} 轮 · ${esc(t.role_name)}</span><span class="sim-stance-badge sim-stance-${esc(t.output.stance||'neutral')}">${esc(stances[t.output.stance])}</span></h4><p><strong>（博弈动作）</strong>${esc(t.output.action)}</p><p><strong>（核心逻辑）</strong>${esc(t.output.rationale)}</p><p class="sim-turn-inv"><strong>改变判断的条件：</strong>${esc(t.output.invalidation)}</p>${t.output.responds_to?.length?`<p class="simulation-refs">回应：${t.output.responds_to.map(x=>`<a href="#sim-${esc(x)}">${esc(x)}</a>`).join('、')}</p>`:''}</article>`).join('')}</div></details>`;
      if(active){document.getElementById('simulationCancel').onclick=async()=>{await api('/cancel',{id});show(id);};timer=setTimeout(()=>show(id),5000);}
      const projBtn=document.getElementById('simulationProjectGraph');
      if(projBtn)projBtn.onclick=()=>{
        if(!showingRoleTopology){
          showingRoleTopology=true;
          window.renderCustomEventGraph?.(buildSimulationGraph(run));
          projBtn.textContent='在画布展示事件预测图';
          projBtn.classList.add('is-active-topology');
        }else{
          showingRoleTopology=false;
          window.restoreOriginalEventGraph?.();
          projBtn.textContent='在画布展示角色博弈拓扑';
          projBtn.classList.remove('is-active-topology');
        }
        document.getElementById('graphCanvas')?.scrollIntoView({behavior:'smooth'});
      };
      if(['FAILED','INTERRUPTED'].includes(run.status)&&run.turns.length===run.request.rounds*11){
        box.insertAdjacentHTML('afterbegin','<button id="simulationReportRetry" class="secondary-button">重新生成报告（保留角色发言）</button>');
        document.getElementById('simulationReportRetry').onclick=async e=>{e.target.disabled=true;try{await api('/report',{id});await show(id);}catch(x){error(x.message);e.target.disabled=false;}};
      }
      box.querySelectorAll('.simulation-turns article').forEach((article,i)=>{const gaps=run.turns[i].output.evidence_gaps||[];if(gaps.length)article.insertAdjacentHTML('beforeend',`<p class="sim-turn-gaps">待补数据：${gaps.map(esc).join('；')}</p>`);});
      box.querySelectorAll('a[href^="#sim-R"]').forEach(a=>{const turn=run.turns.find(t=>'#sim-'+t.turn_id===a.getAttribute('href'));if(turn)a.textContent=`第 ${turn.round} 轮 · ${turn.role_name}`;});
      box.querySelectorAll('a[href^="#sim-"]').forEach(a=>{a.onclick=()=>{const target=document.getElementById(a.getAttribute('href').slice(1));let parent=target?.parentElement;while(parent&&parent!==box){if(parent.tagName==='DETAILS')parent.open=true;parent=parent.parentElement;}};});
    }catch(e){error(e.message);}
  }
  let cachedRuns=[];
  async function history(){const statuses=getStatuses();const data=await api();cachedRuns=data.runs||[];const select=document.getElementById('simulationHistory');if(!select)return;select.innerHTML='<option value="">切换多角色推演记录</option>'+cachedRuns.map(r=>`<option value="${esc(r.id)}">${esc(new Date(r.created_at).toLocaleString('zh-CN'))} · ${esc(r.graph_title||('图 #'+r.graph_id))} · ${esc(statuses[r.status])}</option>`).join('');return data;}
  async function syncRunForGraph(explicitId){
    showingRoleTopology=false;
    const gid=Number(explicitId||document.getElementById('graphSelect')?.value||0);
    const match=cachedRuns.find(r=>Number(r.graph_id)===gid&&r.status==='COMPLETED')||cachedRuns.find(r=>Number(r.graph_id)===gid)||cachedRuns.find(r=>r.status==='COMPLETED');
    const select=document.getElementById('simulationHistory');
    if(match&&select){select.value=match.id;await show(match.id);}
  }
  window.syncEventSimulationGraph=syncRunForGraph;
  window.mountEventSimulation=async()=>{
    clearTimeout(timer);
    const host=document.getElementById('graphSimulationBox')||document.getElementById('graphsView');if(!host)return;
    host.innerHTML=`<div class="simulation-unified-box"><div class="simulation-unified-head"><div class="sim-head-left"><h3>多角色情景推演</h3><details class="sim-roles-dropdown"><summary>查看 11 个博弈角色设定</summary><div id="simulationRoles" class="simulation-roles"></div></details></div><div class="sim-head-right"><select id="simulationHistory" aria-label="历史推演"></select><details class="sim-custom-launcher"><summary class="secondary-button">＋ 新建自定义情景推演</summary><div class="sim-custom-form"><label for="simulationScenario">自定义情景或政策冲击假设</label><textarea id="simulationScenario" rows="2" maxlength="800" placeholder="输入新的宏观、地缘或行业冲击假设，触发11角色多轮推演…"></textarea><div class="sync-toolbar"><label>轮数 <select id="simulationRounds"><option>1</option><option selected>2</option><option>3</option><option>4</option></select></label><button id="simulationPreview" class="secondary-button">查看调用上限</button><button id="simulationRun" class="primary-button">运行推演</button><span id="simulationRouteNote">按工作流配置模型执行</span></div><p id="simulationEstimate"></p></div></details></div></div><p id="simulationError" role="alert"></p><div id="simulationResult" aria-live="polite"></div></div>`;
    try{const data=await history();document.getElementById('simulationRoles').innerHTML=data.roles.map(r=>`<span title="${esc(r.objective)}"><strong>${esc(r.name)}</strong>：${esc(r.objective)}</span>`).join('');if(data.route_summary){const rn=document.getElementById('simulationRouteNote');if(rn)rn.textContent=data.route_summary;}if(!data.routed&&!data.budget.available)error(data.budget.unavailable_reason);await syncRunForGraph();}catch(e){error(e.message);}
    document.getElementById('simulationHistory').onchange=e=>{if(e.target.value)show(e.target.value);};
    document.getElementById('simulationPreview').onclick=async()=>{try{const p=await api('/preview',request());document.getElementById('simulationEstimate').textContent=`预计 ${p.calls} 次角色与汇总响应 · `+(p.routed?'使用设置中的模型路由':`保守费用上限 ¥${p.max_cost_cny}`);error('');}catch(e){error(e.message);}};
    document.getElementById('simulationRun').onclick=async e=>{e.target.disabled=true;try{const run=await api('/run',request());error('');await history();await show(run.id);}catch(x){error(x.message);e.target.disabled=false;}};
  };
})();
