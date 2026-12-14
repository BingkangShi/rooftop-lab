/* Local viewport and node layout only; graph facts and relationships stay unchanged. */
(() => {
  'use strict';
  const WIDTH=800,HEIGHT=560,RADIUS=11,MIN_SCALE=.1,MAX_SCALE=6;
  const COLORS=['#3b82f6','#f59e0b','#8b5cf6','#10b981','#0ea5e9','#ec4899','#14b8a6','#6366f1','#f97316','#64748b'];
  const TYPE_COLORS={
    source:'#94a3b8',SOURCE:'#94a3b8',
    claim:'#64748b',
    event:'#3b82f6',EVENT:'#3b82f6',
    war_iran:'#ef4444',
    war_yemen:'#f97316',
    war_ru_ua:'#06b6d4',
    war_outcome:'#ef4444',
    factor:'#eab308',
    hypothesis:'#8b5cf6',
    prediction:'#10b981',FORECAST:'#10b981',forecast:'#10b981',
    role_turn:'#ec4899',
    report_section:'#14b8a6',
    TOPIC:'#6366f1'
  };
  const TYPE_LABELS={
    source:'信息源（新闻/研报/视频）',SOURCE:'信息源（新闻/研报/视频）',
    claim:'原文证据摘录',
    event:'演进阶段 / 事件',EVENT:'核心事件',
    war_iran:'维度一·红色分支结局',
    war_yemen:'维度二·橙色分支结局',
    war_ru_ua:'维度三·青蓝分支结局',
    war_outcome:'分支推演结局',
    factor:'核心驱动因子',
    hypothesis:'条件组合触发分支',
    prediction:'多维组合终局与预测',FORECAST:'情绪预测基线',forecast:'分阶段预测',
    role_turn:'角色博弈发言',
    report_section:'推演汇总章节',
    TOPIC:'研究主题'
  };
  const TYPE_LABELS_EN={
    source:'Source (News/Report/Video)',SOURCE:'Source (News/Report/Video)',
    claim:'Original Evidence Excerpt',
    event:'Stage / Event',EVENT:'Core Event',
    war_iran:'Dim 1 · Red Branch Outcome',
    war_yemen:'Dim 2 · Orange Branch Outcome',
    war_ru_ua:'Dim 3 · Cyan Branch Outcome',
    war_outcome:'Branch Scenario Outcome',
    factor:'Core Driving Factor',
    hypothesis:'Conditional Trigger Branch',
    prediction:'Multi-Dim Finale & Forecast',FORECAST:'Sentiment Forecast Baseline',forecast:'Phased Forecast',
    role_turn:'Role Simulation Turn',
    report_section:'Simulation Summary Section',
    TOPIC:'Research Topic'
  };
  const TIER_MAP={
    source:0,SOURCE:0,
    claim:1,TOPIC:1,
    event:2,EVENT:2,
    war_iran:3,war_ru_ua:3,war_outcome:3,
    war_yemen:4,
    factor:5,role_turn:5,
    hypothesis:6,report_section:6,
    prediction:7,FORECAST:7,forecast:7
  };
  const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clamp=value=>Math.max(MIN_SCALE,Math.min(MAX_SCALE,value));
  let cleanup=null,sequence=0;

  function nodeStageTier(n){
    if(n&&n.properties_json){
      try{
        const p=JSON.parse(n.properties_json);
        if(Number.isFinite(Number(p?.stage_order)))return Number(p.stage_order);
      }catch{}
    }
    return TIER_MAP[n?.node_type];
  }

  function layout(nodes,edges){
    const positions=new Map(),degree=new Map(nodes.map(n=>[String(n.id),0]));
    for(const edge of edges)for(const id of [edge.from_node_id,edge.to_node_id])if(degree.has(String(id)))degree.set(String(id),degree.get(String(id))+1);
    const hub=[...nodes].sort((a,b)=>degree.get(String(b.id))-degree.get(String(a.id)))[0];
    const centered=hub&&degree.get(String(hub.id))>=Math.max(3,nodes.length/3);

    // Causal multi-stage flow layout supporting unlimited stages, sources, and outcomes
    const distinctTiers=new Set(nodes.map(nodeStageTier).filter(v=>v!==undefined));
    if(!centered&&nodes.length>1&&distinctTiers.size>=2){
      const rawGroups=new Map();
      for(const n of nodes){
        const t=nodeStageTier(n)??3;
        if(!rawGroups.has(t))rawGroups.set(t,[]);
        rawGroups.get(t).push(n);
      }
      const columns=[];
      for(const t of [...rawGroups.keys()].sort((a,b)=>a-b)){
        const list=rawGroups.get(t);
        const maxPerCol=list.length>28?Math.ceil(list.length/Math.ceil(list.length/24)):28;
        for(let i=0;i<list.length;i+=maxPerCol)columns.push(list.slice(i,i+maxPerCol));
      }
      const colCount=columns.length;
      const maxRows=Math.max(1,...columns.map(c=>c.length));
      const spanW=Math.min(6400,Math.max(WIDTH-184,(colCount-1)*210));
      const spanH=Math.min(4400,Math.max(HEIGHT-116,(maxRows-1)*54));
      const leftPad=(WIDTH-spanW)/2,rightPad=leftPad+spanW;
      const topPad=(HEIGHT-spanH)/2,bottomPad=topPad+spanH;
      const colX=i=>colCount===1?WIDTH/2:leftPad+i*(rightPad-leftPad)/(colCount-1);
      const seedStr=nodes.map(n=>`${n.node_key||n.id}:${n.label||''}`).join('|');
      let seed=0;for(let i=0;i<seedStr.length;i++)seed=((seed<<5)-seed+seedStr.charCodeAt(i))|0;
      const absSeed=Math.abs(seed);
      const colPadY=cIdx=>{
        const m=((absSeed+(cIdx+1)*37)%5)-2; // -2..+2
        return m*11;
      };
      const colArc=(ratio,cIdx,len)=>{
        if(len<=2)return 0;
        const sign=((absSeed>>cIdx)&1)?1:-1;
        const amp=18+((absSeed+cIdx*13)%16);
        return Math.sin(ratio*Math.PI)*amp*sign;
      };

      // Initial placement per column
      columns.forEach((col,cIdx)=>{
        const xBase=colX(cIdx),yShift=colPadY(cIdx);
        col.forEach((n,rIdx)=>{
          const ratio=col.length===1?0.5:rIdx/(col.length-1);
          const y=topPad+ratio*(bottomPad-topPad)+yShift*(0.5-Math.abs(ratio-0.5));
          const arcX=colArc(ratio,cIdx,col.length);
          positions.set(String(n.id),{x:xBase+arcX,y});
        });
      });

      // Barycenter ordering pass to minimize edge crossings across causal layers
      const adj=new Map(nodes.map(n=>[String(n.id),[]]));
      for(const e of edges){
        const u=String(e.from_node_id),v=String(e.to_node_id);
        if(adj.has(u)&&adj.has(v)&&u!==v){adj.get(u).push(v);adj.get(v).push(u);}
      }
      for(let pass=0;pass<4;pass++){
        columns.forEach((col,cIdx)=>{
          if(col.length<=1)return;
          const scored=col.map((n,idx)=>{
            const nbrs=adj.get(String(n.id))||[];
            const avgY=nbrs.length?nbrs.reduce((s,id)=>s+(positions.get(id)?.y??HEIGHT/2),0)/nbrs.length:positions.get(String(n.id)).y;
            return {n,score:avgY+idx*0.01};
          }).sort((a,b)=>a.score-b.score);
          const xBase=colX(cIdx),yShift=colPadY(cIdx);
          scored.forEach((item,rIdx)=>{
            const ratio=rIdx/(scored.length-1);
            const y=topPad+ratio*(bottomPad-topPad)+yShift*(0.5-Math.abs(ratio-0.5));
            const arcX=colArc(ratio,cIdx,scored.length);
            positions.set(String(item.n.id),{x:xBase+arcX,y});
          });
        });
      }
      return positions;
    }

    const ring=centered?nodes.filter(n=>n!==hub):nodes;
    if(centered)positions.set(String(hub.id),{x:WIDTH/2,y:HEIGHT/2});
    const radius=ring.length===1&&!centered?0:Math.max(170,ring.length*128/(2*Math.PI));
    ring.forEach((node,i)=>{const angle=-Math.PI/2+i*2*Math.PI/ring.length;positions.set(String(node.id),{x:WIDTH/2+radius*Math.cos(angle),y:HEIGHT/2+radius*Math.sin(angle)});});
    // Settle a spring/repulsion layout before painting so labels do not jitter.
    const ids=nodes.map(n=>String(n.id));
    const maxSteps=nodes.length>50?60:160,coolDenom=maxSteps+10;
    for(let step=0;step<maxSteps;step++){
      const forces=new Map(ids.map(id=>[id,{x:0,y:0}]));
      for(let i=0;i<ids.length;i++)for(let j=i+1;j<ids.length;j++){
        const a=positions.get(ids[i]),b=positions.get(ids[j]);let dx=a.x-b.x,dy=a.y-b.y,d=Math.max(1,Math.hypot(dx,dy));
        if(d===1){dx=i%2?1:-1;dy=1;}
        const push=4000/(d*d)+Math.max(0,125-d)*.08;
        for(const [id,s] of [[ids[i],1],[ids[j],-1]]){forces.get(id).x+=dx/d*push*s;forces.get(id).y+=dy/d*push*s;}
      }
      for(const e of edges){const a=positions.get(String(e.from_node_id)),b=positions.get(String(e.to_node_id));if(!a||!b||a===b)continue;
        const dx=b.x-a.x,dy=b.y-a.y,d=Math.max(1,Math.hypot(dx,dy)),pull=(d-180)*.018;
        forces.get(String(e.from_node_id)).x+=dx/d*pull;forces.get(String(e.from_node_id)).y+=dy/d*pull;
        forces.get(String(e.to_node_id)).x-=dx/d*pull;forces.get(String(e.to_node_id)).y-=dy/d*pull;
      }
      for(const id of ids){const p=positions.get(id),f=forces.get(id),cool=1-step/coolDenom;p.x+=Math.max(-8,Math.min(8,f.x+(WIDTH/2-p.x)*.001))*cool;p.y+=Math.max(-8,Math.min(8,f.y+(HEIGHT/2-p.y)*.001))*cool;}
    }
    return positions;
  }

  const intersects=(a,b)=>a.x<b.x+b.w+5&&a.x+a.w+5>b.x&&a.y<b.y+b.h+5&&a.y+a.h+5>b.y;
  function measureLabelWidth(text){
    let w=0;
    for(let i=0;i<text.length;i++)w+=text.charCodeAt(i)<=0xff?6.8:12.5;
    return w;
  }
  function labelPlacements(nodes,routes,positions){
    const CELL=64,grid=new Map(),nodeLabels=[],edgeLabels=[];
    const insertBox=box=>{
      const gx0=Math.floor((box.x-5)/CELL),gx1=Math.floor((box.x+box.w+5)/CELL);
      const gy0=Math.floor((box.y-5)/CELL),gy1=Math.floor((box.y+box.h+5)/CELL);
      for(let gx=gx0;gx<=gx1;gx++)for(let gy=gy0;gy<=gy1;gy++){
        const k=gx+':'+gy;let bucket=grid.get(k);if(!bucket){bucket=[];grid.set(k,bucket);}bucket.push(box);
      }
    };
    const collides=box=>{
      const gx0=Math.floor((box.x-5)/CELL),gx1=Math.floor((box.x+box.w+5)/CELL);
      const gy0=Math.floor((box.y-5)/CELL),gy1=Math.floor((box.y+box.h+5)/CELL);
      for(let gx=gx0;gx<=gx1;gx++)for(let gy=gy0;gy<=gy1;gy++){
        const bucket=grid.get(gx+':'+gy);if(!bucket)continue;
        for(let i=0;i<bucket.length;i++)if(intersects(box,bucket[i]))return true;
      }
      return false;
    };
    for(const p of positions.values())insertBox({x:p.x-15,y:p.y-15,w:30,h:30});
    const place=(candidates,w,h)=>{for(const p of candidates){const box={x:p.x,y:p.y,w,h};if(!collides(box)){insertBox(box);return box;}}return null;};
    for(const node of nodes){
      const p=positions.get(String(node.id)),raw=String(node.label||''),text=node._shortLabel||(node._shortLabel=raw.slice(0,18)+(raw.length>18?'…':'')),w=node._shortLabelW||(node._shortLabelW=measureLabelWidth(text));
      const candidates=[];for(const gap of [14,28,42,56,70])candidates.push({x:p.x+16,y:p.y-gap/2},{x:p.x-w-16,y:p.y-gap/2},{x:p.x-w/2,y:p.y+gap},{x:p.x-w/2,y:p.y-gap-16});
      nodeLabels.push({text,box:place(candidates,w,19)});
    }
    const skipDenseEdgeLabels=routes.length>60;
    for(const r of routes){
      const text=String(r.edge.relation_type||'').slice(0,10);
      if(skipDenseEdgeLabels){edgeLabels.push({text,box:null});continue;}
      const a=positions.get(r.from),b=positions.get(r.to),shape=edgeGeometry(a,b,r.bend,r.loop),w=Math.max(24,[...text].length*12);
      const candidates=[];for(const dy of [0,-20,20,-40,40])for(const dx of [0,-40,40])candidates.push({x:shape.label.x-w/2+dx,y:shape.label.y-8+dy});
      edgeLabels.push({text,box:place(candidates,w,18)});
    }
    return {nodeLabels,edgeLabels};
  }

  function content(item){
    let props={};try{props=JSON.parse(item.properties_json||'{}');}catch{}
    return item.content||item.summary||props.summary||props.fact||props.body||props.target||item.fact_opinion||'';
  }

  function fitView(positions){
    if(!positions.size)return {x:0,y:0,scale:1};
    const points=[...positions.values()],xs=points.map(p=>p.x),ys=points.map(p=>p.y);
    const left=Math.min(...xs)-95,right=Math.max(...xs)+95,top=Math.min(...ys)-70,bottom=Math.max(...ys)+80;
    const scale=Math.min(1,clamp(Math.min(WIDTH/(right-left),HEIGHT/(bottom-top))));
    return {scale,x:WIDTH/2-(left+right)/2*scale,y:HEIGHT/2-(top+bottom)/2*scale};
  }

  function zoomAt(view,anchor,factor){
    const scale=clamp(view.scale*factor),ratio=scale/view.scale;
    return {scale,x:anchor.x-(anchor.x-view.x)*ratio,y:anchor.y-(anchor.y-view.y)*ratio};
  }

  function edgeGeometry(a,b,bend=0,loop=0){
    const dx=b.x-a.x,dy=b.y-a.y,length=Math.hypot(dx,dy),gap=RADIUS+5;
    if(length<1){
      const spread=65+loop*22,start={x:a.x+gap*.7,y:a.y-gap*.7},end={x:a.x-gap*.7,y:a.y-gap*.7};
      return {d:`M ${start.x} ${start.y} C ${a.x+spread} ${a.y-spread-60} ${a.x-spread} ${a.y-spread-60} ${end.x} ${end.y}`,label:{x:a.x,y:a.y-spread-42},start,end};
    }
    const effectiveBend=bend===0&&length>=40?Math.min(44,Math.max(22,length*0.18)):bend;
    const control={x:(a.x+b.x)/2-dy/length*effectiveBend,y:(a.y+b.y)/2+dx/length*effectiveBend};
    const startLength=Math.hypot(control.x-a.x,control.y-a.y),endLength=Math.hypot(b.x-control.x,b.y-control.y);
    const startGap=Math.min(gap,startLength*.8),endGap=Math.min(gap,endLength*.8);
    const start={x:a.x+(control.x-a.x)/startLength*startGap,y:a.y+(control.y-a.y)/startLength*startGap};
    const end={x:b.x-(b.x-control.x)/endLength*endGap,y:b.y-(b.y-control.y)/endLength*endGap};
    return {d:`M ${start.x} ${start.y} Q ${control.x} ${control.y} ${end.x} ${end.y}`,
      label:{x:(start.x+2*control.x+end.x)/4,y:(start.y+2*control.y+end.y)/4-7},start,end};
  }

  function edgeRoutes(edges,positions){
    const groups=new Map();
    for(const edge of edges){
      const from=String(edge.from_node_id),to=String(edge.to_node_id);if(!positions.has(from)||!positions.has(to))continue;
      const key=JSON.stringify([from,to]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push({edge,from,to});
    }
    const routes=[];
    let idx=0;
    for(const group of groups.values())group.forEach((route,i)=>{
      const reverse=route.from!==route.to&&groups.has(JSON.stringify([route.to,route.from]));
      let bend;
      if(reverse){
        bend=38+i*40;
      }else if(group.length>1){
        bend=(i-(group.length-1)/2)*48||38;
      }else{
        const a=positions.get(route.from),b=positions.get(route.to);
        const dx=(b?.x??0)-(a?.x??0),dy=(b?.y??0)-(a?.y??0),dist=Math.hypot(dx,dy);
        const sign=Math.abs(dy)>24?(dy>0?1:-1):(idx%2===0?1:-1);
        const mag=Math.min(62,Math.max(30,dist*0.21));
        bend=sign*mag;
        idx++;
      }
      routes.push({...route,bend,loop:i});
    });
    return routes;
  }

  function mount(host,data,onSelect){
    cleanup?.();
    const nodes=data.nodes||[],edges=data.edges||[],positions=layout(nodes,edges),routes=edgeRoutes(edges,positions);
    if(!nodes.length){host.innerHTML='<div class="empty-state">该事件图暂无节点</div>';return;}
    const marker=`event-arrow-${++sequence}`;
    const types=[...new Set(nodes.map(n=>n.node_type||'Entity'))],tl=data.graph?.theater_labels||{},gTitle=data.graph?.title||'';
    const activeLabels=(typeof window!=='undefined'&&window.RoofTopI18n?.isEn?.())?TYPE_LABELS_EN:TYPE_LABELS;
    const color=n=>TYPE_COLORS[n.node_type]||COLORS[types.indexOf(n.node_type||'Entity')%COLORS.length];
    host.innerHTML=`<div class="graph-controls"><div class="graph-zoom-buttons"><button type="button" data-graph-zoom="out" aria-label="缩小事件图">−</button><output aria-label="事件图缩放比例"></output><button type="button" data-graph-zoom="in" aria-label="放大事件图">＋</button><button type="button" data-graph-zoom="fit">适应窗口</button></div>${gTitle?`<strong class="graph-active-title" title="${escape(gTitle)}">${escape(gTitle)}</strong>`:''}<label><input type="checkbox" class="graph-label-toggle" checked>显示传导关系</label><span>滚轮缩放 · 拖拽画布或节点 · 点击节点查看详情</span></div><svg class="event-graph-svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" tabindex="0" aria-label="可拖动缩放的有向事件图"><defs><marker id="${marker}" markerWidth="13" markerHeight="13" refX="10.2" refY="6.5" orient="auto" markerUnits="userSpaceOnUse" viewBox="0 0 13 13"><path class="graph-arrow" d="M 1 2 L 11.4 6.5 L 1 11 L 3.4 6.5 Z"/></marker></defs><g class="graph-viewport"><g class="graph-edges">${routes.map(r=>`<g class="graph-edge-group" tabindex="0" role="button" aria-label="${escape(r.edge.relation_type)}"><path class="graph-edge" marker-end="url(#${marker})"><title>${escape(r.edge.relation_type)}</title></path><text class="edge-label">${escape(r.edge.relation_type)}</text></g>`).join('')}</g><g class="graph-nodes">${nodes.map(n=>`<g class="graph-node" data-id="${escape(n.id)}" data-node-type="${escape(n.node_type||'Entity')}" tabindex="0" role="button" aria-label="查看节点：${escape(n.label)}"><title>${escape(n.label)}</title><circle r="${RADIUS}" style="fill:${color(n)}"/><text class="node-label"></text></g>`).join('')}</g></g></svg><div class="graph-tooltip" hidden></div><div class="graph-legend">${types.map((t,i)=>`<span><i style="background:${TYPE_COLORS[t]||COLORS[i%COLORS.length]}"></i>${escape(tl[t]||activeLabels[t]||t)} · ${nodes.filter(n=>(n.node_type||'Entity')===t).length}</span>`).join('')}</div>`;
    const svg=host.querySelector('svg'),viewport=host.querySelector('.graph-viewport'),output=host.querySelector('output');
    const nodeElements=[...host.querySelectorAll('.graph-node')],edgeElements=[...host.querySelectorAll('.graph-edges>g')];
    const nodeById=new Map(nodes.map(n=>[String(n.id),n]));
    let view=fitView(positions),drag=null,lockedId=null;
    const controller=new AbortController(),listen=(target,type,fn,options={})=>target.addEventListener(type,fn,{...options,signal:controller.signal});
    const point=event=>{const p=svg.createSVGPoint();p.x=event.clientX;p.y=event.clientY;return p.matrixTransform(svg.getScreenCTM().inverse());};
    const drawView=()=>{
      viewport.setAttribute('transform',`translate(${view.x} ${view.y}) scale(${view.scale})`);output.textContent=Math.round(view.scale*100)+'%';
      host.querySelector('[data-graph-zoom="out"]').disabled=view.scale<=MIN_SCALE;
      host.querySelector('[data-graph-zoom="in"]').disabled=view.scale>=MAX_SCALE;
    };
    const drawGraph=(skipLabels=false)=>{
      const labels=skipLabels?null:labelPlacements(nodes,routes,positions);
      nodeElements.forEach((el,i)=>{
        const p=positions.get(el.dataset.id);
        el.setAttribute('transform',`translate(${p.x} ${p.y})`);
        if(labels){
          const label=el.querySelector('text'),entry=labels.nodeLabels[i];
          label.textContent=entry.text;
          label.setAttribute('visibility',entry.box?'visible':'hidden');
          if(entry.box){label.setAttribute('x',entry.box.x-p.x);label.setAttribute('y',entry.box.y-p.y+13);}
        }
      });
      routes.forEach((r,i)=>{
        const shape=edgeGeometry(positions.get(r.from),positions.get(r.to),r.bend,r.loop),el=edgeElements[i];
        el.querySelector('path').setAttribute('d',shape.d);
        if(labels){
          const label=el.querySelector('text'),entry=labels.edgeLabels[i];
          label.textContent=entry.text;
          label.setAttribute('visibility',entry.box?'visible':'hidden');
          if(entry.box){label.setAttribute('x',entry.box.x+entry.box.w/2);label.setAttribute('y',entry.box.y+12);}
        }
      });
    };
    const tooltip=host.querySelector('.graph-tooltip');
    const hideTooltip=()=>{if(tooltip)tooltip.hidden=true;};
    const highlightEdgesFor=activeId=>{
      const sid=activeId!==null&&activeId!==undefined?String(activeId):null;
      edgeElements.forEach((edge,j)=>edge.classList.toggle('highlighted',sid!==null&&(routes[j].from===sid||routes[j].to===sid)));
    };
    nodeElements.forEach((el,i)=>{
      const nid=String(nodes[i].id);
      const hoverIn=()=>{
        if(drag)return;
        el.classList.add('hovered');
        if(tooltip){
          const nObj=nodes[i],nBody=content(nObj);
          if(nObj?.label||nBody){
            tooltip.innerHTML=`<strong>${escape(nObj.label||'')}</strong>${nBody?`<p>${escape(nBody)}</p>`:''}`;
            tooltip.hidden=false;
          }else{
            tooltip.hidden=true;
          }
        }
        edgeElements.forEach((edge,j)=>{
          const hitHover=routes[j].from===nid||routes[j].to===nid;
          const hitLocked=lockedId!==null&&(routes[j].from===lockedId||routes[j].to===lockedId);
          edge.classList.toggle('highlighted',hitHover||hitLocked);
        });
      };
      const hoverOut=()=>{
        el.classList.remove('hovered');
        hideTooltip();
        if(!drag)highlightEdgesFor(lockedId);
      };
      listen(el,'mouseenter',hoverIn);
      listen(el,'mouseleave',hoverOut);
    });
    edgeElements.forEach((el,i)=>{
      const hoverEdge=()=>{
        if(drag)return;
        el.classList.add('highlighted');
        if(tooltip){
          const r=routes[i],a=nodeById.get(r.from),b=nodeById.get(r.to),edgeBody=content(r.edge);
          if(edgeBody){
            tooltip.innerHTML=`<strong>${escape(a?.label||'')} → ${escape(b?.label||'')}</strong><p>${escape(r.edge.relation_type||'')}\n${escape(edgeBody)}</p>${r.edge.source_url?`<small>${escape(r.edge.source_url)}</small>`:''}`;
            tooltip.hidden=false;
          }
        }
      };
      const leaveEdge=()=>{hideTooltip();if(!drag)highlightEdgesFor(lockedId);};
      listen(el,'mouseenter',hoverEdge);
      listen(el,'mouseleave',leaveEdge);
    });
    listen(host,'mouseleave',()=>{hideTooltip();nodeElements.forEach(el=>el.classList.remove('hovered'));highlightEdgesFor(lockedId);});
    const toggle=host.querySelector('.graph-label-toggle');listen(toggle,'change',()=>svg.classList.toggle('hide-edge-labels',!toggle.checked));
    const select=id=>{
      lockedId=String(id);
      hideTooltip();
      nodeElements.forEach(el=>el.classList.toggle('selected',el.dataset.id===lockedId));
      highlightEdgesFor(lockedId);
      onSelect?.(id);
    };
    let dragRafId=null,pendingDragPos=null;
    const flushNodeDrag=(recomputeLabels=false)=>{
      if(dragRafId!==null&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(dragRafId);}
      dragRafId=null;
      if(pendingDragPos){
        positions.set(pendingDragPos.id,{x:pendingDragPos.x,y:pendingDragPos.y});
        pendingDragPos=null;
        drawGraph(!recomputeLabels);
      }else if(recomputeLabels){
        drawGraph(false);
      }
    };
    const finish=()=>{
      if(!drag)return;
      const wasNodeMoved=Boolean(drag.node&&drag.moved);
      const id=drag.pointerId;
      drag=null;
      svg.classList.remove('is-dragging');
      if(svg.hasPointerCapture(id))svg.releasePointerCapture(id);
      if(wasNodeMoved){
        flushNodeDrag(true);
      }else if(dragRafId!==null&&typeof cancelAnimationFrame==='function'){
        cancelAnimationFrame(dragRafId);
        dragRafId=null;
        pendingDragPos=null;
      }
    };
    listen(svg,'wheel',event=>{
      event.preventDefault();if(drag)return;
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?HEIGHT:1);
      view=zoomAt(view,point(event),Math.exp(Math.max(-.3,Math.min(.3,-delta*.0015))));drawView();
    },{passive:false});
    listen(svg,'pointerdown',event=>{
      if(event.button!==0||drag)return;event.preventDefault();svg.focus({preventScroll:true});
      const node=event.target.closest('.graph-node'),id=node?.dataset.id;
      drag={pointerId:event.pointerId,origin:point(event),clientX:event.clientX,clientY:event.clientY,view:{...view},id,node:id?{...positions.get(id)}:null,moved:false};
      svg.setPointerCapture(event.pointerId);
    });
    listen(svg,'pointermove',event=>{
      if(!drag||event.pointerId!==drag.pointerId)return;
      if(Math.hypot(event.clientX-drag.clientX,event.clientY-drag.clientY)>3)drag.moved=true;
      if(!drag.moved)return;svg.classList.add('is-dragging');
      const p=point(event),dx=p.x-drag.origin.x,dy=p.y-drag.origin.y;
      if(drag.node){
        pendingDragPos={id:drag.id,x:drag.node.x+dx/view.scale,y:drag.node.y+dy/view.scale};
        if(typeof requestAnimationFrame==='function'){
          if(dragRafId===null){
            dragRafId=requestAnimationFrame(()=>{
              dragRafId=null;
              if(!pendingDragPos)return;
              positions.set(pendingDragPos.id,{x:pendingDragPos.x,y:pendingDragPos.y});
              pendingDragPos=null;
              drawGraph(true);
            });
          }
        }else{
          flushNodeDrag(false);
        }
      }else{view={...drag.view,x:drag.view.x+dx,y:drag.view.y+dy};drawView();}
    });
    listen(svg,'pointerup',event=>{if(!drag||event.pointerId!==drag.pointerId)return;const click=drag.id&&!drag.moved,id=drag.id;finish();if(click)select(id);});
    listen(svg,'pointercancel',finish);listen(svg,'lostpointercapture',finish);listen(window,'blur',finish);
    listen(svg,'keydown',event=>{
      const node=event.target.closest('.graph-node');
      if(node&&['Enter',' '].includes(event.key)){event.preventDefault();select(node.dataset.id);return;}
      if(['+','=','-','0'].includes(event.key)){event.preventDefault();finish();view=event.key==='0'?fitView(positions):zoomAt(view,{x:WIDTH/2,y:HEIGHT/2},event.key==='-'?.8:1.25);drawView();}
    });
    host.querySelectorAll('[data-graph-zoom]').forEach(button=>listen(button,'click',()=>{finish();view=button.dataset.graphZoom==='fit'?fitView(positions):zoomAt(view,{x:WIDTH/2,y:HEIGHT/2},button.dataset.graphZoom==='in'?1.25:.8);drawView();}));
    cleanup=()=>{finish();controller.abort();};
    drawGraph();drawView();
    return {select};
  }

  if(typeof window!=='undefined')window.RoofTopEventGraph={mount};
  if(typeof module!=='undefined')module.exports={layout,fitView,zoomAt,edgeGeometry,edgeRoutes,labelPlacements,intersects,content,mount};
})();
