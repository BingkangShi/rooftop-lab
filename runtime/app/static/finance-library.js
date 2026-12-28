/* Article vectors set positions; shared investment targets link neighboring documents. */
(() => {
  'use strict';
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const kinds={social_video_article:'UP主视频图文',video_article:'UP主视频图文',social_video_metadata:'UP主视频',social_article:'UP主图文',broker_research:'券商研报',research_report:'深度研报',fund_announcement:'基金公告',public_research:'财报与官方研究',research_index:'财报与官方研究',macro_calendar:'宏观日历',event_news:'财经快讯',a_share_news:'财经快讯',industry_news:'行业资讯',sec_filing_index:'财报与官方研究'};
  const CATEGORY_FILTERS=[
    {key:'',label:'全部',types:null},
    {key:'UP主图文',label:'UP主图文',types:['social_article']},
    {key:'UP主视频图文',label:'UP主视频图文',types:['social_video_article','social_video_metadata','video_article']},
    {key:'券商研报',label:'券商研报',types:['broker_research','research_report']},
    {key:'财报与官方研究',label:'财报与官方研究',types:['public_research','research_index','sec_filing_index']},
    {key:'基金公告',label:'基金公告',types:['fund_announcement']},
    {key:'财经快讯',label:'财经快讯',types:['event_news','a_share_news','industry_news']},
    {key:'宏观日历',label:'宏观日历',types:['macro_calendar']},
  ];
  const KNOWN_CREATORS=['战国时代_姜汁汽水','土豆看财报'];
  const el=id=>document.getElementById(id);
  const clamp=z=>Math.max(.025,Math.min(12,z));
  const NODE_RADIUS=6,HIT_RADIUS=12;
  function cleanTime(value){
    if(!value)return '—';
    const text=String(value).trim();
    if(!text)return '—';
    const direct=text.match(/^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})$/);
    if(direct)return `${direct[1]} ${direct[2]}`;
    if(/^\d{4}-\d{2}-\d{2}$/.test(text))return `${text} 00:00`;
    const parsed=new Date(text.includes('T')?text:text.replace(' ','T'));
    if(!Number.isNaN(parsed.getTime())){
      const shanghai=new Date(parsed.getTime()+8*3600*1000);
      const y=shanghai.getUTCFullYear();
      const m=String(shanghai.getUTCMonth()+1).padStart(2,'0');
      const d=String(shanghai.getUTCDate()).padStart(2,'0');
      const hh=String(shanghai.getUTCHours()).padStart(2,'0');
      const mm=String(shanghai.getUTCMinutes()).padStart(2,'0');
      return `${y}-${m}-${d} ${hh}:${mm}`;
    }
    const prefix=text.match(/^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})/);
    return prefix?`${prefix[1]} ${prefix[2]}`:text.slice(0,16);
  }
  function renderInlineMarkdown(line){
    let s=esc(line);
    s=s.replace(/`([^`]+)`/g,'<code>$1</code>');
    s=s.replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
    s=s.replace(/\*([^*\n]+)\*/g,'<em>$1</em>');
    s=s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,'<a href="$2" target="_blank" rel="noreferrer">$1</a>');
    return s;
  }
  function renderMarkdown(raw){
    const text=String(raw??'').replace(/\r\n/g,'\n').trim();
    if(!text)return '<p>暂无正文</p>';
    const lines=text.split('\n');
    const out=[];
    let i=0;
    while(i<lines.length){
      const line=lines[i];
      if(!line.trim()){i++;continue;}
      if(/^```/.test(line.trim())){
        const codeLines=[];i++;
        while(i<lines.length&&!/^```/.test(lines[i].trim())){codeLines.push(esc(lines[i]));i++;}
        if(i<lines.length)i++;
        out.push(`<pre class="fl-md-code"><code>${codeLines.join('\n')}</code></pre>`);
        continue;
      }
      if(line.includes('|')&&i+1<lines.length&&/^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i+1])){
        const parseRow=r=>r.trim().replace(/^\||\|$/g,'').split('|').map(c=>renderInlineMarkdown(c.trim()));
        const headers=parseRow(line);
        i+=2;
        const rows=[];
        while(i<lines.length&&lines[i].includes('|')&&lines[i].trim()){rows.push(parseRow(lines[i]));i++;}
        out.push(`<div class="fl-table-wrap"><table class="fl-md-table"><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
        continue;
      }
      const hMatch=line.match(/^(#{1,4})\s+(.+)$/);
      if(hMatch){
        const level=Math.min(5,hMatch[1].length+1);
        out.push(`<h${level}>${renderInlineMarkdown(hMatch[2].trim())}</h${level}>`);
        i++;continue;
      }
      if(/^---+$/.test(line.trim())){out.push('<hr/>');i++;continue;}
      if(/^>\s?/.test(line.trim())){
        const qLines=[];
        while(i<lines.length&&/^>\s?/.test(lines[i].trim())){qLines.push(renderInlineMarkdown(lines[i].trim().replace(/^>\s?/,'')));i++;}
        out.push(`<blockquote>${qLines.join('<br/>')}</blockquote>`);
        continue;
      }
      if(/^(\s*[-*+]\s+|\s*\d+\.\s+)/.test(line)){
        const ordered=/^\s*\d+\.\s+/.test(line);
        const tag=ordered?'ol':'ul';
        const items=[];
        while(i<lines.length&&/^(\s*[-*+]\s+|\s*\d+\.\s+)/.test(lines[i])){
          items.push(`<li>${renderInlineMarkdown(lines[i].replace(/^(\s*[-*+]\s+|\s*\d+\.\s+)/,'').trim())}</li>`);
          i++;
        }
        out.push(`<${tag}>${items.join('')}</${tag}>`);
        continue;
      }
      const pLines=[];
      while(i<lines.length&&lines[i].trim()&&!/^(#{1,4}\s+|```|---+$|>\s?|\s*[-*+]\s+|\s*\d+\.\s+)/.test(lines[i])&&!(lines[i].includes('|')&&i+1<lines.length&&/^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i+1]))){
        pLines.push(renderInlineMarkdown(lines[i].trim()));
        i++;
      }
      out.push(`<p>${pLines.join('<br/>')}</p>`);
    }
    return out.join('');
  }
  function nearbyArticles(nodes,view,point,radius=HIT_RADIUS){
    const z=view.z||1;
    const grid=nodes?._worldGrid;
    if(grid&&z>0){
      const wx=(point.x-view.x)/z,wy=(point.y-view.y)/z,wRad=radius/z;
      const cellSz=grid._cellSize||40;
      const gx0=Math.floor((wx-wRad)/cellSz),gx1=Math.floor((wx+wRad)/cellSz);
      const gy0=Math.floor((wy-wRad)/cellSz),gy1=Math.floor((wy+wRad)/cellSz);
      const hits=[];
      for(let gx=gx0;gx<=gx1;gx++){
        for(let gy=gy0;gy<=gy1;gy++){
          const bucket=grid.get(gx+':'+gy);
          if(!bucket)continue;
          for(let i=0;i<bucket.length;i++){
            const n=bucket[i];
            if(!n.matched)continue;
            const nx=(n._wx!==undefined?n._wx:n.x*1000)*z+view.x;
            const ny=(n._wy!==undefined?n._wy:n.y*1000)*z+view.y;
            const d=Math.hypot(nx-point.x,ny-point.y);
            if(d<=radius)hits.push({n,d});
          }
        }
      }
      hits.sort((a,b)=>a.d-b.d||a.n.id-b.n.id);
      return hits.map(h=>h.n);
    }
    return nodes.filter(n=>n.matched&&Math.hypot(n.x*1000*view.z+view.x-point.x,n.y*1000*view.z+view.y-point.y)<=radius)
      .sort((a,b)=>Math.hypot(a.x*1000*view.z+view.x-point.x,a.y*1000*view.z+view.y-point.y)-Math.hypot(b.x*1000*view.z+view.x-point.x,b.y*1000*view.z+view.y-point.y)||a.id-b.id);
  }
  function zoomAt(view,p,factor){const z=clamp(view.z*factor),k=z/view.z;return {z,x:p.x-(p.x-view.x)*k,y:p.y-(p.y-view.y)*k};}
  function fitView(nodes,width,height){
    if(!nodes.length)return {x:0,y:0,z:1};
    const xs=nodes.map(n=>n.x*1000),ys=nodes.map(n=>n.y*1000);
    const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
    const available=Math.max(160,width),z=clamp(Math.min((available-70)/Math.max(50,right-left),(height-100)/Math.max(50,bottom-top)));
    return {z,x:width/2-(left+right)/2*z,y:height/2-(top+bottom)/2*z};
  }
  function articleHref(id){const u='/?view=reports&article='+encodeURIComponent(id);return (typeof window!=='undefined'&&typeof window.__rooftopUrl==='function')?window.__rooftopUrl(u):u;}
  function parallelEdges(edges){
    const groups=new Map();for(const e of edges){const key=e.source+':'+e.target;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(e);}
    return [...groups.values()].flatMap(group=>group.sort((a,b)=>(a.entity_id||'').localeCompare(b.entity_id||'')).map((edge,index)=>({...edge,slot:index,parallelCount:group.length})));
  }
  function edgePath(a,b,slot,count,scale=1){
    const x=a.x*1000,y=a.y*1000,u=b.x*1000,v=b.y*1000,dx=u-x,dy=v-y,length=Math.hypot(dx,dy),offset=(18+(slot-(count-1)/2)*24)/scale;
    if(length<.000001){const r=(20+slot*12)/scale;return `M ${x} ${y} C ${x+r} ${y-r} ${x-r} ${y-r} ${u} ${v}`;}
    return `M ${x} ${y} Q ${(x+u)/2-dy/length*offset} ${(y+v)/2+dx/length*offset} ${u} ${v}`;
  }
  if(typeof module!=='undefined')module.exports={fitView,zoomAt,articleHref,parallelEdges,edgePath,nearbyArticles,cleanTime,renderMarkdown,NODE_RADIUS,HIT_RADIUS};
  if(typeof window==='undefined')return;
  let current=null,currentDrawKey='',serial=0,detailSerial=0,selectionSerial=0,selectedId=null,articleId=null,query='',mode='exact',topic='',refreshTimer=null;
  let categoryFilter='',authorFilter='',degreeFilter='',timeStartBin='',timeEndBin='',filtersCollapsed=false,timelineTimer=null,viewMode='graph',sortOrder='published';
  let camera={x:0,y:0,z:1},drag=null,frame=0,needsFit=true,shapeScale=null,displayNodes=[],hoverId=null,tipPinned=false;
  let edgeMode='all',edgeRenderKey='',preparedEdges=[],backdropEdges=[],backdropElements=[],backdropReady=false,showContours=true,clusterAnchorEls=[];
  let size={width:1000,height:650},svgRect={left:0,top:0,width:1000,height:650},nodeElements=[],hubNodeElements=[],edgeElements=[],nodeMap=new Map(),colors=new Map();
  let edgesByNode=new Map(),nodeEntryMap=new Map(),visibleLabelEntries=new Set(),listDirty=true,graphDirty=false,listSortedNodes=[],listRenderedCount=0,timelineDragFrame=0,hoverFrame=0,hoverEdgeTimer=null,lastHoverPoint=null,wheelActive=false,wheelTimer=null,detailCache=new Map();
  let activeLabelPool=[],activeLabelCount=0;
  const LIST_PAGE_SIZE=60,MAX_VISIBLE_LABELS=40,LARGE_POOL_THRESHOLD=200;
  const DEGREE_BUCKETS=[
    {key:'0',label:'0',min:0,max:0},
    {key:'1-2',label:'1-2',min:1,max:2},
    {key:'3-5',label:'3-5',min:3,max:5},
    {key:'6-10',label:'6-10',min:6,max:10},
    {key:'11-20',label:'11-20',min:11,max:20},
    {key:'21+',label:'21+',min:21,max:Infinity},
  ];
  const CAT_MAP=new Map(CATEGORY_FILTERS.map(c=>[c.key,c]));
  const DEG_MAP=new Map(DEGREE_BUCKETS.map(b=>[b.key,b]));
  function degFactor(n){return n?._degFactor||(Math.min(1.82,1+Math.log2(1+(n?.degree||0))*.16));}
  function nodeTimeBin(n){
    if(n._timeBin!==undefined)return n._timeBin;
    const raw=String(n.published_at||n.captured_at||n.created_at||'').trim();
    const m=raw.match(/^(\d{4}-\d{2})/);
    return (n._timeBin=m?m[1]:'');
  }
  function resolveUrl(url){return (typeof window!=='undefined'&&typeof window.__rooftopUrl==='function')?window.__rooftopUrl(url):url;}
  async function get(url){const r=await fetch(resolveUrl(url));let d;try{d=await r.json();}catch(_){throw Error('后台需要重启，以启用财经资料库');}if(!r.ok)throw Error(d.error||'读取失败');return d;}
  function routeId(){const p=new URLSearchParams(location.search);return p.get('view')==='reports'&&/^\d+$/.test(p.get('article')||'')?Number(p.get('article')):null;}
  function saveView(){history.replaceState({...history.state,financeCloud:{camera:{...camera},query,mode,topic,categoryFilter,authorFilter,degreeFilter,timeStartBin,timeEndBin,viewMode,sortOrder}},'',location.href);}
  function articleLink(event,id){
    if(event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    event.preventDefault();saveView();history.pushState({financeArticle:id},'',articleHref(id));showArticle(id);
  }
  function nodeCategory(n){
    return n._cat||(n._cat=n.category_label||kinds[n.document_type]||'财经资料');
  }
  function nodeAuthor(n){
    return n._author!==undefined?n._author:(n._author=String(n.author||n.source_name||'').trim());
  }
  function prepareNodes(data){
    const nodes=data?.nodes||[];
    if(data?._prepared&&nodes._worldGrid)return;
    const grid=new Map();
    const cellSz=40;
    grid._cellSize=cellSz;
    for(const n of nodes){
      const cat=n.category_label||kinds[n.document_type]||'财经资料';
      n._cat=cat;
      n._author=String(n.author||n.source_name||'').trim();
      n._clusterStr=String(n.cluster??'');
      n._isCreator=['social_article','social_video_article','social_video_metadata'].includes(n.document_type);
      const catKeys=[];
      for(const cfg of CATEGORY_FILTERS){
        if(!cfg.key)continue;
        if((cfg.types&&cfg.types.includes(n.document_type))||cat===cfg.key)catKeys.push(cfg.key);
      }
      n._catKeys=catKeys;
      const deg=Number(n.degree||0);
      let degKey='0';
      for(const b of DEGREE_BUCKETS){if(deg>=b.min&&deg<=b.max){degKey=b.key;break;}}
      n._degBucketKey=degKey;
      const raw=String(n.published_at||n.captured_at||n.created_at||'').trim();
      const m=raw.match(/^(\d{4}-\d{2})/);
      n._timeBin=m?m[1]:'';
      if(!n._pubTime)n._pubTime=cleanTime(n.published_at||n.captured_at);
      if(!n._createdTime)n._createdTime=cleanTime(n.created_at||n.captured_at||n.published_at);
      n._wx=n.x*1000;
      n._wy=n.y*1000;
      n._degFactor=Math.min(1.82,1+Math.log2(1+deg)*.16);
      if(!n._shortTitle){
        const t=String(n.title||'');
        n._shortTitle=t.slice(0,12)+(t.length>12?'…':'');
        n._labelW=Math.min(144,n._shortTitle.length*11.5);
      }
      const gk=Math.floor(n._wx/cellSz)+':'+Math.floor(n._wy/cellSz);
      let bucket=grid.get(gk);
      if(!bucket){bucket=[];grid.set(gk,bucket);}
      bucket.push(n);
    }
    nodes._worldGrid=grid;
    if(data){data._worldGrid=grid;data._prepared=true;}
  }
  function matchesCategoryAndAuthor(n){
    if(topic&&String(n._clusterStr??n.cluster??'')!==String(topic))return false;
    if(categoryFilter){
      if(n._catKeys){if(!n._catKeys.includes(categoryFilter))return false;}
      else{
        const cfg=CAT_MAP.get(categoryFilter);
        const cat=nodeCategory(n);
        const byType=cfg?.types?cfg.types.includes(n.document_type):cat===categoryFilter;
        if(!byType&&cat!==categoryFilter)return false;
      }
    }
    if(authorFilter){
      const author=nodeAuthor(n);
      if(author!==authorFilter&&!(n.source_name&&String(n.source_name).includes(authorFilter)))return false;
    }
    if(degreeFilter){
      if(n._degBucketKey){if(n._degBucketKey!==degreeFilter)return false;}
      else{
        const b=DEG_MAP.get(degreeFilter);
        const deg=Number(n.degree||0);
        if(b&&(deg<b.min||deg>b.max))return false;
      }
    }
    if(timeStartBin||timeEndBin){
      const bin=nodeTimeBin(n);
      if(!bin)return false;
      if(timeStartBin&&bin<timeStartBin)return false;
      if(timeEndBin&&bin>timeEndBin)return false;
    }
    return true;
  }
  function isDarkTheme(){
    const root=document.documentElement;
    return root?.dataset?.theme==='dark'||(typeof root?.getAttribute==='function'&&root.getAttribute('data-theme')==='dark');
  }
  function applyIframeTheme(iframe){
    if(!iframe)return;
    const dark=isDarkTheme();
    iframe.style?.setProperty?.('background',dark?'#0c1822':'#ffffff');
    try{
      const doc=iframe.contentDocument;
      if(!doc||!doc.head)return;
      let styleEl=doc.getElementById('rooftop-iframe-theme');
      if(!dark){
        if(styleEl)styleEl.remove();
        return;
      }
      if(!styleEl){
        styleEl=doc.createElement('style');
        styleEl.id='rooftop-iframe-theme';
        doc.head.appendChild(styleEl);
      }
      styleEl.textContent=`
        :root { color-scheme: dark !important; }
        html, body { background: #0c1822 !important; color: #e2ecf5 !important; }
        article, main, section, header, footer, div, p, li, dl, dt, dd, span, figcaption { color: inherit !important; }
        h1, h2, h3, h4, h5, h6, strong, b { color: #f4f8fc !important; }
        a { color: #58a6ff !important; }
        table, thead, tbody, tr, th, td, pre, code, blockquote, figure, .card, .panel, .summary, .callout, .meta, .box {
          background-color: #11212e !important;
          border-color: #243b4d !important;
          color: #e2ecf5 !important;
        }
      `;
    }catch(_){/* Cross-origin or unloaded iframe ignored */}
  }
  window.mountFinanceLibrary=()=>{
    const host=el('reportsView');if(!host||el('financeGraph'))return;
    host.innerHTML=`<section class="panel finance-library" id="financeLibrary">
      <header class="finance-heading"><div><h2>财经资料库</h2><p id="financeCount" role="status">正在整理文章关联…</p></div><div class="finance-heading-actions"><div class="fl-view-switch" id="financeViewSwitch" role="group" aria-label="视图模式切换"><button type="button" class="fl-view-btn active" id="financeViewGraph" data-view-mode="graph" aria-pressed="true">Graph</button><button type="button" class="fl-view-btn" id="financeViewList" data-view-mode="list" aria-pressed="false">List</button></div><select id="financeSortOrder" class="fl-sort-select" aria-label="资料排序"><option value="published">最新发表</option><option value="created">最新整理</option></select><button class="secondary-button" id="financeRefresh" title="同步散点图缓存">刷新</button></div></header>
      <form id="financeSearch" class="finance-search"><input id="financeQuery" aria-label="搜索财经资料" placeholder="搜索文章标题、正文、作者或关键词"><select id="financeMode" aria-label="匹配方式"><option value="exact">严格匹配</option><option value="semantic">语义匹配</option></select><button class="primary-button">搜索</button><button type="button" class="secondary-button" id="financeClear">清除筛选</button></form>
      <div class="finance-filter-bar" id="financeFilterBar"><div class="finance-filter-row" id="financeCategories" role="group" aria-label="按资料类型筛选"></div><div class="finance-filter-row finance-author-row" id="financeAuthors" role="group" aria-label="按UP主作者筛选" hidden></div></div>
      <div class="finance-workspace" id="financeWorkspace">
      <div class="finance-stage" id="financeStage">
        <div class="finance-tools"><div class="finance-tools-left"><button type="button" id="cosmoFiltersToggle" class="fl-hud-toggle active" aria-pressed="true" title="展开/收起左侧 Cosmograph 数据分布筛选栏">☰ Filters · 数据分布</button><span id="financeEdgeCount">投资标的关联</span></div><div><select id="financeEdgeMode" aria-label="投资标的连线"><option value="all">关联线：全部</option><option value="focus">关联线：聚焦文章</option><option value="off">关联线：隐藏</option></select><button type="button" id="financeToggleContours" class="fl-hud-toggle active" aria-pressed="true" title="切换主题密度等高线与领域锚点">领域光晕</button><button type="button" id="financeZoomOut" aria-label="缩小文章图">−</button><button type="button" id="financeZoomIn" aria-label="放大文章图">＋</button><button type="button" id="financeReset">适应画布</button><button type="button" id="financeSyncBtn" class="fl-sync-btn" title="手动向数据后端同步最新向量并更新 scatter_cache 二维坐标">↻ 同步散点图</button><button type="button" id="financeFullscreen">全屏</button></div></div>
        <svg id="financeGraph" role="group" aria-label="可拖动缩放的财经文章网络图"><defs id="financeSvgDefs"></defs><g id="financeViewport"><g id="financeDensityHalos" aria-hidden="true"></g><g id="financeEdgeBackdrop" aria-hidden="true" data-no-i18n="1"></g><g id="financeEdges" data-no-i18n="1"></g><g id="financeNodes" data-no-i18n="1"></g><g id="financeActiveLabels" data-no-i18n="1" aria-hidden="true"></g><g id="financeClusterAnchors"></g></g></svg>
        <aside id="cosmoFiltersPanel" class="cosmo-filters-panel" aria-label="Cosmograph 数据分布筛选器">
          <header class="cosmo-filters-header">
            <div class="cosmo-filters-title"><strong>FILTERS</strong><span>数据分布直方图</span></div>
            <button type="button" id="cosmoFiltersReset" class="cosmo-reset-btn" hidden>重置筛选</button>
          </header>
          <div class="cosmo-filters-body" id="cosmoFiltersBody">
            <section class="cosmo-filter-block"><div class="cosmo-block-head"><span>CATEGORY · 资料类型分布</span><small id="cosmoCatSummary"></small></div><div id="cosmoDistCategories" class="cosmo-dist-list"></div></section>
            <section class="cosmo-filter-block"><div class="cosmo-block-head"><span>CLUSTER · 语义主题分布</span><small id="cosmoClusterSummary"></small></div><div id="cosmoDistClusters" class="cosmo-dist-list"></div></section>
            <section class="cosmo-filter-block"><div class="cosmo-block-head"><span>DEGREE · 标的关联度直方图</span><small id="cosmoDegreeSummary"></small></div><div id="cosmoDistDegrees" class="cosmo-degree-hist"></div></section>
            <section class="cosmo-filter-block"><div class="cosmo-block-head"><span>SOURCE · 核心信源与作者分布</span><small id="cosmoSourceSummary"></small></div><div id="cosmoDistSources" class="cosmo-dist-list"></div></section>
          </div>
        </aside>
        <div id="cosmoTimelineBar" class="cosmo-timeline-bar" role="region" aria-label="Cosmograph 时间坐标轴与直方图">
          <div class="cosmo-timeline-head">
            <button type="button" id="cosmoTimelinePlay" class="cosmo-play-btn" aria-label="按时间轴播放演化" title="按时间坐标轴播放散点演化">▶</button>
            <span class="cosmo-timeline-title" id="cosmoTimelineRange">TIMELINE · 时间坐标轴</span>
            <button type="button" id="cosmoTimelineClear" class="cosmo-reset-btn" hidden>清除时间框选</button>
          </div>
          <div class="cosmo-timeline-Histogram-wrap" id="cosmoTimelineChart"></div>
        </div>
        <div id="financeTip" class="finance-tip" role="tooltip" tabindex="0" hidden></div>
        <div id="financePick" class="finance-pick" role="dialog" aria-label="选择附近文章" hidden></div>
        <span class="finance-help">仅连接同一投资标的相邻资料 · 点击主题锚点筛选 · 滚轮缩放，拖动浏览</span>
        <aside class="finance-legend" id="financeLegend" aria-label="主题图例"><div class="cosmo-legend-section cosmo-legend-size" aria-label="节点大小与连线图例"><span class="cosmo-legend-item"><span class="cosmo-legend-label">SIZE BY · 标的关联度</span><span class="cosmo-size-scale"><i class="sz-sm"></i><small>0</small><i class="sz-md"></i><small>5</small><i class="sz-lg"></i><small>20+</small></span></span><span class="cosmo-legend-item cosmo-link-scale"><svg width="24" height="10" viewBox="0 0 24 10" aria-hidden="true"><path d="M1 8 Q12 1 23 8" fill="none" stroke="currentColor" stroke-width="1.4"/></svg><small>共同投资标的</small></span></div><div class="cosmo-legend-section cosmo-legend-color"><h3>COLOR BY · 主题</h3><div id="financeTopics" role="group" aria-label="按主要主题筛选"></div></div></aside>
      </div>
      <aside class="finance-details" id="financeDetails" aria-label="文章信息" aria-live="polite"><header><h3>文章信息</h3></header><div class="finance-details-empty">点击图中的文章节点或列表卡片，查看摘要和来源。</div></aside>
      <div class="finance-list-view" id="financeListView" aria-label="财经资料 List" hidden></div>
      </div></section><article id="financeArticle" class="finance-article" hidden></article>`;
    el('financeSearch').onsubmit=e=>{e.preventDefault();query=el('financeQuery').value.trim();mode=el('financeMode').value;load();};
    el('financeClear').onclick=()=>{stopTimelinePlay();const hadQuery=Boolean(query);el('financeQuery').value='';query='';topic='';categoryFilter='';authorFilter='';degreeFilter='';timeStartBin='';timeEndBin='';if(hadQuery||!current)load();else applyClientFilters();};
    el('financeRefresh').onclick=()=>load(true);
    if(el('financeSyncBtn'))el('financeSyncBtn').onclick=()=>load(true);
    if(el('cosmoFiltersToggle'))el('cosmoFiltersToggle').onclick=()=>{
      filtersCollapsed=!filtersCollapsed;
      el('cosmoFiltersToggle').classList.toggle('active',!filtersCollapsed);
      el('cosmoFiltersToggle').setAttribute('aria-pressed',String(!filtersCollapsed));
      if(el('cosmoFiltersPanel'))el('cosmoFiltersPanel').hidden=filtersCollapsed;
    };
    if(el('cosmoFiltersReset'))el('cosmoFiltersReset').onclick=()=>{
      stopTimelinePlay();
      categoryFilter='';authorFilter='';degreeFilter='';topic='';timeStartBin='';timeEndBin='';
      applyClientFilters();
    };
    if(el('cosmoTimelineClear'))el('cosmoTimelineClear').onclick=()=>{
      stopTimelinePlay();
      timeStartBin='';timeEndBin='';
      applyClientFilters();
    };
    if(el('cosmoTimelinePlay'))el('cosmoTimelinePlay').onclick=()=>toggleTimelinePlay();
    if(el('financeViewGraph'))el('financeViewGraph').onclick=()=>setViewMode('graph');
    if(el('financeViewList'))el('financeViewList').onclick=()=>setViewMode('list');
    if(el('financeSortOrder'))el('financeSortOrder').onchange=()=>{sortOrder=el('financeSortOrder').value;listDirty=true;if(current&&viewMode==='list')renderListView(current);};
    el('financeEdgeMode').onchange=()=>{edgeMode=el('financeEdgeMode').value;renderEdges();paint();};
    if(el('financeToggleContours'))el('financeToggleContours').onclick=()=>{
      showContours=!showContours;
      el('financeToggleContours').classList.toggle('active',showContours);
      el('financeToggleContours').setAttribute('aria-pressed',String(showContours));
      if(el('financeDensityHalos'))el('financeDensityHalos').style.display=showContours?'':'none';
      if(el('financeClusterAnchors'))el('financeClusterAnchors').style.display=showContours?'':'none';
    };
    el('financeZoomIn').onclick=()=>{camera=zoomAt(camera,{x:size.width/2,y:size.height/2},1.25);paint();};
    el('financeZoomOut').onclick=()=>{camera=zoomAt(camera,{x:size.width/2,y:size.height/2},.8);paint();};
    el('financeReset').onclick=()=>fit();
    el('financeFullscreen').onclick=async()=>{if(document.fullscreenElement)await document.exitFullscreen();else await el('financeStage').requestFullscreen();};
    const svg=el('financeGraph');
    const syncRect=()=>{const r=svg.getBoundingClientRect();if(r&&(r.width||r.left||r.top))svgRect={left:r.left||0,top:r.top||0,width:r.width||size.width,height:r.height||size.height};return svgRect;};
    const point=(e,fresh=false)=>{const r=fresh?syncRect():svgRect;return {x:e.clientX-r.left,y:e.clientY-r.top};};
    svg.addEventListener('wheel',e=>{
      e.preventDefault();closePicker();
      camera=zoomAt(camera,point(e,true),Math.exp(Math.max(-.3,Math.min(.3,-e.deltaY*.0015))));
      if(displayNodes.length>50){
        wheelActive=true;
        if(wheelTimer)clearTimeout(wheelTimer);
        wheelTimer=setTimeout(()=>{wheelTimer=null;wheelActive=false;shapeScale=null;paint();},110);
      }
      paint();
    },{passive:false});
    svg.onpointerdown=e=>{if(e.button!==0)return;tipPinned=false;suppressClick=false;const p=point(e,true);drag={pointerId:e.pointerId,origin:p,view:{...camera},moved:false};};
    svg.onpointermove=e=>{
      if(drag&&e.pointerId===drag.pointerId){
        const p=point(e,false),dx=p.x-drag.origin.x,dy=p.y-drag.origin.y;
        if(!drag.moved&&Math.hypot(dx,dy)<4)return;
        if(!drag.moved){drag.moved=true;svg.setPointerCapture(e.pointerId);svg.classList.add('panning');closePicker();hideTip();}
        camera={...drag.view,x:drag.view.x+dx,y:drag.view.y+dy};paint();
        return;
      }
      if(!current||timelineTimer||tipPinned||displayNodes.length<=50)return;
      lastHoverPoint=point(e,false);
      if(!hoverFrame){
        hoverFrame=requestAnimationFrame(()=>{
          hoverFrame=0;
          if(!lastHoverPoint||drag?.moved||timelineTimer||tipPinned)return;
          const near=nearbyArticles(displayNodes,camera,lastHoverPoint,7);
          const hit=near[0]||null;
          if(hit){if(hoverId!==hit.id)showTip(hit);}
          else if(hoverId!==null){hideTip();}
        });
      }
    };
    let suppressClick=false;
    svg.onpointerup=e=>{if(!drag)return;const wasMoved=drag.moved;suppressClick=wasMoved;drag=null;svg.classList.remove('panning');if(svg.hasPointerCapture(e.pointerId))svg.releasePointerCapture(e.pointerId);if(wasMoved)paint();};
    svg.onpointercancel=()=>{drag=null;svg.classList.remove('panning');};
    svg.addEventListener('click',e=>{
      if(suppressClick){e.preventDefault();e.stopPropagation();suppressClick=false;return;}
      if(!current||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||e.detail===0)return;
      // The broad article hit area must not swallow a precise investment-edge
      // click. Let the edge's own handler pin all targets and source evidence.
      if(e.target?.closest?.('.finance-edge-group')||e.target?.closest?.('.finance-cluster-anchor'))return;
      const p=point(e,true),near=nearbyArticles(displayNodes,camera,p);
      if(near.length){
        e.preventDefault();e.stopPropagation();
        const distinct=displayNodes.length>50&&near.length>1&&Math.hypot((near[0].x-near[1].x)*1000*camera.z,(near[0].y-near[1].y)*1000*camera.z)>=4.5;
        if(near.length>1&&!distinct)showPicker(near,p);else selectArticle(near[0].id);
      }
      else closePicker();
    },true);
    svg.addEventListener('keydown',e=>{if(e.key==='Escape'){tipPinned=false;hideTip();closePicker();}});
    svg.onpointerleave=()=>{lastHoverPoint=null;if(!drag)hideTip();};
    new ResizeObserver(()=>{
      const r=svg.getBoundingClientRect();if(!r.width||!r.height)return;
      svgRect={left:r.left||0,top:r.top||0,width:r.width,height:r.height};
      const changed=Math.abs(size.width-r.width)>2||Math.abs(size.height-r.height)>2;
      size={width:r.width,height:r.height};svg.setAttribute('viewBox',`0 0 ${size.width} ${size.height}`);
      if(changed||needsFit)fit();else paint();
    }).observe(svg);
    window.addEventListener('popstate',()=>{const id=routeId();if(id)showArticle(id);else{showCloud(true);if(!current)load();}});
    window.addEventListener('rooftop:themechange',()=>{
      const frameEl=el('financeArticleFrame');
      if(frameEl)applyIframeTheme(frameEl);
    });
  };
  function setViewMode(nextMode){
    const targetMode=nextMode==='list'?'list':'graph';
    if(viewMode===targetMode&&((targetMode==='list'&&!listDirty)||(targetMode==='graph'&&!graphDirty)))return;
    viewMode=targetMode;
    const isList=viewMode==='list';
    if(el('financeStage'))el('financeStage').hidden=isList;
    if(el('financeLegend'))el('financeLegend').hidden=isList;
    if(el('financeListView'))el('financeListView').hidden=!isList;
    if(el('financeWorkspace'))el('financeWorkspace').classList.toggle('list-mode',isList);
    if(el('financeViewGraph')){el('financeViewGraph').classList.toggle('active',!isList);el('financeViewGraph').setAttribute('aria-pressed',String(!isList));}
    if(el('financeViewList')){el('financeViewList').classList.toggle('active',isList);el('financeViewList').setAttribute('aria-pressed',String(isList));}
    if(current){
      if(isList){if(listDirty)renderListView(current);}
      else if(graphDirty){graphDirty=false;paint();}
    }
  }
  function computeDistributions(data){
    prepareNodes(data);
    const nodes=data?.nodes||[];
    const catAll=new Map(CATEGORY_FILTERS.map(c=>[c.key,0]));
    const catMatch=new Map(CATEGORY_FILTERS.map(c=>[c.key,0]));
    catAll.set('',nodes.length);
    const clusterMatch=new Map();
    const degAll=new Map(DEGREE_BUCKETS.map(b=>[b.key,0]));
    const degMatch=new Map(DEGREE_BUCKETS.map(b=>[b.key,0]));
    const srcMap=new Map();
    const authorCounts=new Map();
    for(const name of KNOWN_CREATORS)authorCounts.set(name,0);
    let creatorTotal=0,matchedTotal=0;
    const binMap=new Map();
    const archiveByMonth=(data?.distributions?.archive_by_month&&typeof data.distributions.archive_by_month==='object')
      ?data.distributions.archive_by_month:null;
    if(archiveByMonth){
      for(const [ym,cnt] of Object.entries(archiveByMonth)){
        const nCnt=Number(cnt||0);
        if(ym&&/^\d{4}-\d{2}$/.test(ym)&&nCnt>0){
          binMap.set(ym,{bin:ym,allCnt:0,matchCnt:0,archiveCnt:nCnt});
        }
      }
    }
    if(Array.isArray(data?.distributions?.timeline)){
      for(const b of data.distributions.timeline){
        const prev=binMap.get(b.bin);
        const arc=Math.max(Number(b.archive_total||0),prev?prev.archiveCnt:0);
        binMap.set(b.bin,{bin:b.bin,allCnt:0,matchCnt:0,archiveCnt:arc});
      }
    }
    for(let i=0;i<nodes.length;i++){
      const n=nodes[i];
      const m=Boolean(n.matched);
      if(m)matchedTotal++;
      const cKeys=n._catKeys||[];
      for(let j=0;j<cKeys.length;j++){
        const ck=cKeys[j];
        catAll.set(ck,(catAll.get(ck)||0)+1);
        if(m)catMatch.set(ck,(catMatch.get(ck)||0)+1);
      }
      if(m){
        const cl=n._clusterStr??String(n.cluster??'');
        clusterMatch.set(cl,(clusterMatch.get(cl)||0)+1);
      }
      const dk=n._degBucketKey||'0';
      degAll.set(dk,(degAll.get(dk)||0)+1);
      if(m)degMatch.set(dk,(degMatch.get(dk)||0)+1);
      const s=n._author||'其他来源';
      let sEntry=srcMap.get(s);
      if(!sEntry){sEntry={name:s,allCnt:0,matchCnt:0};srcMap.set(s,sEntry);}
      sEntry.allCnt++;
      if(m)sEntry.matchCnt++;
      if(n._isCreator){
        creatorTotal++;
        if(n._author)authorCounts.set(n._author,(authorCounts.get(n._author)||0)+1);
      }
      const b=n._timeBin;
      if(b){
        let bEntry=binMap.get(b);
        if(!bEntry){bEntry={bin:b,allCnt:0,matchCnt:0,archiveCnt:0};binMap.set(b,bEntry);}
        bEntry.allCnt++;
        if(m)bEntry.matchCnt++;
      }
    }
    catMatch.set('',matchedTotal);
    const bins=data._sortedTimeBins&&data._sortedTimeBins.length===binMap.size
      ?data._sortedTimeBins.map(k=>binMap.get(k))
      :[...binMap.values()].sort((a,b)=>a.bin.localeCompare(b.bin));
    if(data&&!data._sortedTimeBins)data._sortedTimeBins=bins.map(b=>b.bin);
    return {catAll,catMatch,clusterMatch,degAll,degMatch,srcMap,authorCounts,creatorTotal,matchedTotal,bins};
  }
  function syncTopicLegendButtons(){
    const box=el('financeTopics');
    if(!box||!box._topicBtns?.length)return;
    for(const item of box._topicBtns){
      const active=topic===item.id;
      item.btn.classList.toggle('active',active);
      item.btn.setAttribute('aria-pressed',String(active));
    }
  }
  function renderFilters(data,stats){
    const dist=stats||computeDistributions(data);
    const catBox=el('financeCategories'),authBox=el('financeAuthors');
    if(!catBox)return;
    if(catBox._builtData===data&&catBox._pillBtns?.length){
      for(const item of catBox._pillBtns){
        const active=categoryFilter===item.key;
        item.btn.classList.toggle('active',active);
        item.btn.setAttribute('aria-pressed',String(active));
      }
    }else{
      catBox.innerHTML=CATEGORY_FILTERS.map(cfg=>{
        const count=dist.catAll.get(cfg.key)||0;
        const active=categoryFilter===cfg.key;
        return `<button type="button" class="fl-filter-pill${active?' active':''}" data-category="${esc(cfg.key)}" aria-pressed="${active}"><span>${esc(cfg.label)}</span><b>${count}</b></button>`;
      }).join('');
      const btns=[...catBox.querySelectorAll('button')];
      catBox._pillBtns=btns.map(btn=>{
        const key=btn.dataset.category||'';
        btn.onclick=()=>{
          categoryFilter=key;
          if(categoryFilter&&categoryFilter!=='UP主图文'&&categoryFilter!=='UP主视频图文')authorFilter='';
          applyClientFilters();
        };
        return {btn,key};
      });
      catBox._builtData=data;
    }
    if(authBox){
      const showCreators=!categoryFilter||categoryFilter==='UP主图文'||categoryFilter==='UP主视频图文';
      authBox.hidden=!showCreators;
      if(showCreators){
        if(authBox._builtData===data&&authBox._pillBtns?.length){
          for(const item of authBox._pillBtns){
            const active=authorFilter===item.author;
            item.btn.classList.toggle('active',active);
            item.btn.setAttribute('aria-pressed',String(active));
          }
        }else{
          const authorList=[...dist.authorCounts.entries()].filter(([name,count])=>count>0||KNOWN_CREATORS.includes(name));
          authBox.innerHTML=`<span class="fl-filter-label">UP主筛选：</span><button type="button" class="fl-filter-pill fl-author-pill${!authorFilter?' active':''}" data-author="" aria-pressed="${!authorFilter}"><span>全部作者</span><b>${dist.creatorTotal}</b></button>`+
            authorList.map(([name,count])=>`<button type="button" class="fl-filter-pill fl-author-pill${authorFilter===name?' active':''}" data-author="${esc(name)}" aria-pressed="${authorFilter===name}"><span>${esc(name)}</span><b>${count}</b></button>`).join('');
          const btns=[...authBox.querySelectorAll('button')];
          authBox._pillBtns=btns.map(btn=>{
            const author=btn.dataset.author||'';
            btn.onclick=()=>{
              authorFilter=author;
              applyClientFilters();
            };
            return {btn,author};
          });
          authBox._builtData=data;
        }
      }
    }
    syncTopicLegendButtons();
    renderCosmographFilters(data,dist);
    renderCosmographTimeline(data,dist);
  }
  function renderCosmographFilters(data,stats){
    const dist=stats||computeDistributions(data);
    const hasActiveFilter=Boolean(categoryFilter||authorFilter||degreeFilter||topic||timeStartBin||timeEndBin);
    if(el('cosmoFiltersReset'))el('cosmoFiltersReset').hidden=!hasActiveFilter;

    // 1. CATEGORY distribution bars
    const catHost=el('cosmoDistCategories');
    if(catHost){
      const catStats=CATEGORY_FILTERS.filter(c=>c.key).map(cfg=>({
        key:cfg.key,
        label:cfg.label,
        allCnt:dist.catAll.get(cfg.key)||0,
        matchCnt:dist.catMatch.get(cfg.key)||0,
      })).filter(c=>c.allCnt>0).sort((a,b)=>b.allCnt-a.allCnt);
      const maxCat=Math.max(1,...catStats.map(c=>c.allCnt));
      if(el('cosmoCatSummary'))el('cosmoCatSummary').textContent=`${catStats.length} 类`;
      if(catHost._builtData===data&&catHost._rows?.length===catStats.length){
        for(let i=0;i<catStats.length;i++){
          const c=catStats[i],row=catHost._rows[i];
          const active=categoryFilter===c.key;
          const matchPct=Math.round(c.matchCnt/maxCat*100);
          row.btn.classList.toggle('active',active);
          row.btn.setAttribute('aria-pressed',String(active));
          if(row.valEl)row.valEl.innerHTML=`${hasActiveFilter?`<b>${c.matchCnt}</b>/`:''}${c.allCnt}`;
          if(row.matchBar)row.matchBar.style.width=matchPct+'%';
        }
      }else{
        catHost.innerHTML=catStats.map(c=>{
          const active=categoryFilter===c.key;
          const allPct=Math.max(3,Math.round(c.allCnt/maxCat*100));
          const matchPct=Math.round(c.matchCnt/maxCat*100);
          return `<button type="button" class="cosmo-dist-row${active?' active':''}" data-cosmo-cat="${esc(c.key)}" aria-pressed="${active}">
            <div class="cosmo-dist-meta"><span class="cosmo-dist-name">${esc(c.label)}</span><span class="cosmo-dist-val">${hasActiveFilter?`<b>${c.matchCnt}</b>/`:''}${c.allCnt}</span></div>
            <div class="cosmo-dist-track"><i class="cosmo-bar-total" style="width:${allPct}%"></i><i class="cosmo-bar-match" style="width:${matchPct}%"></i></div>
          </button>`;
        }).join('');
        const btns=[...catHost.querySelectorAll('[data-cosmo-cat]')];
        catHost._rows=btns.map(btn=>{
          const k=btn.dataset.cosmoCat||'';
          btn.onclick=()=>{
            categoryFilter=categoryFilter===k?'':k;
            applyClientFilters();
          };
          return {btn,valEl:btn.querySelector?.('.cosmo-dist-val'),matchBar:btn.querySelector?.('.cosmo-bar-match')};
        });
        catHost._builtData=data;
      }
    }

    // 2. CLUSTER distribution bars
    const clusterHost=el('cosmoDistClusters');
    if(clusterHost){
      const clusters=data.clusters||[];
      const maxCl=Math.max(1,...clusters.map(c=>c.count||1));
      if(el('cosmoClusterSummary'))el('cosmoClusterSummary').textContent=`${clusters.length} 簇`;
      if(clusterHost._builtData===data&&clusterHost._rows?.length===clusters.length){
        for(let i=0;i<clusters.length;i++){
          const c=clusters[i],row=clusterHost._rows[i];
          const matchCnt=dist.clusterMatch.get(String(c.id))||0;
          const active=topic===c.id;
          const matchPct=Math.round(matchCnt/maxCl*100);
          row.btn.classList.toggle('active',active);
          row.btn.setAttribute('aria-pressed',String(active));
          if(row.valEl)row.valEl.innerHTML=`${hasActiveFilter?`<b>${matchCnt}</b>/`:''}${c.count}`;
          if(row.matchBar)row.matchBar.style.width=matchPct+'%';
        }
      }else{
        clusterHost.innerHTML=clusters.map(c=>{
          const matchCnt=dist.clusterMatch.get(String(c.id))||0;
          const active=topic===c.id;
          const allPct=Math.max(3,Math.round((c.count||0)/maxCl*100));
          const matchPct=Math.round(matchCnt/maxCl*100);
          return `<button type="button" class="cosmo-dist-row${active?' active':''}" data-cosmo-cluster="${esc(c.id)}" aria-pressed="${active}" style="--bar-color:${c.color}">
            <div class="cosmo-dist-meta"><span class="cosmo-dist-name"><em class="cosmo-dot" style="background:${c.color}"></em>${esc(c.label)}</span><span class="cosmo-dist-val">${hasActiveFilter?`<b>${matchCnt}</b>/`:''}${c.count}</span></div>
            <div class="cosmo-dist-track"><i class="cosmo-bar-total" style="width:${allPct}%"></i><i class="cosmo-bar-match cosmo-bar-colored" style="width:${matchPct}%"></i></div>
          </button>`;
        }).join('');
        const btns=[...clusterHost.querySelectorAll('[data-cosmo-cluster]')];
        clusterHost._rows=btns.map(btn=>{
          const cid=btn.dataset.cosmoCluster||'';
          btn.onclick=()=>{
            topic=topic===cid?'':cid;
            applyClientFilters();
          };
          return {btn,valEl:btn.querySelector?.('.cosmo-dist-val'),matchBar:btn.querySelector?.('.cosmo-bar-match')};
        });
        clusterHost._builtData=data;
      }
    }

    // 3. DEGREE vertical histogram
    const degHost=el('cosmoDistDegrees');
    if(degHost){
      const degStats=DEGREE_BUCKETS.map(b=>({
        ...b,
        allCnt:dist.degAll.get(b.key)||0,
        matchCnt:dist.degMatch.get(b.key)||0,
      }));
      const maxDeg=Math.max(1,...degStats.map(d=>d.allCnt));
      if(el('cosmoDegreeSummary'))el('cosmoDegreeSummary').textContent=degreeFilter?`已选 ${degreeFilter}`:'点击柱体筛选';
      if(degHost._builtData===data&&degHost._cols?.length===degStats.length){
        for(let i=0;i<degStats.length;i++){
          const b=degStats[i],col=degHost._cols[i];
          const active=degreeFilter===b.key;
          const matchH=b.allCnt?Math.max(3,Math.round(b.matchCnt/maxDeg*100)):0;
          col.btn.classList.toggle('active',active);
          col.btn.setAttribute('aria-pressed',String(active));
          if(col.cntEl)col.cntEl.textContent=String(b.matchCnt);
          if(col.matchBar)col.matchBar.style.height=matchH+'%';
        }
      }else{
        degHost.innerHTML=degStats.map(b=>{
          const active=degreeFilter===b.key;
          const allH=Math.max(6,Math.round(b.allCnt/maxDeg*100));
          const matchH=b.allCnt?Math.max(3,Math.round(b.matchCnt/maxDeg*100)):0;
          return `<button type="button" class="cosmo-deg-col${active?' active':''}" data-cosmo-deg="${esc(b.key)}" aria-pressed="${active}" title="关联度 ${b.label}：匹配 ${b.matchCnt} / 共 ${b.allCnt} 篇">
            <span class="cosmo-deg-cnt">${b.matchCnt}</span>
            <span class="cosmo-deg-bar-wrap"><i class="cosmo-deg-total" style="height:${allH}%"></i><i class="cosmo-deg-match" style="height:${matchH}%"></i></span>
            <span class="cosmo-deg-lbl">${esc(b.label)}</span>
          </button>`;
        }).join('');
        const btns=[...degHost.querySelectorAll('[data-cosmo-deg]')];
        degHost._cols=btns.map(btn=>{
          const k=btn.dataset.cosmoDeg||'';
          btn.onclick=()=>{
            degreeFilter=degreeFilter===k?'':k;
            applyClientFilters();
          };
          return {btn,cntEl:btn.querySelector?.('.cosmo-deg-cnt'),matchBar:btn.querySelector?.('.cosmo-deg-match')};
        });
        degHost._builtData=data;
      }
    }

    // 4. SOURCE / AUTHOR distribution bars
    const srcHost=el('cosmoDistSources');
    if(srcHost){
      const topSources=[...dist.srcMap.values()].sort((a,b)=>b.allCnt-a.allCnt).slice(0,6);
      const maxSrc=Math.max(1,...topSources.map(s=>s.allCnt));
      if(el('cosmoSourceSummary'))el('cosmoSourceSummary').textContent=`Top ${topSources.length}`;
      if(srcHost._builtData===data&&srcHost._rows?.length===topSources.length){
        for(let i=0;i<topSources.length;i++){
          const s=topSources[i],row=srcHost._rows[i];
          const active=authorFilter===s.name;
          const matchPct=Math.round(s.matchCnt/maxSrc*100);
          row.btn.classList.toggle('active',active);
          row.btn.setAttribute('aria-pressed',String(active));
          if(row.valEl)row.valEl.innerHTML=`${hasActiveFilter?`<b>${s.matchCnt}</b>/`:''}${s.allCnt}`;
          if(row.matchBar)row.matchBar.style.width=matchPct+'%';
        }
      }else{
        srcHost.innerHTML=topSources.map(s=>{
          const active=authorFilter===s.name;
          const allPct=Math.max(3,Math.round(s.allCnt/maxSrc*100));
          const matchPct=Math.round(s.matchCnt/maxSrc*100);
          return `<button type="button" class="cosmo-dist-row${active?' active':''}" data-cosmo-src="${esc(s.name)}" aria-pressed="${active}">
            <div class="cosmo-dist-meta"><span class="cosmo-dist-name">${esc(s.name)}</span><span class="cosmo-dist-val">${hasActiveFilter?`<b>${s.matchCnt}</b>/`:''}${s.allCnt}</span></div>
            <div class="cosmo-dist-track"><i class="cosmo-bar-total" style="width:${allPct}%"></i><i class="cosmo-bar-match" style="width:${matchPct}%"></i></div>
          </button>`;
        }).join('');
        const btns=[...srcHost.querySelectorAll('[data-cosmo-src]')];
        srcHost._rows=btns.map(btn=>{
          const s=btn.dataset.cosmoSrc||'';
          btn.onclick=()=>{
            authorFilter=authorFilter===s?'':s;
            applyClientFilters();
          };
          return {btn,valEl:btn.querySelector?.('.cosmo-dist-val'),matchBar:btn.querySelector?.('.cosmo-bar-match')};
        });
        srcHost._builtData=data;
      }
    }
  }
  function getTimelineBins(data,stats){
    if(stats?.bins)return stats.bins;
    return computeDistributions(data).bins;
  }
  function stopTimelinePlay(finalize=false){
    const wasPlaying=Boolean(timelineTimer);
    if(timelineTimer){clearInterval(timelineTimer);timelineTimer=null;}
    if(el('cosmoTimelinePlay')){el('cosmoTimelinePlay').textContent='▶';el('cosmoTimelinePlay').classList.remove('playing');}
    if(wasPlaying&&finalize&&current){
      renderClusterHalosAndAnchors(current);
      edgeRenderKey='';backdropReady=false;
      renderEdges();
      paint();
    }
  }
  function toggleTimelinePlay(){
    if(timelineTimer){stopTimelinePlay(true);return;}
    const bins=getTimelineBins(current);
    if(bins.length<2)return;
    let idx=timeEndBin?bins.findIndex(b=>b.bin===timeEndBin):0;
    if(idx<0||idx>=bins.length-1)idx=0;
    timeStartBin=bins[0].bin;
    timeEndBin=bins[idx].bin;
    hideTip();
    if(el('cosmoTimelinePlay')){el('cosmoTimelinePlay').textContent='⏸';el('cosmoTimelinePlay').classList.add('playing');}
    applyClientFilters(false,true);
    timelineTimer=setInterval(()=>{
      idx++;
      if(idx>=bins.length){stopTimelinePlay(true);return;}
      timeEndBin=bins[idx].bin;
      applyClientFilters(false,true);
    },220);
  }
  function timelineHeightPct(val,maxVal){
    if(!val||val<=0||!maxVal||maxVal<=0)return 0;
    // Log-balanced scaling so extreme recent months (e.g. 90k wire items) never flatten 2024–2026 H1 months to 1px
    return Math.max(8,Math.min(100,Math.round(Math.log1p(val)/Math.log1p(maxVal)*100)));
  }
  function hasNonTimeFilters(){
    return Boolean(query||topic||categoryFilter||authorFilter||degreeFilter);
  }
  function updateTimelineDomInPlace(data,stats){
    const chart=el('cosmoTimelineChart'),rangeLabel=el('cosmoTimelineRange'),clearBtn=el('cosmoTimelineClear');
    if(!chart)return;
    const bins=getTimelineBins(data,stats);
    if(!bins.length)return;
    const useArchive=!hasNonTimeFilters();
    const maxCnt=Math.max(1,...bins.map(b=>Math.max(b.archiveCnt||0,b.allCnt||0)));
    const hasRange=Boolean(timeStartBin||timeEndBin);
    if(clearBtn)clearBtn.hidden=!hasRange;
    const startLabel=timeStartBin||bins[0].bin;
    const endLabel=timeEndBin||bins[bins.length-1].bin;
    const inRangeBins=bins.filter(b=>(!timeStartBin||b.bin>=timeStartBin)&&(!timeEndBin||b.bin<=timeEndBin));
    const matchedTotal=inRangeBins.reduce((s,b)=>s+b.matchCnt,0);
    const archiveInRange=inRangeBins.reduce((s,b)=>s+Math.max(b.archiveCnt||0,b.allCnt||0),0);
    const headerCountText=useArchive&&archiveInRange>matchedTotal
      ?`全库 ${archiveInRange.toLocaleString()} 篇 · 图谱 ${matchedTotal.toLocaleString()} 篇`
      :`${matchedTotal.toLocaleString()} 篇`;
    if(rangeLabel){
      rangeLabel.innerHTML=`<strong>TIMELINE</strong> · 时间坐标轴 <span>${esc(startLabel)} — ${esc(endLabel)}</span> <em>(${headerCountText})</em>`;
    }
    if(chart._builtData===data&&chart._cols?.length===bins.length){
      for(let i=0;i<bins.length;i++){
        const b=bins[i],col=chart._cols[i],bin=b.bin;
        const inRange=(!timeStartBin||bin>=timeStartBin)&&(!timeEndBin||bin<=timeEndBin);
        col.btn.classList.toggle('in-range',inRange);
        col.btn.classList.toggle('out-range',!inRange);
        col.btn.classList.toggle('selected-range',Boolean(hasRange&&inRange));
        if(col.matchBar){
          const matchVal=useArchive?Math.max(b.archiveCnt||0,b.matchCnt||0):b.matchCnt;
          const matchH=inRange?timelineHeightPct(matchVal,maxCnt):0;
          col.matchBar.style.height=matchH+'%';
        }
      }
      return;
    }
    const binLookup=new Map(bins.map(b=>[b.bin,b]));
    chart.querySelectorAll('[data-time-bin]').forEach(btn=>{
      const bin=btn.dataset.timeBin||'';
      const b=binLookup.get(bin);
      if(!b)return;
      const inRange=(!timeStartBin||bin>=timeStartBin)&&(!timeEndBin||bin<=timeEndBin);
      btn.classList.toggle('in-range',inRange);
      btn.classList.toggle('out-range',!inRange);
      btn.classList.toggle('selected-range',Boolean(hasRange&&inRange));
      const matchBar=btn.querySelector('.cosmo-tbar-match');
      if(matchBar){
        const matchVal=useArchive?Math.max(b.archiveCnt||0,b.matchCnt||0):b.matchCnt;
        const matchH=inRange?timelineHeightPct(matchVal,maxCnt):0;
        matchBar.style.height=matchH+'%';
      }
    });
  }
  function renderCosmographTimeline(data,stats){
    const chart=el('cosmoTimelineChart'),rangeLabel=el('cosmoTimelineRange'),clearBtn=el('cosmoTimelineClear');
    if(!chart)return;
    const bins=getTimelineBins(data,stats);
    if(!bins.length){
      chart.innerHTML='<div class="cosmo-timeline-empty">暂无时间戳分布数据</div>';
      chart._builtData=null;chart._cols=null;
      return;
    }
    if(chart._builtData===data&&chart._cols?.length===bins.length){
      updateTimelineDomInPlace(data,stats);
      return;
    }
    const useArchive=!hasNonTimeFilters();
    const maxCnt=Math.max(1,...bins.map(b=>Math.max(b.archiveCnt||0,b.allCnt||0)));
    const hasRange=Boolean(timeStartBin||timeEndBin);
    if(clearBtn)clearBtn.hidden=!hasRange;
    const startLabel=timeStartBin||bins[0].bin;
    const endLabel=timeEndBin||bins[bins.length-1].bin;
    const inRangeBins=bins.filter(b=>(!timeStartBin||b.bin>=timeStartBin)&&(!timeEndBin||b.bin<=timeEndBin));
    const matchedTotal=inRangeBins.reduce((s,b)=>s+b.matchCnt,0);
    const archiveInRange=inRangeBins.reduce((s,b)=>s+Math.max(b.archiveCnt||0,b.allCnt||0),0);
    const headerCountText=useArchive&&archiveInRange>matchedTotal
      ?`全库 ${archiveInRange.toLocaleString()} 篇 · 图谱 ${matchedTotal.toLocaleString()} 篇`
      :`${matchedTotal.toLocaleString()} 篇`;
    if(rangeLabel){
      rangeLabel.innerHTML=`<strong>TIMELINE</strong> · 时间坐标轴 <span>${esc(startLabel)} — ${esc(endLabel)}</span> <em>(${headerCountText})</em>`;
    }
    const tickStep=Math.max(1,Math.ceil(bins.length/8));
    chart.innerHTML=`<div class="cosmo-time-bars" role="group" aria-label="按月份时间区间筛选">${bins.map((b,idx)=>{
      const inRange=(!timeStartBin||b.bin>=timeStartBin)&&(!timeEndBin||b.bin<=timeEndBin);
      const totalVal=Math.max(b.archiveCnt||0,b.allCnt||0);
      const matchVal=useArchive?Math.max(b.archiveCnt||0,b.matchCnt||0):b.matchCnt;
      const allH=timelineHeightPct(totalVal,maxCnt);
      const matchH=inRange?timelineHeightPct(matchVal,maxCnt):0;
      const showTick=idx===0||idx===bins.length-1||idx%tickStep===0;
      const tipText=b.archiveCnt&&b.archiveCnt>b.allCnt
        ?`${b.bin}：全库 ${b.archiveCnt.toLocaleString()} 篇（图谱加载 ${b.allCnt} / 匹配 ${b.matchCnt} 篇）`
        :`${b.bin}：匹配 ${b.matchCnt} / 共 ${b.allCnt} 篇`;
      return `<button type="button" class="cosmo-time-col${inRange?' in-range':' out-range'}${hasRange&&inRange?' selected-range':''}" data-time-bin="${esc(b.bin)}" title="${esc(tipText)}">
        <span class="cosmo-time-bar-box"><i class="cosmo-tbar-total" style="height:${allH}%"></i><i class="cosmo-tbar-match" style="height:${matchH}%"></i></span>
        <span class="cosmo-time-tick">${showTick?`<b>${esc(b.bin)}</b>`:'<i></i>'}</span>
      </button>`;
    }).join('')}</div>`;
    let dragStartBin='';
    const btns=[...chart.querySelectorAll('[data-time-bin]')];
    chart._cols=btns.map(btn=>{
      const bin=btn.dataset.timeBin||'';
      btn.onpointerdown=e=>{
        if(e.button!==0)return;
        stopTimelinePlay();
        dragStartBin=bin;
      };
      btn.onpointerenter=e=>{
        if(!dragStartBin||e.buttons!==1)return;
        const nextStart=dragStartBin<=bin?dragStartBin:bin;
        const nextEnd=dragStartBin<=bin?bin:dragStartBin;
        if(nextStart===timeStartBin&&nextEnd===timeEndBin)return;
        timeStartBin=nextStart;
        timeEndBin=nextEnd;
        if(!timelineDragFrame){
          timelineDragFrame=requestAnimationFrame(()=>{
            timelineDragFrame=0;
            applyClientFilters(false,true);
          });
        }
      };
      btn.onclick=()=>{
        stopTimelinePlay();
        if(timelineDragFrame){timelineDragFrame=0;}
        if(timeStartBin===bin&&timeEndBin===bin&&(!dragStartBin||dragStartBin===bin)){timeStartBin='';timeEndBin='';}
        else if(dragStartBin&&dragStartBin!==bin){
          timeStartBin=dragStartBin<=bin?dragStartBin:bin;
          timeEndBin=dragStartBin<=bin?bin:dragStartBin;
        }else{
          timeStartBin=bin;timeEndBin=bin;
        }
        dragStartBin='';
        applyClientFilters(false,false);
      };
      return {btn,matchBar:btn.querySelector?.('.cosmo-tbar-match')};
    });
    chart._builtData=data;
  }
  function renderListCardHtml(n){
    const cat=nodeCategory(n);
    const author=nodeAuthor(n)||'未知来源';
    const pubTime=n._pubTime||(n._pubTime=cleanTime(n.published_at||n.captured_at));
    const createdTime=n._createdTime||(n._createdTime=cleanTime(n.created_at||n.captured_at||n.published_at));
    const color=colors.get(n.cluster)||'#004E89';
    const entities=(n.entities||[]).slice(0,4);
    return `<article class="fl-list-card${n.id===selectedId?' selected':''}" data-list-doc="${n.id}">
      <div class="fl-card-top">
        <span class="fl-badge fl-badge-cat" style="--cat-color:${color}">${esc(cat)}</span>
        <span class="fl-card-author">${esc(author)}</span>
        ${n.has_article_html?'<span class="fl-badge fl-badge-html">图文精排</span>':''}
        ${n.embedding_pending?'<span class="fl-badge fl-badge-pending">向量索引中</span>':''}
        <span class="fl-card-times">发布 ${esc(pubTime)} · 整理 ${esc(createdTime)}</span>
      </div>
      <h4 class="fl-card-title"><a href="${articleHref(n.id)}" data-read-doc="${n.id}">${esc(n.title)}</a></h4>
      <p class="fl-card-preview">${esc(n.preview||'暂无摘要预览')}</p>
      <div class="fl-card-footer">
        <div class="fl-card-entities">${entities.map(e=>`<span class="fl-entity-chip">${esc(e.name||e.id||'')}</span>`).join('')}</div>
        <div class="fl-card-actions">
          <button type="button" class="secondary-button fl-btn-sm" data-inspect-doc="${n.id}">查看详情</button>
          <a class="primary-button fl-btn-sm" href="${articleHref(n.id)}" data-read-doc="${n.id}">阅读全文</a>
        </div>
      </div>
    </article>`;
  }
  function appendListBatch(){
    const box=el('financeListView');
    if(!box||listRenderedCount>=listSortedNodes.length)return;
    const grid=box.querySelector('.fl-list-grid');
    const slice=listSortedNodes.slice(listRenderedCount,listRenderedCount+LIST_PAGE_SIZE);
    listRenderedCount+=slice.length;
    if(grid&&typeof grid.insertAdjacentHTML==='function'){
      grid.insertAdjacentHTML('beforeend',slice.map(renderListCardHtml).join(''));
    }
    const moreWrap=box.querySelector('.fl-list-more-wrap');
    if(moreWrap){
      if(listRenderedCount>=listSortedNodes.length)moreWrap.remove();
      else{
        const btn=moreWrap.querySelector('#financeListLoadMore');
        if(btn)btn.textContent=`加载更多资料（已显示 ${listRenderedCount.toLocaleString()} / ${listSortedNodes.length.toLocaleString()} 篇）`;
      }
    }
  }
  function renderListView(data){
    const box=el('financeListView');
    if(!box||!data)return;
    listDirty=false;
    const matched=(data.nodes||[]).filter(n=>n.matched);
    const useCreated=sortOrder==='created';
    const sorted=[...matched].sort((a,b)=>{
      const keyA=useCreated?(a._createdTime||(a._createdTime=cleanTime(a.created_at||a.captured_at||a.published_at))):(a._pubTime||(a._pubTime=cleanTime(a.published_at||a.captured_at)));
      const keyB=useCreated?(b._createdTime||(b._createdTime=cleanTime(b.created_at||b.captured_at||b.published_at))):(b._pubTime||(b._pubTime=cleanTime(b.published_at||b.captured_at)));
      return keyB<keyA?-1:keyB>keyA?1:(b.id-a.id);
    });
    listSortedNodes=sorted;
    if(!sorted.length){
      listRenderedCount=0;
      box.innerHTML=`<div class="fl-list-empty">当前筛选条件下暂无匹配资料。可点击“清除筛选”查看全部 ${data.library_total||0} 篇资料。</div>`;
      return;
    }
    const firstBatch=sorted.slice(0,LIST_PAGE_SIZE);
    listRenderedCount=firstBatch.length;
    const hasMore=listRenderedCount<sorted.length;
    box.innerHTML=`<div class="fl-list-header"><span>共匹配 <strong>${sorted.length.toLocaleString()}</strong> 篇资料</span><span>按${useCreated?'最新整理':'最新发表'}排序</span></div><div class="fl-list-grid">${firstBatch.map(renderListCardHtml).join('')}</div>${hasMore?`<div class="fl-list-more-wrap"><button type="button" class="secondary-button fl-load-more-btn" id="financeListLoadMore">加载更多资料（已显示 ${listRenderedCount.toLocaleString()} / ${sorted.length.toLocaleString()} 篇）</button></div>`:''}`;
    if(!box._delegated){
      box._delegated=true;
      box.onclick=e=>{
        const moreBtn=e.target?.closest?.('#financeListLoadMore');
        if(moreBtn){e.preventDefault();appendListBatch();return;}
        const readLink=e.target?.closest?.('[data-read-doc]');
        if(readLink){e.stopPropagation();articleLink(e,Number(readLink.dataset.readDoc));return;}
        const inspectBtn=e.target?.closest?.('[data-inspect-doc]');
        if(inspectBtn){e.stopPropagation();selectArticle(Number(inspectBtn.dataset.inspectDoc));return;}
        const card=e.target?.closest?.('[data-list-doc]');
        if(card)selectArticle(Number(card.dataset.listDoc));
      };
      box.onscroll=()=>{
        if(listRenderedCount<listSortedNodes.length&&box.scrollTop+box.clientHeight>=box.scrollHeight-320){
          appendListBatch();
        }
      };
    }
  }
  function updateCountStatus(data){
    if(!data)return;
    let matchedCount=0;
    for(const n of (data.nodes||[]))if(n.matched)matchedCount++;
    const isFiltered=Boolean(data.filtered||topic||categoryFilter||authorFilter||degreeFilter||timeStartBin||timeEndBin);
    el('financeCount').textContent=`${data.library_total.toLocaleString()} 篇资料 · ${data.clusters.length} 个主题${isFiltered?` · 匹配 ${matchedCount.toLocaleString()} 篇`:''}${data.pending_count?` · ${data.pending_count} 篇资料等待文章图更新`:''}${data.refresh_error?' · 更新暂未完成，将自动重试':data.refreshing?' · 正在更新文章图':''}`;
  }
  function applyClientFilters(refit=false,timelineDragOnly=false){
    if(!current)return;
    for(const n of current.nodes){
      const baseMatched=n._serverMatched!==undefined?n._serverMatched:Boolean(n.matched);
      n._serverMatched=baseMatched;
      n.matched=baseMatched&&matchesCategoryAndAuthor(n);
    }
    const dist=computeDistributions(current);
    updateCountStatus(current);
    if(timelineDragOnly){
      updateTimelineDomInPlace(current,dist);
      renderCosmographFilters(current,dist);
      syncTopicLegendButtons();
    }else{
      renderFilters(current,dist);
    }
    if(nodeElements.length===current.nodes.length){
      const isPooled=displayNodes.length>LARGE_POOL_THRESHOLD;
      const nodesHost=el('financeNodes');
      const toPromote=[];
      for(const entry of nodeElements){
        const m=Boolean(entry.node.matched);
        if(entry.matched!==m){
          entry.matched=m;
          if(entry.el){
            entry.el.classList.toggle('muted',!m);
            if(!isPooled)entry.el.setAttribute('tabindex',m?'0':'-1');
          }
          if(!m&&entry.label&&entry.labelVisible){
            entry.label.setAttribute('visibility','hidden');
            entry.labelVisible=false;
            visibleLabelEntries.delete(entry);
          }
        }
        if(m&&entry.el)toPromote.push(entry.el);
      }
      if(!timelineDragOnly&&nodesHost&&toPromote.length>0&&toPromote.length<nodeElements.length&&toPromote.length<=1600&&typeof document!=='undefined'&&document.createDocumentFragment){
        const frag=document.createDocumentFragment();
        for(let i=0;i<toPromote.length;i++)frag.appendChild(toPromote[i]);
        nodesHost.appendChild(frag);
      }
      renderClusterHalosAndAnchors(current,dist);
      edgeRenderKey='';backdropReady=false;
      renderEdges();
      if(refit)fit();
      else if(viewMode==='graph')paint();
      else graphDirty=true;
    }else{
      if(refit)needsFit=true;
      draw(current);
    }
    listDirty=true;
    if(viewMode==='list')renderListView(current);
  }
  function fit(){
    if(!current?.nodes.length)return;closePicker();
    const matched=current.nodes.filter(n=>n.matched);
    if(matched.length>40){
      const xs=matched.map(n=>n.x*1000).sort((a,b)=>a-b),ys=matched.map(n=>n.y*1000).sort((a,b)=>a-b);
      const lo=Math.floor(matched.length*.045),hi=Math.max(lo+1,Math.ceil(matched.length*.955)-1);
      const left=xs[lo],right=xs[hi],top=ys[lo],bottom=ys[hi];
      const padLeft=(!filtersCollapsed&&size.width>760)?266:40;
      const padBottom=size.height>440?108:48;
      const usableW=Math.max(200,size.width-padLeft-36),usableH=Math.max(180,size.height-56-padBottom);
      const z=clamp(Math.min(usableW/Math.max(50,right-left),usableH/Math.max(50,bottom-top)));
      const centerX=padLeft+usableW/2,centerY=52+usableH/2;
      camera={z,x:centerX-(left+right)/2*z,y:centerY-(top+bottom)/2*z};
    }else{
      camera=fitView(matched,size.width,size.height);
    }
    needsFit=false;shapeScale=null;paint();
  }
  function closePicker(){if(el('financePick'))el('financePick').hidden=true;}
  function showPicker(nodes,point){
    hideTip();const box=el('financePick');box.hidden=false;
    box.style.left=Math.max(8,Math.min(size.width-370,point.x+14))+'px';box.style.top=Math.max(54,Math.min(size.height-285,point.y+14))+'px';
    box.innerHTML=`<header><strong>这里有 ${nodes.length} 篇文章</strong><button type="button" id="financePickClose" aria-label="关闭文章选择">×</button></header><div class="finance-pick-list">${nodes.map(n=>`<button type="button" data-pick-article="${n.id}"><i style="background:${colors.get(n.cluster)||'#5676B5'}"></i><span>${esc(n.title)}<small>${esc(nodeCategory(n))} · ${esc(n._pubTime||cleanTime(n.published_at||n.captured_at))}</small></span></button>`).join('')}</div><button type="button" id="financePickZoom">放大此处</button>`;
    box.querySelectorAll('[data-pick-article]').forEach(button=>button.onclick=()=>selectArticle(Number(button.dataset.pickArticle)));
    el('financePickClose').onclick=closePicker;el('financePickZoom').onclick=()=>{camera=zoomAt(camera,point,2.5);closePicker();paint();};
  }
  function ensureActiveLabelPool(){
    const host=el('financeActiveLabels');
    if(!host)return [];
    if(activeLabelPool.length===MAX_VISIBLE_LABELS&&host._poolReady)return activeLabelPool;
    if(typeof document!=='undefined'&&typeof document.createElementNS==='function'){
      host.innerHTML='';
      activeLabelPool=[];
      const frag=document.createDocumentFragment();
      for(let i=0;i<MAX_VISIBLE_LABELS;i++){
        const t=document.createElementNS('http://www.w3.org/2000/svg','text');
        t.setAttribute('class','finance-node-label');
        t.setAttribute('visibility','hidden');
        frag.appendChild(t);
        activeLabelPool.push(t);
      }
      host.appendChild(frag);
      host._poolReady=true;
    }else{
      host.innerHTML=Array.from({length:MAX_VISIBLE_LABELS},(_,i)=>`<text class="finance-node-label" data-label-slot="${i}" visibility="hidden"></text>`).join('');
      activeLabelPool=[...(host.querySelectorAll?.('text')||[])];
      host._poolReady=true;
    }
    activeLabelCount=0;
    return activeLabelPool;
  }
  function hidePooledLabels(fromIdx=0){
    for(let i=fromIdx;i<activeLabelCount;i++){
      const t=activeLabelPool[i];
      if(t)t.setAttribute('visibility','hidden');
    }
    activeLabelCount=Math.min(activeLabelCount,fromIdx);
  }
  function paintFocusPoolLabel(node){
    if(displayNodes.length<=LARGE_POOL_THRESHOLD)return;
    const pool=ensureActiveLabelPool();
    if(!pool.length)return;
    if(!node){
      if(camera.z<=.45){
        if(selectedId!==null){
          const sn=nodeMap.get(selectedId);
          if(sn&&sn.matched){paintFocusPoolLabel(sn);return;}
        }
        hidePooledLabels(0);
      }
      return;
    }
    const t=pool[0];
    if(!t)return;
    const r=Math.min(5.9,(3.1+Math.sqrt(camera.z)*1.55)/camera.z);
    const wx=node._wx!==undefined?node._wx:node.x*1000,wy=node._wy!==undefined?node._wy:node.y*1000;
    t.textContent=node._shortTitle||String(node.title||'').slice(0,12);
    t.setAttribute('font-size',11/camera.z);
    t.setAttribute('x',wx+r+4/camera.z);
    t.setAttribute('y',wy+3/camera.z);
    t.setAttribute('visibility','visible');
    if(activeLabelCount<1)activeLabelCount=1;
  }
  function clearHoverEdgeTimer(){
    if(hoverEdgeTimer){clearTimeout(hoverEdgeTimer);hoverEdgeTimer=null;}
  }
  function syncActiveEdgeHighlight(){
    const activeId=hoverId??selectedId;
    if(activeId===null||activeId===undefined){
      for(let i=0;i<edgeElements.length;i++)edgeElements[i].el.classList.remove('active');
      return;
    }
    const activeNode=nodeMap.get(activeId);
    const activeColor=colors.get(activeNode?.cluster)||'#004E89';
    for(let i=0;i<edgeElements.length;i++){
      const e=edgeElements[i];
      const isHit=e.edge.source===activeId||e.edge.target===activeId;
      e.el.classList.toggle('active',isHit);
      if(isHit)e.el.style.setProperty('--edge-active',activeColor);
    }
  }
  function scheduleHoverEdges(immediate=false){
    clearHoverEdgeTimer();
    if(immediate||displayNodes.length<=LARGE_POOL_THRESHOLD){
      renderEdges();
      syncActiveEdgeHighlight();
      return;
    }
    hoverEdgeTimer=setTimeout(()=>{
      hoverEdgeTimer=null;
      renderEdges();
      syncActiveEdgeHighlight();
    },45);
  }
  function paint(){if(frame)return;frame=requestAnimationFrame(()=>{frame=0;paintNow();});}
  function paintNow(){
    const vp=el('financeViewport');
    vp?.setAttribute('transform',`translate(${camera.x} ${camera.y}) scale(${camera.z})`);
    if(!current)return;
    // Fast GPU-composited path while the user is actively dragging or wheel-zooming the canvas.
    if(drag?.moved||wheelActive)return;
    const isLarge=displayNodes.length>50;
    const isPooled=displayNodes.length>LARGE_POOL_THRESHOLD;
    const r=isLarge?Math.min(5.9,(3.1+Math.sqrt(camera.z)*1.55)/camera.z):NODE_RADIUS/camera.z;
    if(shapeScale!==camera.z){
      vp?.style?.setProperty?.('--node-r',r+'px');
      vp?.style?.setProperty?.('--halo-r',(r+3.2/camera.z)+'px');
      vp?.style?.setProperty?.('--node-stroke',(1.15/camera.z).toFixed(2)+'px');
      vp?.style?.setProperty?.('--edge-stroke',(.75/camera.z).toFixed(2)+'px');
      if(!isLarge){
        for(const entry of nodeElements){
          const n=entry.node,df=degFactor(n);
          if(!entry.posInit){
            for(const circle of [entry.circle,entry.hit,entry.halo].filter(Boolean)){circle.setAttribute('cx',n.x*1000);circle.setAttribute('cy',n.y*1000);}
            entry.posInit=true;
          }
          entry.circle.setAttribute('r',r);
          if(entry.halo)entry.halo.setAttribute('r',r+(2.6*df)/camera.z);
          if(entry.hit)entry.hit.setAttribute('r',HIT_RADIUS/camera.z);
        }
      }
    }
    const occupied=new Set();
    if(shapeScale!==camera.z&&clusterAnchorEls.length){
      const placed=clusterAnchorEls.map((a,idx)=>({a,sx:a.cx*camera.z+camera.x,sy:a.cy*camera.z+camera.y,ox:a.cx*camera.z+camera.x,oy:a.cy*camera.z+camera.y,w:a.pillW||116,h:28,idx}));
      for(let iter=0;iter<16;iter++){
        for(let i=0;i<placed.length;i++){
          for(let j=i+1;j<placed.length;j++){
            const p=placed[i],q=placed[j];
            const minX=(p.w+q.w)/2+10,minY=31;
            const dx=q.sx-p.sx,dy=q.sy-p.sy;
            if(Math.abs(dx)<minX&&Math.abs(dy)<minY){
              const pushX=(minX-Math.abs(dx))*(dx>=0?1:-1)*.32;
              const pushY=(minY-Math.abs(dy))*(dy>0?1:dy<0?-1:(q.idx>p.idx?1:-1))*.58;
              if(Math.abs(dx)/minX>Math.abs(dy)/minY){p.sx-=pushX;q.sx+=pushX;}
              else{p.sy-=pushY;q.sy+=pushY;}
            }
          }
        }
      }
      for(const item of placed){
        const wx=(item.sx-camera.x)/camera.z,wy=(item.sy-camera.y)/camera.z;
        item.a.el.setAttribute('transform',`translate(${wx.toFixed(1)} ${wy.toFixed(1)}) scale(${1/camera.z})`);
        item.a.el.style.opacity=camera.z>3.2?'0.32':camera.z>1.8?'0.76':'0.96';
        if(item.a.leader){
          const dist=Math.hypot(item.sx-item.ox,item.sy-item.oy);
          item.a.leader.setAttribute('x2',((item.ox-item.sx)).toFixed(1));
          item.a.leader.setAttribute('y2',((item.oy-item.sy)).toFixed(1));
          item.a.leader.style.display=dist>16?'':'none';
        }
        const left=item.sx-item.w/2,top=item.sy-14;
        for(let gx=Math.floor(left/32);gx<=Math.floor((left+item.w)/32);gx++)
          for(let gy=Math.floor(top/16);gy<=Math.floor((top+28)/16);gy++)occupied.add(gx+':'+gy);
      }
    }
    const canShowAnyLabel=camera.z>.45||selectedId!==null||hoverId!==null;
    if(!canShowAnyLabel){
      if(isPooled){
        hidePooledLabels(0);
      }else{
        for(const entry of visibleLabelEntries){
          if(entry.label)entry.label.setAttribute('visibility','hidden');
          entry.labelVisible=false;
        }
        visibleLabelEntries.clear();
      }
      shapeScale=camera.z;
      return;
    }
    const candidates=camera.z>.68?nodeElements:(()=>{
      const list=[...hubNodeElements];
      if(selectedId!==null){const se=nodeEntryMap.get(selectedId);if(se&&!se.isHub)list.unshift(se);}
      if(hoverId!==null&&hoverId!==selectedId){const he=nodeEntryMap.get(hoverId);if(he&&!he.isHub)list.unshift(he);}
      return list;
    })();
    const pointCells=new Map();
    if(camera.z>.68||!isLarge){
      const minVx=-24,maxVx=size.width+24,minVy=24,maxVy=size.height+24;
      for(const n of displayNodes){
        if(!n.matched)continue;
        const x=(n._wx!==undefined?n._wx:n.x*1000)*camera.z+camera.x;
        if(x<minVx||x>maxVx)continue;
        const y=(n._wy!==undefined?n._wy:n.y*1000)*camera.z+camera.y;
        if(y<minVy||y>maxVy)continue;
        const key=Math.floor(x/32)+':'+Math.floor(y/32);
        if(!pointCells.has(key))pointCells.set(key,[]);
        pointCells.get(key).push({id:n.id,x,y});
      }
    }
    const fontSz=11/camera.z,offsetX=r+4/camera.z,offsetY=3/camera.z;
    if(isPooled){
      const pool=ensureActiveLabelPool();
      let placedLabels=0;
      const poolCap=Math.min(MAX_VISIBLE_LABELS,pool.length);
      for(const entry of candidates){
        if(placedLabels>=poolCap)break;
        const n=entry.node;
        if(!n.matched)continue;
        const isFocus=n.id===selectedId||n.id===hoverId;
        const eligible=isFocus||camera.z>.68||(entry.isHub&&camera.z>.45);
        if(!eligible)continue;
        const wx=n._wx!==undefined?n._wx:n.x*1000,wy=n._wy!==undefined?n._wy:n.y*1000;
        const x=wx*camera.z+camera.x,y=wy*camera.z+camera.y,w=n._labelW||110;
        if(x<=5||x>=size.width-w-10||y<=48||y>=size.height-28)continue;
        const box={x:x+10,y:y-10,w,h:16},cells=[];
        let cellBlocked=false;
        for(let a=Math.floor(box.x/32);a<=Math.floor((box.x+w)/32)&&!cellBlocked;a++){
          for(let b=Math.floor(box.y/16);b<=Math.floor((box.y+16)/16);b++){
            const k=a+':'+b;
            if(occupied.has(k)){cellBlocked=true;break;}
            cells.push(k);
          }
        }
        if(cellBlocked&&!isFocus)continue;
        let coversPoint=false;
        if(!isFocus&&pointCells.size){
          for(let a=Math.floor((box.x-8)/32);a<=Math.floor((box.x+w+8)/32)&&!coversPoint;a++){
            for(let b=Math.floor((box.y-8)/32);b<=Math.floor((box.y+box.h+8)/32);b++){
              coversPoint=(pointCells.get(a+':'+b)||[]).some(point=>point.id!==n.id&&Math.hypot(point.x-Math.max(box.x,Math.min(box.x+w,point.x)),point.y-Math.max(box.y,Math.min(box.y+box.h,point.y)))<8);
            }
          }
        }
        if(isFocus||(!cellBlocked&&!coversPoint)){
          const t=pool[placedLabels];
          t.textContent=n._shortTitle||String(n.title||'').slice(0,12);
          t.setAttribute('font-size',fontSz);
          t.setAttribute('x',wx+offsetX);
          t.setAttribute('y',wy+offsetY);
          t.setAttribute('visibility','visible');
          cells.forEach(k=>occupied.add(k));
          placedLabels++;
        }
      }
      hidePooledLabels(placedLabels);
      activeLabelCount=placedLabels;
      shapeScale=camera.z;
      return;
    }
    const nextVisible=new Set();
    let placedLabels=0;
    for(const entry of candidates){
      const n=entry.node;
      if(!n.matched){
        if(entry.label&&entry.labelVisible){entry.label.setAttribute('visibility','hidden');entry.labelVisible=false;}
        continue;
      }
      const isFocus=n.id===selectedId||n.id===hoverId;
      const eligible=isFocus||camera.z>.68||(entry.isHub&&camera.z>.45);
      if(!eligible||(!isFocus&&placedLabels>=MAX_VISIBLE_LABELS)){
        if(entry.label&&entry.labelVisible){entry.label.setAttribute('visibility','hidden');entry.labelVisible=false;}
        continue;
      }
      const wx=n._wx!==undefined?n._wx:n.x*1000,wy=n._wy!==undefined?n._wy:n.y*1000;
      const x=wx*camera.z+camera.x,y=wy*camera.z+camera.y,w=n._labelW||110;
      if(x<=5||x>=size.width-w-10||y<=48||y>=size.height-28){
        if(entry.label&&entry.labelVisible){entry.label.setAttribute('visibility','hidden');entry.labelVisible=false;}
        continue;
      }
      const box={x:x+10,y:y-10,w,h:16},cells=[];
      let cellBlocked=false;
      for(let a=Math.floor(box.x/32);a<=Math.floor((box.x+w)/32)&&!cellBlocked;a++){
        for(let b=Math.floor(box.y/16);b<=Math.floor((box.y+16)/16);b++){
          const k=a+':'+b;
          if(occupied.has(k)){cellBlocked=true;break;}
          cells.push(k);
        }
      }
      if(cellBlocked&&!isFocus){
        if(entry.label&&entry.labelVisible){entry.label.setAttribute('visibility','hidden');entry.labelVisible=false;}
        continue;
      }
      let coversPoint=false;
      if(!isFocus&&pointCells.size){
        for(let a=Math.floor((box.x-8)/32);a<=Math.floor((box.x+w+8)/32)&&!coversPoint;a++){
          for(let b=Math.floor((box.y-8)/32);b<=Math.floor((box.y+box.h+8)/32);b++){
            coversPoint=(pointCells.get(a+':'+b)||[]).some(point=>point.id!==n.id&&Math.hypot(point.x-Math.max(box.x,Math.min(box.x+w,point.x)),point.y-Math.max(box.y,Math.min(box.y+box.h,point.y)))<8);
          }
        }
      }
      const show=isFocus||(!cellBlocked&&!coversPoint);
      if(show&&entry.label){
        entry.label.setAttribute('font-size',fontSz);
        entry.label.setAttribute('x',wx+offsetX);
        entry.label.setAttribute('y',wy+offsetY);
        if(!entry.labelVisible){entry.label.setAttribute('visibility','visible');entry.labelVisible=true;}
        nextVisible.add(entry);
        cells.forEach(k=>occupied.add(k));
        placedLabels++;
      }else if(entry.label&&entry.labelVisible){
        entry.label.setAttribute('visibility','hidden');
        entry.labelVisible=false;
      }
    }
    for(const entry of visibleLabelEntries){
      if(!nextVisible.has(entry)&&entry.label&&entry.labelVisible){
        entry.label.setAttribute('visibility','hidden');
        entry.labelVisible=false;
      }
    }
    visibleLabelEntries=nextVisible;
    shapeScale=camera.z;
  }
  function hideTip(){
    if(tipPinned)return;
    const prevHover=hoverId;
    hoverId=null;
    el('financeTip').hidden=true;
    el('financeTip').classList.remove('pinned');
    if(displayNodes.length>LARGE_POOL_THRESHOLD){
      paintFocusPoolLabel(null);
    }else if(prevHover!==null&&camera.z<=.45&&prevHover!==selectedId){
      const entry=nodeEntryMap.get(prevHover);
      if(entry?.label&&entry.labelVisible){
        entry.label.setAttribute('visibility','hidden');
        entry.labelVisible=false;
        visibleLabelEntries.delete(entry);
      }
    }
    scheduleHoverEdges();
  }
  function showTip(n){
    if(tipPinned||drag?.moved||!n.matched)return;
    const prevHover=hoverId;
    hoverId=n.id;
    el('financeTip').innerHTML=`<strong>${esc(n.title)}</strong><span>${esc(nodeCategory(n))} · ${esc(nodeAuthor(n)||n.source_name||'')} · ${esc(n._pubTime||cleanTime(n.published_at||n.captured_at))}</span><p>${esc(n.preview)}</p>`;
    el('financeTip').hidden=false;
    if(displayNodes.length>LARGE_POOL_THRESHOLD){
      paintFocusPoolLabel(n);
    }else{
      if(prevHover!==null&&prevHover!==n.id&&prevHover!==selectedId&&camera.z<=.45){
        const prevEntry=nodeEntryMap.get(prevHover);
        if(prevEntry?.label&&prevEntry.labelVisible){
          prevEntry.label.setAttribute('visibility','hidden');
          prevEntry.labelVisible=false;
          visibleLabelEntries.delete(prevEntry);
        }
      }
      const entry=nodeEntryMap.get(n.id);
      if(entry?.label&&!entry.labelVisible){
        const isLarge=displayNodes.length>50;
        const r=isLarge?Math.min(5.9,(3.1+Math.sqrt(camera.z)*1.55)/camera.z):NODE_RADIUS/camera.z;
        const wx=n._wx!==undefined?n._wx:n.x*1000,wy=n._wy!==undefined?n._wy:n.y*1000;
        entry.label.setAttribute('font-size',11/camera.z);
        entry.label.setAttribute('x',wx+r+4/camera.z);
        entry.label.setAttribute('y',wy+3/camera.z);
        entry.label.setAttribute('visibility','visible');
        entry.labelVisible=true;
        visibleLabelEntries.add(entry);
      }
    }
    scheduleHoverEdges();
  }
  function showEdgeTip(edge,pin=false){
    if(drag?.moved)return;
    if(pin)tipPinned=true;
    el('financeTip').classList.toggle('pinned',tipPinned);
    const a=nodeMap.get(edge.source),b=nodeMap.get(edge.target);
    const targets=edge.targets?.length?edge.targets:[{id:edge.entity_id,name:edge.entity_name,type:edge.entity_type}];
    const snippet=(n,target,side)=>{const proofs=target[side+'_evidence']||(n.entities||[]).find(e=>e.id===target.id)?.evidence||[];
      return `<section><span>${esc(n.title)}</span>${proofs.map(proof=>`<p>${esc(proof.context||proof.text||'')}</p>`).join('')}</section>`;};
    el('financeTip').innerHTML=`<strong>共同投资标的：${esc(edge.entity_name)}</strong><p>按资料时间相邻连接，不表示因果或买卖建议。</p>${targets.map(target=>`<h4>${esc(target.name)}</h4>${snippet(a,target,'source')}${snippet(b,target,'target')}`).join('')}`;el('financeTip').hidden=false;
  }
  function paintBackdrop(){
    backdropElements.forEach((path,index)=>path.setAttribute('d',backdropEdges.slice(index*400,(index+1)*400).map(e=>e._path||(e._path=edgePath(nodeMap.get(e.source),nodeMap.get(e.target),e.slot,e.parallelCount,1))).join(' ')));
  }
  function renderEdges(){
    if(!current)return;const focus=selectedId??hoverId,key=edgeMode+':'+focus;if(edgeRenderKey===key)return;edgeRenderKey=key;
    let visible=[];
    if(edgeMode==='focus'){
      if(focus!==null&&focus!==undefined){
        visible=(edgesByNode.get(focus)||[]).filter(e=>nodeMap.get(e.source)?.matched&&nodeMap.get(e.target)?.matched);
      }
      el('financeEdgeCount').textContent=`${visible.length.toLocaleString()} 条投资标的关联`;
    }else if(edgeMode==='all'){
      if(!backdropReady){
        visible=preparedEdges.filter(e=>nodeMap.get(e.source)?.matched&&nodeMap.get(e.target)?.matched);
        el('financeEdgeCount').textContent=`${visible.length.toLocaleString()} 条投资标的关联`;
      }else{
        visible=backdropEdges;
      }
    }else{
      el('financeEdgeCount').textContent='0 条投资标的关联';
    }
    // Every curve is drawn; batch the overview paths on any >50 node graph so filtering or timeline playback never dumps hundreds of interactive Bezier hit-targets into the DOM.
    const batched=edgeMode==='all'&&(displayNodes.length>50||backdropReady||visible.length>1000);
    if(batched&&!backdropReady){
      backdropEdges=visible;
      const neededPaths=Math.ceil(visible.length/400);
      if(backdropElements.length!==neededPaths){
        el('financeEdgeBackdrop').innerHTML=Array.from({length:neededPaths},()=>'<path class="finance-edge"/>').join('');
        backdropElements=[...el('financeEdgeBackdrop').querySelectorAll('path')];
      }
      backdropReady=true;
      paintBackdrop();
    }
    if(!batched&&(backdropReady||backdropElements.length)){el('financeEdgeBackdrop').innerHTML='';backdropEdges=[];backdropElements=[];backdropReady=false;}
    const interactive=batched?(focus!==null&&focus!==undefined?(edgesByNode.get(focus)||[]).filter(e=>nodeMap.get(e.source)?.matched&&nodeMap.get(e.target)?.matched):[]):visible;
    if(!interactive.length&&!edgeElements.length){
      if(el('financeEdges').innerHTML!=='')el('financeEdges').innerHTML='';
      return;
    }
    el('financeEdges').innerHTML=interactive.map((e,index)=>`<g class="finance-edge-group${e.source===focus||e.target===focus?' focused':''}" data-edge="${index}" tabindex="0" role="button" aria-label="共同投资标的：${esc(e.entity_name)}"><title>共同投资标的：${esc(e.entity_name)}</title><path class="finance-edge"/><path class="finance-edge-hit"/></g>`).join('');
    edgeElements=[...el('financeEdges').querySelectorAll('[data-edge]')].map(group=>{const edge=interactive[Number(group.dataset.edge)],paths=[...group.querySelectorAll('path')];const path=edge._path||(edge._path=edgePath(nodeMap.get(edge.source),nodeMap.get(edge.target),edge.slot,edge.parallelCount,1));paths.forEach(p=>p.setAttribute('d',path));
      if(focus!==null)group.style.setProperty('--edge-active',colors.get(nodeMap.get(focus)?.cluster)||'#2563eb');
      group.onpointerenter=()=>{group.classList.add('active');showEdgeTip(edge);};group.onfocus=group.onpointerenter;
      group.onpointerleave=()=>{group.classList.remove('active');if(!tipPinned)el('financeTip').hidden=true;};group.onblur=group.onpointerleave;
      group.onclick=e=>{e.preventDefault();showEdgeTip(edge,true);};group.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();showEdgeTip(edge,true);}};return {el:group,edge,paths};});
  }
  function renderDetails(d,pending=false){
    const topicName=current?.clusters.find(c=>c.id===d.cluster)?.label;
    const category=d.category_label||kinds[d.document_type]||'财经资料';
    const tags=[...new Set([category,...(d.tags||[]),topicName].filter(Boolean))];
    const published=cleanTime(d.published_at||d.captured_at);
    const created=cleanTime(d.created_at||d.captured_at||d.published_at);
    const authorOrSource=d.author||d.source_name||'—';
    el('financeDetails').innerHTML=`<header><h3>文章信息</h3><span class="finance-detail-category">${esc(category)}</span></header><div class="finance-details-content"><h4>${esc(d.title)}</h4><div class="finance-detail-tags">${tags.map(t=>`<span>${esc(t)}</span>`).join('')}</div><dl><dt>发布时间</dt><dd>${esc(published)}</dd><dt>整理时间</dt><dd>${esc(created)}</dd><dt>来源</dt><dd>${esc(authorOrSource)}</dd></dl><h5>${d.summary_kind==='summary'?'摘要':'内容摘录'}</h5><div class="finance-detail-summary">${pending?esc('正在读取文章信息…'):renderMarkdown(d.summary||d.preview||'暂无正文')}</div><div class="finance-detail-actions"><a id="financeReadArticle" class="primary-button" href="${articleHref(d.id)}">阅读文章</a>${/^https?:\/\//.test(d.source_url||'')?`<a href="${esc(d.source_url)}" target="_blank" rel="noreferrer">原始出处</a>`:''}</div></div>`;
    el('financeReadArticle').onclick=e=>articleLink(e,d.id);
  }
  async function selectArticle(id){
    tipPinned=false;closePicker();
    const prevSelected=selectedId;
    selectedId=id;const token=++selectionSerial;hideTip();
    if(prevSelected!==null&&prevSelected!==id){
      const prevEntry=nodeEntryMap.get(prevSelected);
      if(prevEntry){
        prevEntry.el?.classList.remove('selected');
        if(camera.z<=.45&&prevEntry.label&&prevEntry.labelVisible){
          prevEntry.label.setAttribute('visibility','hidden');
          prevEntry.labelVisible=false;
          visibleLabelEntries.delete(prevEntry);
        }
      }
    }
    const selEntry=nodeEntryMap.get(id);
    if(selEntry){
      selEntry.el?.classList.add('selected');
      if(displayNodes.length>LARGE_POOL_THRESHOLD){
        paintFocusPoolLabel(selEntry.node);
      }else if(selEntry.label&&!selEntry.labelVisible){
        const isLarge=displayNodes.length>50;
        const r=isLarge?Math.min(5.9,(3.1+Math.sqrt(camera.z)*1.55)/camera.z):NODE_RADIUS/camera.z;
        const n=selEntry.node,wx=n._wx!==undefined?n._wx:n.x*1000,wy=n._wy!==undefined?n._wy:n.y*1000;
        selEntry.label.setAttribute('font-size',11/camera.z);
        selEntry.label.setAttribute('x',wx+r+4/camera.z);
        selEntry.label.setAttribute('y',wy+3/camera.z);
        selEntry.label.setAttribute('visibility','visible');
        selEntry.labelVisible=true;
        visibleLabelEntries.add(selEntry);
      }
    }
    scheduleHoverEdges(true);
    if(viewMode==='list'){
      const box=el('financeListView');
      box?.querySelectorAll('.fl-list-card.selected').forEach(c=>c.classList.remove('selected'));
      box?.querySelector(`[data-list-doc="${id}"]`)?.classList.add('selected');
    }
    const node=nodeMap.get(id);
    if(detailCache.has(id)){
      renderDetails({...node,...detailCache.get(id)});
      return;
    }
    if(node)renderDetails(node,true);
    try{
      const d=await get('/api/finance-library/'+id);
      detailCache.set(id,d);
      if(token!==selectionSerial)return;
      renderDetails({...node,...d});
    }
    catch(error){if(token===selectionSerial)el('financeDetails').innerHTML=`<header><h3>文章信息</h3></header><p class="finance-details-empty">${esc(error.message)}</p>`;}
  }
  function renderClusterHalosAndAnchors(data,stats){
    const defs=el('financeSvgDefs'),halos=el('financeDensityHalos'),anchors=el('financeClusterAnchors');
    if(!defs||!halos||!anchors)return;
    if(anchors._builtData===data&&anchors._cache?.length){
      const counts=stats?.clusterMatch||computeDistributions(data).clusterMatch;
      const hasActiveFilter=Boolean(data.filtered||topic||categoryFilter||authorFilter||degreeFilter||timeStartBin||timeEndBin);
      for(const item of anchors._cache){
        const cnt=counts.get(String(item.c.id))||0;
        const total=Math.max(1,item.c.count||cnt||1);
        const visible=cnt>=3;
        if(item.haloEl){
          item.haloEl.style.display=visible?'':'none';
          item.haloEl.style.opacity=hasActiveFilter?String(Math.max(0.3,Math.min(1,0.3+0.7*(cnt/total)))):String(1);
        }
        item.anchorEl.style.display=visible?'':'none';
        item.anchorEl.classList.toggle('active',topic===item.c.id);
        if(item.textEl){
          const labelText=`${item.c.label} · ${cnt}`;
          item.textEl.textContent=labelText;
        }
      }
      halos.style.display=showContours?'':'none';
      anchors.style.display=showContours?'':'none';
      return;
    }
    const byCluster=new Map();
    for(const n of data.nodes){
      if(!byCluster.has(n.cluster))byCluster.set(n.cluster,[]);
      byCluster.get(n.cluster).push(n);
    }
    const defsHtml=[],halosHtml=[],anchorsHtml=[],builtClusters=[];
    for(const c of data.clusters){
      const gradId=`flHaloGrad_${c.id}`;
      defsHtml.push(`<radialGradient id="${gradId}" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="${c.color}" stop-opacity="0.22"/><stop offset="55%" stop-color="${c.color}" stop-opacity="0.09"/><stop offset="100%" stop-color="${c.color}" stop-opacity="0"/></radialGradient>`);
      const allPts=byCluster.get(c.id)||[];
      if(allPts.length<3)continue;
      let matchCnt=0;
      for(let i=0;i<allPts.length;i++)if(allPts[i].matched)matchCnt++;
      const xs=allPts.map(p=>p.x*1000).sort((a,b)=>a-b),ys=allPts.map(p=>p.y*1000).sort((a,b)=>a-b);
      const trim=Math.floor(allPts.length*.1);
      const coreX=xs.slice(trim,xs.length-trim||xs.length),coreY=ys.slice(trim,ys.length-trim||ys.length);
      const cx=coreX.reduce((s,v)=>s+v,0)/coreX.length,cy=coreY.reduce((s,v)=>s+v,0)/coreY.length;
      const stdX=Math.sqrt(coreX.reduce((s,v)=>s+(v-cx)**2,0)/coreX.length)||45;
      const stdY=Math.sqrt(coreY.reduce((s,v)=>s+(v-cy)**2,0)/coreY.length)||45;
      const rx=Math.max(52,Math.min(235,stdX*1.48)),ry=Math.max(46,Math.min(215,stdY*1.48));
      const hideStyle=matchCnt<3?' style="display:none"':'';
      halosHtml.push(`<g class="fl-cluster-halo" data-cluster-halo="${esc(c.id)}"${hideStyle}><ellipse cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" rx="${(rx*1.28).toFixed(1)}" ry="${(ry*1.28).toFixed(1)}" fill="url(#${gradId})"/><ellipse class="fl-contour-ring" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" rx="${(rx*.92).toFixed(1)}" ry="${(ry*.92).toFixed(1)}" fill="none" stroke="${c.color}" stroke-opacity="0.22" stroke-dasharray="4 4"/><ellipse class="fl-contour-inner" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" rx="${(rx*.52).toFixed(1)}" ry="${(ry*.52).toFixed(1)}" fill="${c.color}" fill-opacity="0.06" stroke="${c.color}" stroke-opacity="0.16"/></g>`);
      const labelText=`${c.label} · ${matchCnt}`;
      const pillW=Math.max(98,`${c.label} · ${allPts.length}`.length*11+24);
      const isFocused=topic===c.id;
      anchorsHtml.push(`<g class="finance-cluster-anchor${isFocused?' active':''}" data-cluster-anchor="${esc(c.id)}" data-cx="${cx.toFixed(1)}" data-cy="${cy.toFixed(1)}" data-pw="${pillW.toFixed(1)}" transform="translate(${cx.toFixed(1)} ${cy.toFixed(1)})" role="button" tabindex="0" aria-label="聚焦主题：${esc(labelText)}" style="--cluster-color:${c.color}${matchCnt<3?';display:none':''}"><line class="fl-anchor-leader" x1="0" y1="0" x2="0" y2="0" stroke="${c.color}" stroke-opacity="0.45" stroke-dasharray="2.5 2.5" stroke-width="1.2" style="display:none"/><rect x="${(-pillW/2).toFixed(1)}" y="-13" width="${pillW.toFixed(1)}" height="26" rx="13"/><circle cx="${(-pillW/2+13).toFixed(1)}" cy="0" r="4.5" fill="${c.color}"/><text x="5" y="4" text-anchor="middle">${esc(labelText)}</text></g>`);
      builtClusters.push(c);
    }
    defs.innerHTML=defsHtml.join('');defs._builtData=data;
    halos.innerHTML=halosHtml.join('');
    anchors.innerHTML=anchorsHtml.join('');
    halos.style.display=showContours?'':'none';
    anchors.style.display=showContours?'':'none';
    const haloEls=[...(halos.querySelectorAll?.('[data-cluster-halo]')||[])];
    const anchorGroups=[...anchors.querySelectorAll('[data-cluster-anchor]')];
    clusterAnchorEls=anchorGroups.map(g=>{
      const id=g.dataset.clusterAnchor;
      g.onclick=e=>{e.preventDefault();e.stopPropagation();topic=topic===id?'':id;applyClientFilters();};
      g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();topic=topic===id?'':id;applyClientFilters();}};
      return {el:g,cx:Number(g.dataset.cx),cy:Number(g.dataset.cy),pillW:Number(g.dataset.pw)||116,leader:g.querySelector('.fl-anchor-leader')};
    });
    if(anchorGroups.length===builtClusters.length){
      anchors._builtData=data;
      anchors._cache=builtClusters.map((c,i)=>({c,haloEl:haloEls[i]||null,anchorEl:anchorGroups[i],textEl:anchorGroups[i].querySelector?.('text')||null}));
    }
    shapeScale=null;
  }
  function draw(data){
    prepareNodes(data);
    colors=new Map(data.clusters.map(c=>[c.id,c.color]));displayNodes=data.nodes;nodeMap=new Map(data.nodes.map(n=>[n.id,n]));
    renderClusterHalosAndAnchors(data);
    preparedEdges=parallelEdges(data.edges.filter(e=>e.kind==='shared_entity'));
    edgesByNode=new Map();
    for(const e of preparedEdges){
      const a=nodeMap.get(e.source),b=nodeMap.get(e.target);
      if(a&&b)e._path=edgePath(a,b,e.slot,e.parallelCount,1);
      if(!edgesByNode.has(e.source))edgesByNode.set(e.source,[]);
      if(!edgesByNode.has(e.target))edgesByNode.set(e.target,[]);
      edgesByNode.get(e.source).push(e);
      if(e.target!==e.source)edgesByNode.get(e.target).push(e);
    }
    clearHoverEdgeTimer();
    edgeRenderKey='';backdropReady=false;el('financeEdgeBackdrop').innerHTML='';backdropEdges=[];backdropElements=[];renderEdges();
    const isLarge=data.nodes.length>50;
    const isPooled=data.nodes.length>LARGE_POOL_THRESHOLD;
    el('financeNodes').classList?.toggle?.('large-graph',isLarge);
    const ordered=[...data.nodes].sort((a,b)=>Number(a.matched)-Number(b.matched)||a.degree-b.degree||a.id-b.id);
    nodeEntryMap=new Map();
    visibleLabelEntries=new Set();
    if(isPooled){
      // Render flat <circle> points only (zero <text> elements in #financeNodes, zero 4*N querySelector calls,
      // zero per-node listeners; pointer interactions use the O(1) spatial grid on <svg> and pooled labels).
      el('financeNodes').innerHTML=ordered.map(n=>{
        const isHub=(n.degree||0)>=10;
        return `<circle class="finance-node finance-node-dot${n.matched?'':' muted'}${n.id===selectedId?' selected':''}${n.embedding_pending?' pending':''}${isHub?' hub-node':''}" data-document="${n.id}" cx="${n._wx}" cy="${n._wy}" style="--node-color:${colors.get(n.cluster)||'#6E7781'}"/>`;
      }).join('');
      hidePooledLabels(0);
      const rawChildren=el('financeNodes').children;
      const domEls=(rawChildren&&rawChildren.length===ordered.length)?Array.from(rawChildren):[...el('financeNodes').querySelectorAll('[data-document]')];
      nodeElements=[];
      for(let i=0;i<ordered.length;i++){
        const n=ordered[i];
        const nodeEl=domEls[i]||null;
        const entry={el:nodeEl,node:n,matched:Boolean(n.matched),isHub:(n.degree||0)>=10,posInit:true,labelVisible:false,halo:null,circle:nodeEl,hit:null,label:null};
        nodeEntryMap.set(n.id,entry);
        nodeElements.push(entry);
      }
      nodeElements.sort((a,b)=>b.node.degree-a.node.degree||a.node.id-b.node.id);
    }else{
      if(activeLabelCount>0)hidePooledLabels(0);
      el('financeNodes').innerHTML=ordered.map(n=>{
        const deg=n.degree||0;
        const isHub=deg>=(isLarge?10:6);
        const wx=n._wx,wy=n._wy;
        return `<a class="finance-node${n.matched?'':' muted'}${n.id===selectedId?' selected':''}${n.embedding_pending?' pending':''}${isHub?' hub-node':''}" href="${articleHref(n.id)}" data-document="${n.id}" aria-label="查看文章信息：${esc(n.title)}" tabindex="${n.matched?0:-1}" style="--node-color:${colors.get(n.cluster)||'#6E7781'}">${isHub?`<circle class="finance-node-halo" cx="${wx}" cy="${wy}"/>`:''}<circle class="finance-node-dot" cx="${wx}" cy="${wy}"/>${isLarge?'':`<circle class="finance-node-hit" cx="${wx}" cy="${wy}"/>`}<text class="finance-node-label" visibility="hidden">${esc(n._shortTitle)}</text></a>`;
      }).join('');
      nodeElements=[...el('financeNodes').querySelectorAll('[data-document]')].map(a=>{
        const n=nodeMap.get(Number(a.dataset.document));a.onclick=e=>{if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();return selectArticle(n.id);};a.onpointerenter=()=>showTip(n);a.onpointerleave=hideTip;a.onfocus=()=>showTip(n);a.onblur=hideTip;
        const entry={el:a,node:n,matched:Boolean(n.matched),isHub:(n.degree||0)>=10,posInit:false,labelVisible:false,halo:a.querySelector('.finance-node-halo'),circle:a.querySelector('.finance-node-dot'),hit:a.querySelector('.finance-node-hit'),label:a.querySelector('text')};
        nodeEntryMap.set(n.id,entry);
        return entry;
      }).sort((a,b)=>b.node.degree-a.node.degree||a.node.id-b.node.id);
    }
    hubNodeElements=nodeElements.filter(e=>e.isHub);
    shapeScale=null;if(needsFit)fit();else paint();
  }
  async function showArticle(id){
    articleId=id;const token=++detailSerial;el('financeLibrary').hidden=true;el('financeArticle').hidden=false;hideTip();
    el('financeArticle').innerHTML='<p>正在打开文章…</p>';
    const isEn=Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken=window.RoofTopUiLoading?.begin?.({
      view:'reports',
      key:`fl-article:${id}`,
      label:isEn?'Loading document content…':'正在加载财经资料正文…',
      sublabel:`#${id}`,
      maxMs:24000,
    })||0;
    try{
      const d=await get('/api/finance-library/'+id);if(token!==detailSerial)return;
      const category=d.category_label||kinds[d.document_type]||'资料';
      const pubTime=cleanTime(d.published_at||d.captured_at);
      const createdTime=cleanTime(d.created_at||d.captured_at||d.published_at);
      const authorOrSource=d.author||d.source_name||'未知来源';
      const rawArticleUrl=(typeof d.article_url==='string'&&d.article_url.includes('/api/finance-library/'))?d.article_url:'';
      const resolvedArticleUrl=rawArticleUrl?resolveUrl(rawArticleUrl):'';
      el('financeArticle').innerHTML=`<header class="finance-article-bar"><button class="secondary-button" id="financeBack">返回资料库</button><span class="fl-article-badge">${esc(category)}</span><span class="fl-article-meta">${esc(authorOrSource)} · 发布时间 ${esc(pubTime)} · 整理时间 ${esc(createdTime)}</span>${/^https?:\/\//.test(d.source_url||'')?`<a href="${esc(d.source_url)}" target="_blank" rel="noreferrer">原始出处</a>`:''}</header>${resolvedArticleUrl?`<iframe id="financeArticleFrame" class="finance-article-frame" title="${esc(d.title)}" sandbox="allow-same-origin allow-popups" src="${esc(resolvedArticleUrl)}"></iframe>`:`<div class="finance-article-body"><h1>${esc(d.title)}</h1><p class="finance-byline">${esc(authorOrSource)} · 发布时间 ${esc(pubTime)} · 整理时间 ${esc(createdTime)}</p><div class="finance-article-markdown">${renderMarkdown(d.body||'本地仅保存了文章索引，请打开原始出处阅读。')}</div></div>`}`;
      const frameEl=el('financeArticleFrame');
      if(frameEl){
        applyIframeTheme(frameEl);
        frameEl.onload=()=>applyIframeTheme(frameEl);
      }
      el('financeBack').onclick=()=>{if(history.state?.financeArticle===id)history.back();else{history.replaceState(null,'',resolveUrl('/?view=reports'));showCloud(true);if(!current)load();}};
      el('financeArticle').scrollIntoView({block:'start'});
    }catch(e){if(token===detailSerial)el('financeArticle').innerHTML=`<a href="${esc(resolveUrl('/?view=reports'))}">返回资料库</a><p>${esc(e.message)}</p>`;}
    finally{window.RoofTopUiLoading?.end?.(loadToken);}
  }
  function showCloud(restore=false){
    articleId=null;detailSerial++;el('financeArticle').hidden=true;el('financeLibrary').hidden=false;
    const saved=restore&&history.state?.financeCloud;if(saved){camera=saved.camera;query=saved.query;mode=saved.mode;topic=saved.topic;categoryFilter=saved.categoryFilter||'';authorFilter=saved.authorFilter||'';degreeFilter=saved.degreeFilter||'';timeStartBin=saved.timeStartBin||'';timeEndBin=saved.timeEndBin||'';if(saved.viewMode)setViewMode(saved.viewMode);if(saved.sortOrder){sortOrder=saved.sortOrder;if(el('financeSortOrder'))el('financeSortOrder').value=sortOrder;}needsFit=false;el('financeQuery').value=query;el('financeMode').value=mode;}
    if(current)paint();
  }
  let prefetchedDefaultData=null,prefetchDefaultPromise=null;
  function preloadFinanceLibrary(){
    if(current||prefetchedDefaultData||prefetchDefaultPromise)return prefetchDefaultPromise||Promise.resolve(current||prefetchedDefaultData);
    prefetchDefaultPromise=get('/api/finance-library?q=&mode=exact&topic=').then(d=>{
      if(d&&Array.isArray(d.edges)&&Array.isArray(d.nodes))prefetchedDefaultData=d;
      return d;
    }).catch(()=>null).finally(()=>{prefetchDefaultPromise=null;});
    return prefetchDefaultPromise;
  }
  async function load(sync=false){
    if(!el('financeGraph'))window.mountFinanceLibrary?.();
    if(!el('financeGraph'))return;
    clearTimeout(refreshTimer);refreshTimer=null;
    const id=routeId();if(id){if(id!==articleId)await showArticle(id);return;}
    if(!sync&&current&&!current.refreshing&&!current.pending_count&&!current.refresh_error&&!query&&!topic&&mode==='exact'&&nodeElements.length>0){
      showCloud();
      return;
    }
    showCloud();const token=++serial;
    const syncBtn=el('financeSyncBtn');
    const shouldShowOverlay=!current||sync===true||Boolean(query)||Boolean(topic);
    const isEn=Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken=shouldShowOverlay?(window.RoofTopUiLoading?.begin?.({
      view:'reports',
      key:'fl-load',
      label:sync===true?(isEn?'Syncing Finance Library…':'正在同步财经资料库…'):(isEn?'Loading Finance Library graph…':'正在加载财经资料库图谱…'),
      sublabel:query?`检索：${query}`:(isEn?'Fetching research reports, filings & scatter map':'正在同步研报、公告与二维关联散点图'),
      maxMs:26000,
    })||0):0;
    if(sync===true){
      el('financeCount').textContent='正在与数据后端同步向量并更新 scatter_cache 二维坐标…';
      if(syncBtn){syncBtn.disabled=true;syncBtn.textContent='↻ 同步中…';}
    }else if(!current){
      el('financeCount').textContent='正在读取文章图…';
    }
    try{
      let data=null;
      if(!sync&&!query&&!topic&&mode==='exact'&&prefetchedDefaultData){
        data=prefetchedDefaultData;
        prefetchedDefaultData=null;
      }else if(!sync&&!query&&!topic&&mode==='exact'&&prefetchDefaultPromise){
        data=await prefetchDefaultPromise;
        prefetchedDefaultData=null;
        if(!data){
          const params=new URLSearchParams({q:query,mode,topic});
          data=await get('/api/finance-library?'+params);
        }
      }else{
        const params=new URLSearchParams({q:query,mode,topic});
        if(sync===true)params.set('sync','1');
        data=await get('/api/finance-library?'+params);
      }
      if(token!==serial)return;
      if(!Array.isArray(data.edges))throw Error('请重启后台以启用新版文章关联图');
      prepareNodes(data);
      for(const n of data.nodes){
        n._serverMatched=Boolean(n.matched);
        n.matched=n._serverMatched&&matchesCategoryAndAuthor(n);
      }
      const first=!current;
      const drawKey=JSON.stringify([data.signature||data.nodes.map(n=>[n.id,n.x,n.y,n._serverMatched]),query,mode]);
      if(drawKey!==currentDrawKey||!current||nodeElements.length!==data.nodes.length){
        current=data;
        const topicsBox=el('financeTopics');
        if(topicsBox){
          topicsBox.innerHTML=data.clusters.map(c=>`<button type="button" class="finance-topic${topic===c.id?' active':''}" data-topic="${esc(c.id)}" aria-pressed="${topic===c.id}" title="${esc(c.label)} (${c.count} 篇)"><i style="background:${c.color}"></i><span>${esc(c.label)}</span></button>`).join('');
          const tBtns=[...topicsBox.querySelectorAll('button')];
          topicsBox._topicBtns=tBtns.map(b=>{
            const tid=b.dataset.topic||'';
            b.onclick=()=>{topic=topic===tid?'':tid;applyClientFilters();};
            return {btn:b,id:tid};
          });
        }
        renderFilters(current);
        updateCountStatus(current);
        currentDrawKey=drawKey;closePicker();needsFit=first&&needsFit;draw(current);
        listDirty=true;if(viewMode==='list')renderListView(current);
      }else{
        current.refreshing=data.refreshing;
        current.pending_count=data.pending_count;
        current.refresh_error=data.refresh_error;
        for(let i=0;i<current.nodes.length;i++){
          current.nodes[i]._serverMatched=Boolean(data.nodes[i]?.matched);
        }
        applyClientFilters(false);
      }
      if(!data.nodes.length)el('financeCount').textContent=data.pending_count?`${data.pending_count} 篇资料等待文章图更新，完成后自动显示`:'资料库暂无可展示文章，点击右上角「刷新」或等待数据后端同步完成';
      // Stale-while-revalidate: poll once after 2.5s when background delta sync is actively refreshing scatter_cache.
      if(data.cache_dir&&data.refreshing){
        refreshTimer=setTimeout(()=>{if(!routeId()&&!el('reportsView')?.hidden)return load();},2500);
      }else if(!data.cache_dir&&(data.refreshing||data.pending_count||data.refresh_error)){
        refreshTimer=setTimeout(()=>{if(!routeId()&&!el('reportsView')?.hidden)return load();},data.refresh_error?30000:10000);
      }
    }catch(e){if(token===serial)el('financeCount').textContent=e.message;}
    finally{
      if(syncBtn){syncBtn.disabled=false;syncBtn.textContent='↻ 同步散点图';}
      window.RoofTopUiLoading?.end?.(loadToken);
    }
  }
  window.preloadFinanceLibrary=preloadFinanceLibrary;
  window.loadFinanceLibrary=load;
})();
