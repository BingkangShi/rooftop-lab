/* ComfyUI-Style Workflow LLM Routing Configurator for Event Prediction */
(() => {
  let wfState = null;
  const selectedWf = { event_graph: null };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const API_COLOR = {
    'deepseek-flash': 'var(--wf-c-ds)',
    'gpt-6.2-sol': 'var(--wf-c-sol)',
    'gpt-6.2-astra': 'var(--wf-c-astra)',
    'gemini-4-argon': 'var(--wf-c-argon)',
    'gemini-4-carbon': 'var(--wf-c-carbon)',
    'gpt-6.1-sol': 'var(--wf-c-sol)',
    'gpt-6-astra': 'var(--wf-c-astra)',
  };

  function normalizeWorkflowLayout(wf) {
    if (!wf || !Array.isArray(wf.nodes)) return { stageW: 1460, stageH: 520 };
    if (!wf._layoutNormalized) {
      // Ensure vertical spacing >= 236px for nodes in the same column
      const cols = [];
      wf.nodes.forEach(n => {
        const x = Number(n.x || 0);
        let bucket = cols.find(c => Math.abs(c.x - x) < 60);
        if (!bucket) {
          bucket = { x, items: [] };
          cols.push(bucket);
        }
        bucket.items.push(n);
      });
      cols.forEach(bucket => {
        if (bucket.items.length > 1) {
          bucket.items.sort((a, b) => Number(a.y) - Number(b.y));
          for (let i = 1; i < bucket.items.length; i++) {
            const prevY = Number(bucket.items[i - 1].y);
            if (Number(bucket.items[i].y) - prevY < 236) {
              bucket.items[i].y = prevY + 236;
            }
          }
        }
      });
      wf._layoutNormalized = true;
    }
    const maxRight = Math.max(1420, ...wf.nodes.map(n => Number(n.x || 0) + 232));
    const maxBottom = Math.max(Number(wf.canvas_height || 520), ...wf.nodes.map(n => Number(n.y || 0) + 232));
    const stageW = Math.max(1460, maxRight + 24);
    const stageH = Math.max(520, maxBottom + 28);
    wf.canvas_height = stageH;
    return { stageW, stageH };
  }

  const resolveUrl = u => (typeof window !== 'undefined' && typeof window.__rooftopUrl === 'function') ? window.__rooftopUrl(u) : u;
  const POLICY_WARNING_TEXT = '⚠️ 模型 API 规范：事件预测统一由 RoofTop 数据后端工作流与后端模型 API 执行（支持通过 Agent 查询推演过程并修订本地缓存结果）。明令禁止使用第三方 Agent App 反代接口提供预测模型 API，否则极易触发平台风控导致封号（DSH 除外，DSH 不封号）。';

  async function fetchWorkflowState(force = false) {
    if (wfState && !force) return wfState;
    const res = await fetch(resolveUrl('/api/llm-workflows'));
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || '读取工作流配置失败');
    wfState = data;
    if (!selectedWf.event_graph) selectedWf.event_graph = data.active_event_graph_workflow;
    return wfState;
  }

  async function saveWorkflowDomain(domain, statusEl) {
    if (!wfState) return;
    if (statusEl) statusEl.textContent = '正在保存工作流节点 LLM 配置…';
    const res = await fetch(resolveUrl('/api/llm-workflows'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(wfState),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || '保存失败');
    wfState = data;
    if (statusEl) statusEl.textContent = '✓ 已保存！工作流各环节 LLM API 设定已实时生效。';
    window.dispatchEvent(new CustomEvent('rooftop:workflows-updated', { detail: wfState }));
  }

  function wirePath(x1, y1, x2, y2) {
    const dx = Math.max(60, Math.abs(x2 - x1) * 0.48);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }

  function renderWiresSvg(wf) {
    const byId = Object.fromEntries(wf.nodes.map(n => [n.id, n]));
    const paths = [];
    for (const [fromId, outIdx, toId, inIdx] of wf.wires || []) {
      const src = byId[fromId], dst = byId[toId];
      if (!src || !dst) continue;
      const x1 = Number(src.x) + 224;
      const y1 = Number(src.y) + 52 + Number(outIdx || 0) * 19;
      const x2 = Number(dst.x);
      const y2 = Number(dst.y) + 52 + Number(inIdx || 0) * 19;
      const color = src.configurable ? (API_COLOR[src.model] || 'var(--wf-c-ds)') : 'var(--wf-c-io)';
      const d = wirePath(x1, y1, x2, y2);
      paths.push(
        `<path class="comfy-wire-bg" d="${d}"/>`,
        `<path class="comfy-wire-fg" d="${d}" stroke="${color}"/>`,
        `<path class="comfy-wire-flow" d="${d}"/>`
      );
    }
    return paths.join('');
  }

  function applyMixedPreset(wf) {
    const configurable = wf.nodes.filter(n => n.configurable);
    const midCycle = ['gpt-6.2-sol', 'gemini-4-argon', 'gemini-4-carbon'];
    configurable.forEach((n, idx) => {
      if (idx === 0) n.model = 'deepseek-flash';
      else if (idx === configurable.length - 1) n.model = 'gpt-6.2-astra';
      else n.model = midCycle[(idx - 1) % midCycle.length];
    });
  }

  function renderDomainStudio(domain, containerId) {
    const host = document.getElementById(containerId);
    if (!host || !wfState) return;
    const workflows = wfState[domain] || {};
    const activeKey = 'active_event_graph_workflow';
    const currentWfId = selectedWf[domain] && workflows[selectedWf[domain]] ? selectedWf[domain] : wfState[activeKey];
    selectedWf[domain] = currentWfId;
    const wf = workflows[currentWfId];
    if (!wf) return;

    const apis = wfState.apis || [];
    const configurableNodes = wf.nodes.filter(n => n.configurable);
    const { stageW, stageH } = normalizeWorkflowLayout(wf);

    host.innerHTML = `
      <section class="panel comfy-studio-panel">
        <header class="comfy-studio-head">
          <div>
            <h2>事件模型路由配置</h2>
          </div>
          <div class="comfy-head-actions">
            <button type="button" class="secondary-button" data-jump-target="graphs">
              前往事件预测页面 ↗
            </button>
            <button type="button" class="primary-button" data-save-domain="${domain}">
              💾 保存节点 LLM 配置
            </button>
          </div>
        </header>

        <div class="comfy-api-policy-warning" role="note" style="margin:10px 0 12px;padding:9px 13px;border-radius:7px;border:1px solid rgba(245,188,96,0.38);background:rgba(245,188,96,0.08);color:var(--amber,#f5bc60);font-size:12.5px;line-height:1.58">
          ${esc(wfState.api_policy?.warning || POLICY_WARNING_TEXT)}
        </div>

        <div class="comfy-api-legend" aria-label="可用 LLM API 列表">
          ${apis.map(a => {
            const c = API_COLOR[a.id] || 'var(--wf-c-ds)';
            return `
            <span class="comfy-api-pill" title="${esc(a.description)}">
              <span class="comfy-api-dot" style="color:${c};background:${c}"></span>
              <strong>${esc(a.label)}</strong>
              <small style="font-size:11px;color:var(--wf-c-muted)">(${esc(a.id)})</small>
            </span>
          `;}).join('')}
          <span id="${containerId}Status" role="status" style="margin-left:auto;align-self:center;font-size:12.5px;font-weight:750;color:var(--wf-c-io)"></span>
        </div>

        <div class="comfy-wf-tabs" role="tablist" aria-label="选择工作流或Agent架构">
          ${Object.values(workflows).map(item => {
            const isSel = item.id === currentWfId;
            const isDef = item.id === wfState[activeKey];
            const llmCount = item.nodes.filter(n => n.configurable).length;
            return `
              <button type="button" role="tab" aria-selected="${isSel}" class="comfy-wf-tab ${isSel ? 'is-selected' : ''}" data-select-wf="${esc(item.id)}">
                <div class="comfy-wf-tab-top">
                  <strong>${esc(item.name)}</strong>
                  ${isDef ? '<span class="comfy-active-badge">● 当前默认</span>' : ''}
                </div>
                <small>${esc(item.subtitle || '')} · ${llmCount} 个可配置 LLM 节点</small>
              </button>
            `;
          }).join('')}
        </div>

        <div class="comfy-toolbar">
          <div class="comfy-presets">
            <span>一键分配节点 API：</span>
            <button type="button" class="comfy-preset-btn" data-preset-all="deepseek-flash">🔵 全部设为 DeepSeek API</button>
            <button type="button" class="comfy-preset-btn" data-preset-all="gpt-6.2-sol">🟣 全部设为 GPT-6.2 Sol</button>
            <button type="button" class="comfy-preset-btn" data-preset-all="gpt-6.2-astra">🟡 全部设为 GPT-6.2 Astra</button>
            <button type="button" class="comfy-preset-btn" data-preset-all="gemini-4-argon">🟢 全部设为 Gemini 4 Argon</button>
            <button type="button" class="comfy-preset-btn" data-preset-all="gemini-4-carbon">🩷 全部设为 Gemini 4 Carbon</button>
            <button type="button" class="comfy-preset-btn" data-preset-mixed="1">✨ 推荐异构混合分配</button>
          </div>
          <div style="display:flex;align-items:center;gap:10px">
            <label style="font-size:12.5px;display:inline-flex;align-items:center;gap:6px;cursor:pointer">
              <input type="checkbox" data-set-default-wf="${esc(wf.id)}" ${wf.id === wfState[activeKey] ? 'checked' : ''}>
              <span>将「${esc(wf.name)}」设为事件图构建默认选中工作流</span>
            </label>
          </div>
        </div>

        <div class="comfy-canvas-viewport" aria-label="节点工作流画布">
          <div class="comfy-canvas-stage" style="width:${stageW}px;min-width:${stageW}px;height:${stageH}px">
            <svg class="comfy-wires-svg" viewBox="0 0 ${stageW} ${stageH}" preserveAspectRatio="none">
              ${renderWiresSvg(wf)}
            </svg>
            ${wf.nodes.map(node => {
              const apiCls = node.configurable ? `api-${String(node.model).replace(/\./g, '-')}` : `kind-${node.kind}`;
              const dotColor = node.configurable ? (API_COLOR[node.model] || 'var(--wf-c-ds)') : 'var(--wf-c-io)';
              return `
                <article class="comfy-node ${esc(apiCls)}" data-node-id="${esc(node.id)}" style="left:${Number(node.x)}px;top:${Number(node.y)}px">
                  <header class="comfy-node-header" title="按住拖动节点位置">
                    <span class="comfy-node-stage"><span style="color:${dotColor};font-size:11px">●</span> ${esc(node.stage)}</span>
                    <strong class="comfy-node-title">${esc(node.title)}</strong>
                  </header>
                  <div class="comfy-sockets">
                    <div class="comfy-socket-col is-in">
                      ${(node.inputs || []).map(inp => `<span class="comfy-socket" title="${esc(inp)}"><i class="comfy-pin" style="background:var(--wf-c-muted)"></i>${esc(inp)}</span>`).join('')}
                    </div>
                    <div class="comfy-socket-col is-out">
                      ${(node.outputs || []).map(out => `<span class="comfy-socket" title="${esc(out)}">${esc(out)}<i class="comfy-pin" style="background:${dotColor}"></i></span>`).join('')}
                    </div>
                  </div>
                  <div class="comfy-widget">
                    ${node.configurable ? `
                      <div class="comfy-widget-label">
                        <span>LLM API 模型</span>
                        <code style="color:${dotColor};font-size:11px">${esc(node.model)}</code>
                      </div>
                      <select class="comfy-model-select" data-node-model="${esc(node.id)}" aria-label="${esc(node.title)} LLM API">
                        ${apis.map(a => `<option value="${esc(a.id)}" ${a.id === node.model ? 'selected' : ''}>${esc(a.label)}</option>`).join('')}
                      </select>
                    ` : `
                      <div class="comfy-widget-label"><span>节点类型</span><code>系统内置环节</code></div>
                    `}
                    <p class="comfy-node-desc" title="${esc(node.summary || '')}">${esc(node.summary || '')}</p>
                  </div>
                </article>
              `;
            }).join('')}
          </div>
        </div>

        <details open>
          <summary style="cursor:pointer;font-weight:750;font-size:13.5px">📋 当前工作流（${esc(wf.name)}）各环节 LLM API 映射明细表</summary>
          <div class="table-wrap" style="margin-top:10px">
            <table class="comfy-summary-table">
              <thead>
                <tr><th>环节序号与名称</th><th>阶段标识</th><th>当前绑定 LLM API</th><th>数据后端路由 ID</th><th>环节职责说明</th></tr>
              </thead>
              <tbody>
                ${configurableNodes.map(n => {
                  const apiInfo = apis.find(a => a.id === n.model) || apis[0];
                  return `
                    <tr>
                      <td><strong>${esc(n.title)}</strong></td>
                      <td><code>${esc(n.stage)}</code></td>
                      <td>
                        <select class="comfy-model-select" style="max-width:240px" data-node-model="${esc(n.id)}">
                          ${apis.map(a => `<option value="${esc(a.id)}" ${a.id === n.model ? 'selected' : ''}>${esc(a.label)}</option>`).join('')}
                        </select>
                      </td>
                      <td><code>${esc(apiInfo?.route_id || '')}</code></td>
                      <td style="color:var(--muted)">${esc(n.summary || '')}</td>
                    </tr>
                  `;
                }).join('')}
              </tbody>
            </table>
          </div>
        </details>
      </section>
    `;

    const statusEl = document.getElementById(`${containerId}Status`);

    host.querySelectorAll('[data-select-wf]').forEach(btn => {
      btn.onclick = () => {
        selectedWf[domain] = btn.getAttribute('data-select-wf');
        renderDomainStudio(domain, containerId);
      };
    });

    host.querySelectorAll('[data-jump-target]').forEach(btn => {
      btn.onclick = () => window.navigateWorkspace?.(btn.getAttribute('data-jump-target'));
    });

    host.querySelectorAll('[data-set-default-wf]').forEach(chk => {
      chk.onchange = async () => {
        if (chk.checked) {
          wfState[activeKey] = chk.getAttribute('data-set-default-wf');
          await saveWorkflowDomain(domain, statusEl);
          renderDomainStudio(domain, containerId);
        }
      };
    });

    host.querySelectorAll('[data-preset-all]').forEach(btn => {
      btn.onclick = async () => {
        const targetApi = btn.getAttribute('data-preset-all');
        wf.nodes.forEach(n => { if (n.configurable) n.model = targetApi; });
        renderDomainStudio(domain, containerId);
        await saveWorkflowDomain(domain, document.getElementById(`${containerId}Status`));
      };
    });

    host.querySelectorAll('[data-preset-mixed]').forEach(btn => {
      btn.onclick = async () => {
        applyMixedPreset(wf);
        renderDomainStudio(domain, containerId);
        await saveWorkflowDomain(domain, document.getElementById(`${containerId}Status`));
      };
    });

    host.querySelectorAll('[data-node-model]').forEach(sel => {
      sel.onchange = async () => {
        const nodeId = sel.getAttribute('data-node-model');
        const targetNode = wf.nodes.find(n => n.id === nodeId);
        if (targetNode && targetNode.configurable) {
          targetNode.model = sel.value;
          renderDomainStudio(domain, containerId);
          await saveWorkflowDomain(domain, document.getElementById(`${containerId}Status`));
        }
      };
    });

    host.querySelectorAll('[data-save-domain]').forEach(btn => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await saveWorkflowDomain(domain, statusEl);
        } catch (err) {
          if (statusEl) statusEl.textContent = '保存失败：' + err.message;
        } finally {
          btn.disabled = false;
        }
      };
    });

    // Enable interactive ComfyUI node dragging on the canvas
    const stageEl = host.querySelector('.comfy-canvas-stage');
    const svgEl = host.querySelector('.comfy-wires-svg');
    host.querySelectorAll('.comfy-node').forEach(card => {
      const header = card.querySelector('.comfy-node-header');
      const nodeId = card.getAttribute('data-node-id');
      const nodeObj = wf.nodes.find(n => n.id === nodeId);
      if (!header || !nodeObj) return;
      header.onmousedown = e => {
        if (e.button !== 0) return;
        e.preventDefault();
        const startX = e.clientX, startY = e.clientY;
        const origX = Number(nodeObj.x), origY = Number(nodeObj.y);
        const onMove = mv => {
          nodeObj.x = Math.max(8, Math.min(1210, origX + (mv.clientX - startX)));
          nodeObj.y = Math.max(8, Math.min((wf.canvas_height || 480) - 130, origY + (mv.clientY - startY)));
          card.style.left = `${nodeObj.x}px`;
          card.style.top = `${nodeObj.y}px`;
          if (svgEl) svgEl.innerHTML = renderWiresSvg(wf);
        };
        const onUp = () => {
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      };
    });
  }

  window.loadEventGraphWorkflowSettings = async () => {
    await fetchWorkflowState();
    renderDomainStudio('event_graph', 'eventgraphworkflowsView');
  };

  window.getLlmWorkflowState = fetchWorkflowState;
  const initView = new URLSearchParams(location.search).get('view');
  if (initView === 'eventgraphworkflows') window.loadEventGraphWorkflowSettings();
})();
