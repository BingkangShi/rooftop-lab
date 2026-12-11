/* Task priorities are explicit; saving routes never changes data-sync settings. */
(() => {
  let state, category = 'video_article', dirty = false;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const styles = {chat_completions:'Chat Completions 兼容',responses:'Responses · 非流式',gemini:'Gemini GenerateContent',qwen_asr:'Qwen Audio 3.1 ASR',audio_transcriptions:'转写接口 · verbose_json'};
  const supportsCategory = (protocol, kind = category) => kind === 'speech' || !['qwen_asr','audio_transcriptions'].includes(protocol);
  const videoTasks = ['audio_transcribe','audio_understand','video_understand','chart_verify'];
  const api = async (payload) => {
    const response = await fetch('/api/model-routes', payload ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)} : {});
    const data = await response.json(); if (!response.ok) throw Error(data.error || '读取模型路由失败'); return data;
  };
  function render() {
    const host = document.getElementById('modelroutingView');
    if (state.remote) {
      host.innerHTML = `<section class="panel model-routing"><div class="panel-head"><div><h2>模型路由</h2><p>由数据后端提供模型，应用端使用统一连接密钥。</p></div></div><div class="route-model-grid">${state.models.map(m=>`<article class="route-model-card"><strong>${esc(m.label)}</strong><p>${esc(m.model)}</p><small>${esc(state.categories[m.category]||m.category)}</small><dl class="route-limits"><div><dt>RPM</dt><dd>${m.rpm??'不限（本地）'}</dd></div><div><dt>TPM</dt><dd>${m.tpm??'不限（本地）'}</dd></div></dl></article>`).join('')}</div><h3>任务优先级</h3><div class="route-tasks">${Object.entries(state.tasks).map(([key,task])=>`<article class="route-task"><h4>${esc(task.label)}</h4><ol>${(state.routes[key]||[]).map(id=>`<li>${esc(state.models.find(m=>m.id===id)?.label||id)}</li>`).join('')}</ol></article>`).join('')}</div></section>`;
      return;
    }
    const workflow = category === 'video_article';
    const entries = state.models.filter(m => workflow ? ['speech','video','vlm'].includes(m.category) : m.category === category);
    const tasks = Object.entries(state.tasks).filter(([key,task])=>workflow ? videoTasks.includes(key) : task.category===category);
    host.innerHTML = `<section class="panel model-routing"><div class="panel-head"><div><h2>模型路由</h2><p>RPM / TPM 限流时等待后重试同一模型；其他请求失败才切换下一项。</p></div><button id="saveModelRoutes" class="primary-button">${dirty?'保存更改':'保存模型路由'}</button></div>
      <div id="modelRouteNotice" role="status" aria-live="polite"></div>
      <div class="route-category-tabs" role="tablist" aria-label="模型类型"><button role="tab" aria-selected="${workflow}" data-category="video_article">视频转图文</button>${Object.entries(state.categories).map(([k,v])=>`<button role="tab" aria-selected="${k===category}" data-category="${k}">${esc(v)} <span>${state.models.filter(m=>m.category===k).length}</span></button>`).join('')}</div>
      ${workflow?'<div class="route-workflow"><strong>视频转图文</strong><p>原音轨 → 逐句转写 → 图表片段定位 → 截帧 → 中英文图文核对 → HTML 文档</p><p>图表核对使用 gpt-6-astra。语音与可选的视频理解模型也在本页设置。</p></div>':''}
      <div class="route-section-head"><h3>API 模型</h3><button id="addRouteModel">＋ 添加模型</button></div>
      <div class="route-model-grid">${entries.length ? entries.map(m => `<article class="route-model-card"><div><strong>${esc(m.label)}</strong><span class="route-status">${state.credential_status[m.id]?'凭据已配置':'待配置凭据'}</span></div><p>${esc(m.model)}</p><small>${esc(state.categories[m.category])} / ${esc(styles[m.api_style])}</small><dl class="route-limits"><div><dt>RPM</dt><dd>${m.rpm||'不限（本地）'}</dd></div><div><dt>TPM</dt><dd>${m.tpm||'不限（本地）'}</dd></div><div><dt>超时</dt><dd>${m.timeout_seconds} 秒</dd></div></dl><div class="route-card-actions"><button data-edit="${esc(m.id)}">编辑</button><button data-delete="${esc(m.id)}">移除</button></div></article>`).join('') : '<p class="route-empty">尚未添加这一类 API。添加后，再把它排入下方任务列表。</p>'}</div>
      <h3>任务优先级</h3><div class="route-tasks">${tasks.map(([key,task])=>`<article class="route-task"><h4>${esc(task.label)}</h4><ol>${state.routes[key].map((id,i)=>`<li><span>${i+1}. ${esc(state.models.find(m=>m.id===id)?.label)}</span><div><button data-move="${key}|${i}|-1" ${i===0?'disabled':''} aria-label="上移 ${esc(id)}">↑</button><button data-move="${key}|${i}|1" ${i===state.routes[key].length-1?'disabled':''} aria-label="下移 ${esc(id)}">↓</button><button data-remove="${key}|${i}" aria-label="移除 ${esc(id)}">×</button></div></li>`).join('')}</ol>${state.routes[key].length?'':`<p>${task.category==='llm'?'未指定，沿用 DeepSeek 和原有调试预算。':key==='video_understand'||key==='audio_understand'?'可选：添加模型即可启用。':'待配置模型。'}</p>`}<label>添加候选模型<select data-append="${key}"><option value="">选择模型…</option>${entries.filter(m=>m.category===task.category&&!state.routes[key].includes(m.id)&&!(key==='audio_understand'&&['audio_transcriptions','qwen_asr'].includes(m.api_style))).map(m=>`<option value="${esc(m.id)}">${esc(m.label)}</option>`).join('')}</select></label></article>`).join('')}</div>
      <details class="route-retry-policy"><summary>限流等待规则</summary><p>等待秒数为 max(0, 61 − 请求发出至响应接收的耗时)。同一 API、模型与凭据共用 RPM / TPM 窗口，包括并行任务和下载进程。留空保存为 null，表示不设本地上限；服务端限流仍会等待重试。</p><p>每次任务最多重试 3 次限流，最长 600 秒；到期停止，不切换模型。单次估算 tokens 超过 TPM 时停止并提示调整上限或缩短输入。余额不足按普通失败处理。</p></details>
      <details class="route-credentials"><summary>API Key 放在哪里？</summary><p>数据后端 config 凭据文件：<code>${esc(state.credential_path)}</code>。模型配置中的“凭据引用”选择其中已有的 model 条目；也可指定保存密钥的环境变量名。</p><p>路由文件：<code>${esc(state.config_path)}</code>。</p></details>
      <dialog id="routeEditor"><form id="routeEditorForm"><h3 id="routeEditorTitle">添加模型</h3><div class="route-form-grid">
      <label>显示名称<input name="label" required maxlength="120"></label><label>API Model ID<input name="model" required maxlength="180"></label>
      <label>模型类型<select name="category">${Object.entries(state.categories).map(([k,v])=>`<option value="${k}">${esc(v)}</option>`).join('')}</select></label>
      <label>API 协议<select name="api_style">${Object.entries(styles).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label>
      <label>API Base URL<input name="base_url" type="url" required placeholder="https://…/v1"></label>
      <label>凭据引用<select name="credential_model"><option value="">使用环境变量或无密钥本机服务</option>${state.credentials.map(c=>`<option value="${esc(c.model)}">${esc(c.model)}${c.configured?'':'（未配置密钥）'}</option>`).join('')}</select></label>
      <label>密钥环境变量名<input name="key_env" placeholder="例如 GEMINI_API_KEY" maxlength="100"></label>
      <label>请求超时（秒）<input name="timeout_seconds" type="number" min="5" max="300" value="120" required></label>
      <label>最大输出 tokens<input name="max_output_tokens" type="number" min="256" max="393216" value="131072" required></label>
      <label>RPM（每分钟请求数）<input name="rpm" type="number" min="1" max="1000000" step="1" placeholder="不限（null）"></label>
      <label>TPM（每分钟 tokens）<input name="tpm" type="number" min="1" max="2000000000" step="1" placeholder="不限（null）"></label></div>
      <p class="route-protocol-hint">固定工作流使用非流式输出。Qwen3.8 Omni 的 Responses 可用 /compatible-mode/v1，程序追加 /responses；音频支持 Base64，视频需可访问 URL。Qwen ASR 地址以 /api/v1 结尾。各模型默认遵循官方思考档位输出上限（DeepSeek：Off 8K / Low&High 64K / Max 128K，硬上限 384K；GPT-6.1 Sol / GPT-6 Astra：全档位 128K；Qwen3.8 Omni：128K）。</p>
      <div class="route-editor-actions"><button type="button" id="cancelRouteEdit">取消</button><button type="submit" class="primary-button">应用到列表</button></div></form></dialog></section>`;
    host.querySelectorAll('[data-category]').forEach(b=>b.onclick=()=>{category=b.dataset.category;render();});
    host.querySelector('#saveModelRoutes').onclick=async event=>{event.target.disabled=true;try{state=await api({models:state.models,routes:state.routes,revision:state.revision});dirty=false;render();notice('模型路由已保存。');}catch(e){notice(e.message);event.target.disabled=false;}};
    host.querySelector('#addRouteModel').onclick=()=>edit();
    host.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>edit(b.dataset.edit));
    host.querySelectorAll('[data-delete]').forEach(b=>b.onclick=()=>{const id=b.dataset.delete;state.models=state.models.filter(m=>m.id!==id);for(const key of Object.keys(state.routes))state.routes[key]=state.routes[key].filter(k=>k!==id);dirty=true;render();});
    host.querySelectorAll('[data-append]').forEach(s=>s.onchange=()=>{if(s.value){state.routes[s.dataset.append].push(s.value);dirty=true;render();}});
    host.querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>{const [key,i]=b.dataset.remove.split('|');state.routes[key].splice(Number(i),1);dirty=true;render();});
    host.querySelectorAll('[data-move]').forEach(b=>b.onclick=()=>{const [key,index,delta]=b.dataset.move.split('|'),i=Number(index),j=i+Number(delta),list=state.routes[key];[list[i],list[j]]=[list[j],list[i]];dirty=true;render();});
  }
  function notice(text){document.getElementById('modelRouteNotice').textContent=text;}
  function edit(id){
    const dialog=document.getElementById('routeEditor'),form=document.getElementById('routeEditorForm');
    const current=state.models.find(m=>m.id===id);form.reset();
    form.elements.namedItem('category').value=current?.category||(category==='video_article'?'speech':category);
    document.getElementById('routeEditorTitle').textContent=current?'编辑模型':'添加模型';
    if(current)for(const [key,value] of Object.entries(current))if(form.elements.namedItem(key))form.elements.namedItem(key).value=value??'';
    const filterProtocols=()=>{const kind=form.elements.namedItem('category').value,protocol=form.elements.namedItem('api_style');for(const option of protocol.options)option.disabled=!supportsCategory(option.value,kind);if(protocol.selectedOptions[0]?.disabled)protocol.value=[...protocol.options].find(o=>!o.disabled).value;};
    form.elements.namedItem('category').onchange=filterProtocols;filterProtocols();
    form.elements.namedItem('api_style').onchange=()=>{const style=form.elements.namedItem('api_style').value,url=form.elements.namedItem('base_url');if(!url.value)url.value=style==='gemini'?'https://generativelanguage.googleapis.com/v1beta':style==='qwen_asr'?'https://dashscope.aliyuncs.com/api/v1':'';};
    document.getElementById('cancelRouteEdit').onclick=()=>dialog.close();
    form.onsubmit=event=>{event.preventDefault();const data=Object.fromEntries(new FormData(form));data.id=id||'model-'+crypto.randomUUID().slice(0,8);for(const key of ['timeout_seconds','max_output_tokens'])data[key]=Number(data[key]);for(const key of ['rpm','tpm'])data[key]=data[key]===''?null:Number(data[key]);data.stream=false;if(current&&current.category!==data.category&&Object.values(state.routes).some(list=>list.includes(id))){alert('请先从任务列表移除该模型，再修改模型类型。');return;}if(current)state.models=state.models.map(m=>m.id===id?data:m);else state.models.push(data);state.credential_status[data.id]=!!(state.credentials.find(c=>c.model===data.credential_model)?.configured);dirty=true;dialog.close();render();};
    dialog.showModal();
  }
  window.loadModelRoutes=async()=>{if(dirty&&state){render();return;}try{state=await api();render();}catch(e){document.getElementById('modelroutingView').textContent=e.message;}};
})();
