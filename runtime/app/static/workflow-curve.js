/* Shared interactive equity chart. CSS pixel dimensions keep text undistorted. */
(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function viewport(length,first,count,delta,anchor=.5){
    const n=Math.max(Math.min(2,length),Math.min(length,Math.round(count*(delta>0?1.25:.8))));
    return [Math.max(0,Math.min(length-n,Math.round(first+(count-n)*anchor))),n];
  }
  const observers=new Map();
  function mount(host,points,output,unit=' 元'){
    for(const [node,observer] of observers)if(!node.isConnected){observer.disconnect();observers.delete(node);}
    observers.get(host)?.disconnect();
    points=points.filter(p=>Number.isFinite(p.value));
    if(!points.length){host.innerHTML='<p>暂无曲线数据</p>';return;}
    let first=0,count=points.length,drag=null;
    host.classList.add('workflow-plot');host.tabIndex=0;host.setAttribute('aria-label','收益曲线：滚轮缩放、左键拖动、双击恢复全图');
    function paint(){
      const width=Math.max(host.clientWidth,200),height=220,left=68,right=12,top=16,bottom=32;
      const rows=points.slice(first,first+count),values=rows.map(p=>p.value);
      let low=Math.min(...values),high=Math.max(...values);const pad=(high-low||Math.max(Math.abs(high)*.02,1))*.1;low-=pad;high+=pad;
      const x=i=>left+(width-left-right)*i/Math.max(1,count-1),y=v=>top+(high-v)/(high-low)*(height-top-bottom);
      host.innerHTML=`<svg width="100%" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="可缩放拖动的收益曲线">
        ${Array.from({length:5},(_,i)=>{const v=low+(high-low)*i/4;return `<line x1="${left}" x2="${width-right}" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" stroke-opacity=".15"/><text fill="currentColor" x="${left-7}" y="${y(v)+4}" text-anchor="end" font-size="12">${esc(v.toLocaleString('zh-CN',{maximumFractionDigits:2}))}</text>`;}).join('')}
        <polyline fill="none" stroke="#31d6a0" stroke-width="2" points="${rows.map((p,i)=>x(i)+','+y(p.value)).join(' ')}"/>
        ${rows.length===1?`<circle cx="${x(0)}" cy="${y(values[0])}" r="3" fill="#31d6a0"/>`:''}
        <text fill="currentColor" x="${left}" y="${height-6}" font-size="12">${esc(rows[0].time)}</text>
        ${count>1?`<text fill="currentColor" x="${width-right}" y="${height-6}" text-anchor="end" font-size="12">${esc(rows.at(-1).time)}</text>`:''}
        <line data-cross x1="0" x2="0" y1="${top}" y2="${height-bottom}" stroke="currentColor" stroke-dasharray="3 3" visibility="hidden"/>
      </svg>`;
      host.dataset.visibleCount=count;host.dataset.firstIndex=first;
      output.textContent=`${rows[0].time} — ${rows.at(-1).time} · ${count}/${points.length} 个点 · 滚轮缩放，左键拖动，双击复位`;
      host.onpointermove=e=>{
        if(drag){first=Math.max(0,Math.min(points.length-count,drag.first+Math.round((drag.x-e.clientX)/(width-left-right)*(count-1))));paint();return;}
        const relative=e.clientX-host.getBoundingClientRect().left;
        const i=Math.max(0,Math.min(count-1,Math.round((relative-left)/(width-left-right)*(count-1))));
        const p=rows[i],cross=host.querySelector('[data-cross]');
        cross.setAttribute('x1',x(i));cross.setAttribute('x2',x(i));cross.setAttribute('visibility','visible');
        output.textContent=`${p.time} · ${p.value.toLocaleString('zh-CN',{maximumFractionDigits:4})}${unit} · 当前 ${count}/${points.length} 个点`;
      };
      host.onwheel=e=>{e.preventDefault();const a=Math.max(0,Math.min(1,(e.clientX-host.getBoundingClientRect().left-left)/(width-left-right)));[first,count]=viewport(points.length,first,count,e.deltaY,a);paint();};
    }
    host.onpointerdown=e=>{if(e.button===0){drag={x:e.clientX,first};host.setPointerCapture(e.pointerId);e.preventDefault();}};
    host.onpointerup=e=>{drag=null;if(host.hasPointerCapture(e.pointerId))host.releasePointerCapture(e.pointerId);};
    host.onpointercancel=host.onlostpointercapture=()=>drag=null;
    host.ondblclick=()=>{first=0;count=points.length;paint();};
    host.onkeydown=e=>{if(e.key==='Home'){first=0;count=points.length;paint();}else if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();first=Math.max(0,Math.min(points.length-count,first+(e.key==='ArrowLeft'?-1:1)*Math.max(1,Math.round(count/10))));paint();}};
    paint();
    if(typeof ResizeObserver!=='undefined'){let width=host.clientWidth;const ro=new ResizeObserver(()=>{if(host.clientWidth>0&&width!==host.clientWidth){width=host.clientWidth;paint();}});ro.observe(host);observers.set(host,ro);}
  }
  window.WorkflowCurve={mount,viewport};
})();
