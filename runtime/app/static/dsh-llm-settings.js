/* RoofTop Lab — Data Backend LLM API Model Selector for DSH Agent (`#dshllmView` in `?mode=plugin-settings`). */
(function () {
  'use strict';

  const state = {
    loading: false,
    saving: false,
    testingModel: '',
    payload: null,
    enabledSet: new Set(),
    providerEnabled: true,
    defaultModel: 'deepseek-flash',
    dirty: false,
    notice: '',
    error: '',
    testResults: {},
  };

  function esc(val) {
    return String(val ?? '').replace(/[&<>'"]/g, (ch) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[ch]
    ));
  }

  function fmtTokens(n) {
    const num = Number(n);
    if (!Number.isFinite(num) || num <= 0) return '—';
    return num >= 1024 ? `${Math.round(num / 1024)}K` : String(num);
  }

  async function apiJson(url, options) {
    const resp = await fetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || data.message || `HTTP ${resp.status}`);
    }
    return data;
  }

  function applyServerPayload(data) {
    state.payload = data;
    state.providerEnabled = Boolean(data.provider_enabled);
    state.enabledSet = new Set(Array.isArray(data.enabled_models) ? data.enabled_models : []);
    state.defaultModel = data.default_model || 'deepseek-flash';
    state.dirty = false;
  }

  function render() {
    const root = document.getElementById('dshllmView');
    if (!root) return;
    const models = Array.isArray(state.payload?.models) ? state.payload.models : [];
    const connected = Boolean(state.payload?.backend_connected);
    const backendUrl = state.payload?.backend_url || 'http://127.0.0.1:8770';

    const rowsHtml = models.map((m) => {
      const checked = state.enabledSet.has(m.id);
      const isDefault = state.defaultModel === m.id;
      const testRes = state.testResults[m.id];
      return `
        <div class="dsh-llm-item ${checked && state.providerEnabled ? 'is-active' : ''}" style="display:flex;align-items:center;justify-content:space-between;gap:14px;padding:12px 14px;border-radius:10px;border:1px solid ${checked && state.providerEnabled ? 'var(--accent, #0284c7)' : 'var(--line, rgba(148,163,184,0.28))'};margin-bottom:10px;flex-wrap:wrap;">
          <label style="display:flex;align-items:flex-start;gap:10px;cursor:pointer;flex:1 1 320px;">
            <input type="checkbox" data-llm-toggle="${esc(m.id)}" ${checked ? 'checked' : ''} ${state.saving ? 'disabled' : ''} style="margin-top:4px;">
            <div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-weight:600;font-size:14px;">
                <span>${esc(m.label)}</span>
                <code style="font-size:11.5px;padding:1px 6px;border-radius:5px;background:rgba(2,132,199,0.12);color:var(--accent,#0284c7);">${esc(m.id)}</code>
                <span style="font-size:11.5px;padding:1px 7px;border-radius:5px;background:rgba(148,163,184,0.16);">${esc(m.vendor || 'RoofTop')}</span>
                ${isDefault ? '<span style="font-size:11.5px;padding:1px 8px;border-radius:999px;background:rgba(22,163,74,0.15);color:#16a34a;font-weight:600;">★ 首选模型</span>' : ''}
              </div>
              <div style="font-size:12.5px;opacity:0.78;margin-top:3px;">
                上下文 ${esc(fmtTokens(m.context_window))} · 最大输出 ${esc(fmtTokens(m.max_output_tokens))}${m.supports_reasoning ? ' · 支持深度推理档位' : ''} — ${esc(m.description || '')}
              </div>
              ${testRes ? `<div style="font-size:12px;margin-top:4px;color:${testRes.ok ? '#16a34a' : '#dc2626'};">${esc(testRes.text)}</div>` : ''}
            </div>
          </label>
          <div style="display:flex;align-items:center;gap:8px;">
            ${!isDefault ? `<button type="button" class="secondary-button" data-llm-default="${esc(m.id)}" ${state.saving ? 'disabled' : ''}>设为首选</button>` : ''}
            <button type="button" class="secondary-button" data-llm-test="${esc(m.id)}" ${state.testingModel ? 'disabled' : ''}>
              ${state.testingModel === m.id ? '测试中…' : '测试连通'}
            </button>
          </div>
        </div>
      `;
    }).join('');

    root.innerHTML = `
      <section class="panel sync-panel settings-content">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:10px;">
          <div>
            <h2 style="margin:0;">数据后端 LLM API 模型供给（为 DSH Agent 提供模型选择）</h2>
            <p style="margin:6px 0 0;opacity:0.82;font-size:13px;">
              勾选由 RoofTop 数据后端 (<code>${esc(backendUrl)}</code>) 提供的 LLM API 模型并点击「保存并同步至 DSH」后，所选模型将实时注入 DSH Agent 的模型选择器（对话输入栏模型菜单与 <code>/model</code> 命令，分组名称：<strong>RoofTop Lab (数据后端)</strong>）。
            </p>
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="demo-pill" style="display:inline-flex;align-items:center;gap:6px;">
              <span style="width:8px;height:8px;border-radius:50%;background:${connected ? '#16a34a' : '#f59e0b'};display:inline-block;"></span>
              ${connected ? '数据后端已连接' : '离线回退目录'}
            </span>
            <button type="button" id="dshLlmRefreshBtn" class="secondary-button" ${state.loading || state.saving ? 'disabled' : ''}>
              ${state.loading ? '刷新中…' : '刷新后端模型'}
            </button>
          </div>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 0 14px;border-bottom:1px solid var(--line, rgba(148,163,184,0.22));margin-bottom:14px;">
          <label style="display:inline-flex;align-items:center;gap:8px;font-weight:600;cursor:pointer;">
            <input type="checkbox" id="dshLlmMasterToggle" ${state.providerEnabled ? 'checked' : ''} ${state.saving ? 'disabled' : ''}>
            <span>启用 RoofTop 数据后端 LLM 模型供给（向 DSH Agent 暴露「RoofTop Lab (数据后端)」）</span>
          </label>
          <div style="display:flex;gap:8px;">
            <button type="button" id="dshLlmSelectAllBtn" class="secondary-button" ${state.saving ? 'disabled' : ''}>全选模型</button>
            <button type="button" id="dshLlmClearAllBtn" class="secondary-button" ${state.saving ? 'disabled' : ''}>清空选择</button>
          </div>
        </div>

        <div>
          ${rowsHtml || '<div class="empty-state">正在读取数据后端 LLM 模型列表…</div>'}
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:14px;">
          <div>
            ${state.notice ? `<span style="color:#0284c7;font-size:13px;font-weight:500;">${esc(state.notice)}</span>` : ''}
            ${state.error ? `<span style="color:#dc2626;font-size:13px;font-weight:500;">${esc(state.error)}</span>` : ''}
          </div>
          <button type="button" id="dshLlmSaveBtn" class="primary-button" ${state.saving || !state.dirty ? 'disabled' : ''}>
            ${state.saving ? '正在同步至 DSH…' : '保存并同步至 DSH 模型列表'}
          </button>
        </div>
      </section>
    `;

    root.querySelector('#dshLlmRefreshBtn')?.addEventListener('click', () => {
      void loadDshLlmSettings(true);
    });
    root.querySelector('#dshLlmMasterToggle')?.addEventListener('change', (ev) => {
      state.providerEnabled = Boolean(ev.target.checked);
      state.dirty = true;
      state.notice = '';
      state.error = '';
      render();
    });
    root.querySelector('#dshLlmSelectAllBtn')?.addEventListener('click', () => {
      state.enabledSet = new Set(models.map((m) => m.id));
      state.dirty = true;
      state.notice = '';
      render();
    });
    root.querySelector('#dshLlmClearAllBtn')?.addEventListener('click', () => {
      state.enabledSet = new Set();
      state.dirty = true;
      state.notice = '';
      render();
    });
    root.querySelectorAll('[data-llm-toggle]').forEach((el) => {
      el.addEventListener('change', (ev) => {
        const id = el.getAttribute('data-llm-toggle');
        if (!id) return;
        if (ev.target.checked) state.enabledSet.add(id);
        else state.enabledSet.delete(id);
        state.dirty = true;
        state.notice = '';
        state.error = '';
        render();
      });
    });
    root.querySelectorAll('[data-llm-default]').forEach((el) => {
      el.addEventListener('click', () => {
        const id = el.getAttribute('data-llm-default');
        if (!id) return;
        state.defaultModel = id;
        state.enabledSet.add(id);
        state.dirty = true;
        state.notice = '';
        render();
      });
    });
    root.querySelectorAll('[data-llm-test]').forEach((el) => {
      el.addEventListener('click', () => {
        const id = el.getAttribute('data-llm-test');
        if (id) void testModel(id);
      });
    });
    root.querySelector('#dshLlmSaveBtn')?.addEventListener('click', () => {
      void saveSettings();
    });
  }

  async function loadDshLlmSettings(refresh = false) {
    state.loading = true;
    state.error = '';
    render();
    try {
      const data = await apiJson(refresh ? '/api/dsh-llm/settings?refresh=1' : '/api/dsh-llm/settings');
      applyServerPayload(data);
    } catch (err) {
      state.error = err instanceof Error ? err.message : String(err);
    } finally {
      state.loading = false;
      render();
    }
  }

  async function saveSettings() {
    state.saving = true;
    state.notice = '';
    state.error = '';
    render();
    try {
      const models = Array.isArray(state.payload?.models) ? state.payload.models : [];
      const ordered = models.filter((m) => state.enabledSet.has(m.id)).map((m) => m.id);
      const data = await apiJson('/api/dsh-llm/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider_enabled: state.providerEnabled,
          enabled_models: ordered,
          default_model: state.defaultModel,
        }),
      });
      applyServerPayload(data);
      state.notice = `✓ 已保存并同步至 DSH Agent 模型选择器（已启用 ${data.enabled_models.length}/${data.models.length} 个模型）`;
    } catch (err) {
      state.error = err instanceof Error ? err.message : String(err);
    } finally {
      state.saving = false;
      render();
    }
  }

  async function testModel(modelId) {
    if (state.testingModel) return;
    state.testingModel = modelId;
    render();
    try {
      const res = await apiJson('/api/dsh-llm/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: modelId }),
      });
      state.testResults[modelId] = {
        ok: true,
        text: `✓ 连通正常 (${Math.round(res.elapsed_ms || 0)}ms) · ${res.preview || 'OK'}`,
      };
    } catch (err) {
      state.testResults[modelId] = {
        ok: false,
        text: `✕ ${err instanceof Error ? err.message : String(err)}`,
      };
    } finally {
      state.testingModel = '';
      render();
    }
  }

  window.loadDshLlmSettings = loadDshLlmSettings;
})();
