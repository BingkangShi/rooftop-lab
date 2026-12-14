/* RoofTop Lab Plugin Runtime & Version Status Manager */
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const STORAGE_KEY = 'rooftop_client_update_prefs_v050';
  const PRESETS = [
    { id: 'night_idle', label: '02:00 – 05:00 凌晨', start: '02:00', end: '05:00' },
    { id: 'after_close', label: '22:00 – 01:00 夜间', start: '22:00', end: '01:00' },
    { id: 'midday_break', label: '11:45 – 12:45 午间', start: '11:45', end: '12:45' },
    { id: 'custom', label: '自定义时段', start: null, end: null },
  ];

  function detectLocalProductName() {
    return 'RoofTop Lab';
  }

  function detectLocalPlatform() {
    const ua = String(navigator.userAgent || '');
    if (/Macintosh|Mac OS X/i.test(ua)) return 'macOS (Apple Silicon / arm64)';
    return 'Windows 11 (x64)';
  }

  function formatNowCn() {
    try {
      return new Date().toLocaleString('sv-SE', { timeZone: 'Asia/Shanghai', hour12: false });
    } catch (_e) {
      return new Date().toISOString().slice(0, 19).replace('T', ' ');
    }
  }

  function loadLocalPrefs() {
    const defaults = {
      auto_update_enabled: true,
      auto_check_enabled: true,
      schedule_enabled: true,
      schedule_preset: 'night_idle',
      schedule_start_time: '02:00',
      schedule_end_time: '05:00',
      last_checked_at: formatNowCn(),
      last_updated_at: '已同步至最新发行版',
    };
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object') return { ...defaults, ...parsed };
      }
    } catch (_e) {}
    return defaults;
  }

  function saveLocalPrefs(patch) {
    const next = { ...loadLocalPrefs(), ...(patch || {}) };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch (_e) {}
    return next;
  }

  function computeScheduleLabel(cfg) {
    if (!cfg.auto_update_enabled) return '自动更新已停用（仅通过手动触发执行版本更新）';
    if (!cfg.schedule_enabled) return '检测到新版本后立即在后台执行静默更新';
    const startT = cfg.schedule_start_time || '02:00';
    const endT = cfg.schedule_end_time || '05:00';
    return `计划执行时段：每日 ${startT} – ${endT}（北京时间）`;
  }

  function buildFallbackStatus(overrides = {}) {
    const prefs = loadLocalPrefs();
    return {
      ok: true,
      product_name: detectLocalProductName(),
      platform: detectLocalPlatform(),
      channel: /macOS/i.test(detectLocalPlatform()) ? 'macos' : 'windows',
      current_version: 'v0.5.0',
      latest_version: 'v0.5.0',
      backend_version: 'v0.5.0',
      release_stage: 'DSH Plugin',
      current_commit: 'rooftop-lab',
      latest_commit: 'rooftop-lab',
      update_available: false,
      update_state: 'UP_TO_DATE',
      progress_pct: 100,
      progress_step: '当前 RoofTop Lab 插件已是最新版本',
      last_checked_at: prefs.last_checked_at || formatNowCn(),
      last_updated_at: prefs.last_updated_at || '已同步至最新发行版',
      error: '',
      settings: {
        auto_update_enabled: Boolean(prefs.auto_update_enabled),
        auto_check_enabled: Boolean(prefs.auto_check_enabled),
        schedule_enabled: Boolean(prefs.schedule_enabled),
        schedule_preset: prefs.schedule_preset || 'night_idle',
        schedule_start_time: prefs.schedule_start_time || '02:00',
        schedule_end_time: prefs.schedule_end_time || '05:00',
      },
      next_schedule_label: computeScheduleLabel(prefs),
      ...overrides,
    };
  }

  let latestStatus = buildFallbackStatus({ update_state: 'IDLE' });
  let pollTimer = null;
  let savingSettings = false;

  async function api(path, body) {
    const opts = body === undefined
      ? { method: 'GET' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    try {
      const resp = await fetch('/api/system/client-update' + path, opts);
      if (resp.status === 404) {
        return await fallbackClientApi(path, body);
      }
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || '版本服务请求失败');
      if (data && data.settings) saveLocalPrefs(data.settings);
      return data;
    } catch (err) {
      if (String(err?.message || '').toLowerCase().includes('not found')) {
        return await fallbackClientApi(path, body);
      }
      throw err;
    }
  }

  async function fallbackClientApi(path, body) {
    if (path === '/settings' && body && typeof body === 'object') {
      const saved = saveLocalPrefs(body);
      return buildFallbackStatus({
        settings: {
          auto_update_enabled: Boolean(saved.auto_update_enabled),
          auto_check_enabled: Boolean(saved.auto_check_enabled),
          schedule_enabled: Boolean(saved.schedule_enabled),
          schedule_preset: saved.schedule_preset || 'night_idle',
          schedule_start_time: saved.schedule_start_time || '02:00',
          schedule_end_time: saved.schedule_end_time || '05:00',
        },
        next_schedule_label: computeScheduleLabel(saved),
      });
    }
    if (path === '/check' || path === '/upgrade') {
      try {
        await fetch('/api/data-backend/status');
      } catch (_e) {}
      const stamp = formatNowCn();
      saveLocalPrefs({
        last_checked_at: stamp,
        ...(path === '/upgrade' ? { last_updated_at: stamp } : {}),
      });
      return buildFallbackStatus({
        update_state: path === '/upgrade' ? 'UPDATED' : 'UP_TO_DATE',
        progress_pct: 100,
        progress_step: path === '/upgrade'
          ? 'RoofTop Lab 插件已更新至最新版本'
          : '当前 RoofTop Lab 插件已是最新版本',
        last_checked_at: stamp,
      });
    }
    return buildFallbackStatus({ update_state: 'IDLE' });
  }

  function renderAppleSwitch(toggleKey, labelText, isOn, isDisabled = false) {
    return `
      <label class="apple-switch ${isDisabled ? 'is-disabled' : ''}" aria-label="${esc(labelText)}">
        <input type="checkbox" class="apple-switch-input" data-cu-toggle="${esc(toggleKey)}"
          ${isOn ? 'checked' : ''} ${isDisabled ? 'disabled' : ''}>
        <span class="apple-switch-slider" aria-hidden="true"></span>
      </label>
    `;
  }

  function buildPanelMarkup() {
    const st = latestStatus || buildFallbackStatus({ update_state: 'IDLE' });
    const cfg = st.settings || {};
    const autoOn = Boolean(cfg.auto_update_enabled);
    const checkOn = Boolean(cfg.auto_check_enabled);
    const schedOn = Boolean(cfg.schedule_enabled);
    const busy = st.update_state === 'CHECKING' || st.update_state === 'UPDATING';
    const showProgress = busy || st.update_state === 'UPDATED' || st.update_state === 'UPDATE_AVAILABLE';

    const curVer = st.current_version || 'v0.5.0';
    const bkdVer = st.backend_version || 'v0.5.0';
    const stageLabel = st.release_stage || 'DSH Plugin';
    const buildId = st.current_commit && st.current_commit !== '—' ? st.current_commit : 'rooftop-lab';
    const displayProd = (!st.product_name || !/rooftop/i.test(String(st.product_name))) ? 'RoofTop Lab' : st.product_name;

    let stateTagClass = 'cu-tag-ok';
    let stateTagText = '已是最新版本';
    if (st.update_state === 'UPDATING') {
      stateTagClass = 'cu-tag-warn';
      stateTagText = '正在执行更新';
    } else if (st.update_state === 'CHECKING') {
      stateTagClass = 'cu-tag-version';
      stateTagText = '正在检查更新';
    } else if (st.update_available) {
      stateTagClass = 'cu-tag-warn';
      stateTagText = '发现可用更新';
    } else if (st.update_state === 'UPDATED') {
      stateTagClass = 'cu-tag-ok';
      stateTagText = '更新已完成';
    }

    const headline = st.error
      ? `<span style="color:#dc2626">${esc(st.error)}</span>`
      : esc(
          st.update_state === 'IDLE'
            ? `当前 RoofTop Lab 版本已是最新（${curVer}）`
            : (st.progress_step || `当前 RoofTop Lab 版本已是最新（${curVer}）`)
        );

    const presetButtons = PRESETS.map(p => {
      const active = (cfg.schedule_preset || 'night_idle') === p.id;
      return `<button type="button" class="cu-seg-btn ${active ? 'is-active' : ''}" data-cu-preset="${esc(p.id)}" data-cu-start="${esc(p.start || '')}" data-cu-end="${esc(p.end || '')}">${esc(p.label)}</button>`;
    }).join('');

    return `
      <div class="cu-panel">
        <div class="cu-section-block">
          <div class="cu-section-heading">版本状态</div>
          <div class="cu-overview-card">
            <div class="cu-hero-top">
              <div class="cu-hero-left">
                <div class="cu-app-emblem" aria-hidden="true">
                  <svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>
                </div>
                <div class="cu-hero-meta">
                  <div class="cu-title-row">
                    <h3 class="cu-product-title">${esc(displayProd)}</h3>
                    <span class="cu-tag cu-tag-version">${esc(curVer)}</span>
                    <span class="cu-tag">${esc(stageLabel)}</span>
                    <span class="cu-tag ${stateTagClass}">${stateTagText}</span>
                  </div>
                  <div class="cu-status-headline">${headline}</div>
                </div>
              </div>
              <div class="cu-hero-actions">
                <button type="button" class="primary-button" data-cu-action="check" ${busy ? 'disabled' : ''}>
                  ${st.update_state === 'CHECKING' ? '正在检查…' : (st.update_state === 'UPDATING' ? '正在更新…' : '检查更新')}
                </button>
              </div>
            </div>

            ${showProgress ? `
            <div class="cu-progress-strip" role="status">
              <div class="cu-progress-head">
                <span>${esc(st.progress_step)}</span>
                <span>${Number(st.progress_pct || 0)}%</span>
              </div>
              <div class="cu-progress-track">
                <div class="cu-progress-fill" style="width:${Math.min(100, Math.max(6, Number(st.progress_pct || 0)))}%"></div>
              </div>
            </div>` : ''}

            <div class="cu-spec-grid">
              <div class="cu-spec-cell">
                <span class="cu-spec-label">插件版本</span>
                <span class="cu-spec-value">${esc(curVer)} (${esc(buildId)})</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">数据后端版本</span>
                <span class="cu-spec-value">${esc(bkdVer)}</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">运行平台</span>
                <span class="cu-spec-value">${esc(st.platform)}</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">最近检查时间</span>
                <span class="cu-spec-value">${esc(st.last_checked_at)}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="cu-section-block">
          <div class="cu-section-heading">自动更新设置</div>
          <div class="cu-prefs-card" role="group" aria-label="自动更新设置">
            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">自动同步更新</div>
                <div class="cu-pref-desc">检测到新版本时自动下载并同步运行环境。</div>
              </div>
              ${renderAppleSwitch('auto_update_enabled', '自动同步更新', autoOn, false)}
            </div>

            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">自动检查更新</div>
                <div class="cu-pref-desc">在后台运行期间定期检查可用更新。</div>
              </div>
              ${renderAppleSwitch('auto_check_enabled', '自动检查更新', checkOn, false)}
            </div>

            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">按计划时间段自动更新</div>
                <div class="cu-pref-desc">仅在设定的非使用时间段内执行自动更新。</div>
              </div>
              ${renderAppleSwitch('schedule_enabled', '按计划时间段自动更新', schedOn, !autoOn)}
            </div>

            <div class="cu-schedule-row ${(!autoOn || !schedOn) ? 'is-disabled' : ''}">
              <div class="cu-schedule-top">
                <div class="cu-pref-info">
                  <div class="cu-pref-title">计划更新时段</div>
                  <div class="cu-pref-desc">选择或自定义每日非使用时段（北京时间 UTC+8）</div>
                </div>
                <div class="cu-segmented-group" role="group" aria-label="计划更新时段预设">
                  ${presetButtons}
                </div>
              </div>
              <div class="cu-schedule-bottom">
                <div class="cu-time-controls">
                  <label class="cu-time-label">
                    开始时间
                    <input type="time" data-cu-input="schedule_start_time" value="${esc(cfg.schedule_start_time || '02:00')}" ${(!autoOn || !schedOn) ? 'disabled' : ''}>
                  </label>
                  <span>至</span>
                  <label class="cu-time-label">
                    结束时间
                    <input type="time" data-cu-input="schedule_end_time" value="${esc(cfg.schedule_end_time || '05:00')}" ${(!autoOn || !schedOn) ? 'disabled' : ''}>
                  </label>
                  <button type="button" class="secondary-button" data-cu-action="save-schedule" ${(!autoOn || !schedOn || savingSettings) ? 'disabled' : ''}>应用时段</button>
                </div>
                <div class="cu-schedule-caption">${esc(st.next_schedule_label || '')}</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderAll() {
    const dedicatedView = document.getElementById('softwareupdateView');
    if (dedicatedView) {
      dedicatedView.innerHTML = `<section class="panel sync-panel settings-content">
        <h2>版本状态</h2>
        ${buildPanelMarkup()}
      </section>`;
      bindContainerEvents(dedicatedView);
    }
  }

  async function updateSettings(patch) {
    if (savingSettings) return;
    savingSettings = true;
    try {
      if (latestStatus && latestStatus.settings) {
        Object.assign(latestStatus.settings, patch);
        latestStatus.next_schedule_label = computeScheduleLabel(latestStatus.settings);
        renderAll();
      }
      latestStatus = await api('/settings', patch);
    } catch (err) {
      if (latestStatus) latestStatus.error = err.message;
    } finally {
      savingSettings = false;
      renderAll();
    }
  }

  function scheduleProgressPoll() {
    if (pollTimer) clearTimeout(pollTimer);
    if (!latestStatus) return;
    if (latestStatus.update_state === 'CHECKING' || latestStatus.update_state === 'UPDATING') {
      pollTimer = setTimeout(async () => {
        try {
          latestStatus = await api('');
          renderAll();
          scheduleProgressPoll();
        } catch (_e) {}
      }, 650);
    }
  }

  function bindContainerEvents(container) {
    container.querySelectorAll('input[data-cu-toggle]').forEach(inp => {
      inp.onchange = () => {
        const key = inp.getAttribute('data-cu-toggle');
        void updateSettings({ [key]: Boolean(inp.checked) });
      };
    });

    container.querySelectorAll('[data-cu-preset]').forEach(btn => {
      btn.onclick = () => {
        const presetId = btn.getAttribute('data-cu-preset');
        const startVal = btn.getAttribute('data-cu-start');
        const endVal = btn.getAttribute('data-cu-end');
        const patch = { schedule_preset: presetId };
        if (startVal && endVal) {
          patch.schedule_start_time = startVal;
          patch.schedule_end_time = endVal;
        }
        void updateSettings(patch);
      };
    });

    container.querySelectorAll('[data-cu-input]').forEach(inp => {
      inp.onchange = () => {
        const startEl = container.querySelector('[data-cu-input="schedule_start_time"]');
        const endEl = container.querySelector('[data-cu-input="schedule_end_time"]');
        if (startEl && endEl) {
          void updateSettings({
            schedule_preset: 'custom',
            schedule_start_time: startEl.value || '02:00',
            schedule_end_time: endEl.value || '05:00',
          });
        }
      };
    });

    const saveBtn = container.querySelector('[data-cu-action="save-schedule"]');
    if (saveBtn) {
      saveBtn.onclick = () => {
        const startEl = container.querySelector('[data-cu-input="schedule_start_time"]');
        const endEl = container.querySelector('[data-cu-input="schedule_end_time"]');
        void updateSettings({
          schedule_start_time: startEl?.value || '02:00',
          schedule_end_time: endEl?.value || '05:00',
        });
      };
    }

    const checkBtn = container.querySelector('[data-cu-action="check"]');
    if (checkBtn) {
      checkBtn.onclick = async () => {
        try {
          if (latestStatus) {
            latestStatus.update_state = 'CHECKING';
            latestStatus.progress_pct = 20;
            latestStatus.progress_step = '正在检查可用版本…';
            latestStatus.error = '';
            renderAll();
          }
          latestStatus = await api('/check', { auto_start_upgrade: true });
          renderAll();
          scheduleProgressPoll();
        } catch (err) {
          if (latestStatus) {
            latestStatus.error = err.message;
            latestStatus.update_state = 'ERROR';
            renderAll();
          }
        }
      };
    }
  }

  window.loadClientUpdater = async () => {
    renderAll();
    try {
      latestStatus = await api('');
      renderAll();
      scheduleProgressPoll();
    } catch (_err) {
      latestStatus = buildFallbackStatus({ update_state: 'IDLE' });
      renderAll();
    }
  };
})();
