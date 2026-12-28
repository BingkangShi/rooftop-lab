/* RoofTop Lab Zero-VPN Plugin Auto-Update & Scheduled Update Manager */
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const STORAGE_KEY = 'rooftop_client_update_prefs_v062';
  const DEFAULT_UPDATE_CMD = 'npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update';
  const AGENT_HOSTS = [
    { id: 'dsh', label: 'DSH', full: 'DeepSeek Harness (DSH)' },
    { id: 'antigravity', label: 'Antigravity', full: 'Google Antigravity' },
    { id: 'codex', label: 'Codex', full: 'OpenAI Codex' },
    { id: 'workbuddy', label: 'WorkBuddy', full: 'Tencent WorkBuddy' },
    { id: 'hermes', label: 'Hermes', full: 'Hermes Agent' },
  ];
  const PRESETS = [
    { id: 'night_idle', zh: '02:00 – 05:00 凌晨', en: '02:00 – 05:00 Night', start: '02:00', end: '05:00' },
    { id: 'after_close', zh: '22:00 – 01:00 夜间', en: '22:00 – 01:00 Late', start: '22:00', end: '01:00' },
    { id: 'midday_break', zh: '11:45 – 12:45 午间', en: '11:45 – 12:45 Midday', start: '11:45', end: '12:45' },
    { id: 'custom', zh: '自定义时段', en: 'Custom', start: null, end: null },
  ];

  function isEn() {
    return Boolean(window.RoofTopI18n?.isEn?.());
  }

  function t(zh, en) {
    return isEn() ? en : zh;
  }

  function injectScopedStyles() {
    if (typeof document === 'undefined' || document.getElementById('rt-plugin-updater-extra-css')) return;
    const style = document.createElement('style');
    style.id = 'rt-plugin-updater-extra-css';
    style.textContent = `
      #softwareupdateView .cu-agent-chips { display: flex; flex-wrap: wrap; gap: 8px; padding: 14px 20px; border-top: 1px solid var(--line, rgba(148,163,184,0.14)); }
      #softwareupdateView .cu-agent-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid var(--line, rgba(148,163,184,0.22)); background: rgba(148,163,184,0.08); color: var(--muted, #94a3b8); }
      #softwareupdateView .cu-agent-chip.is-detected { border-color: rgba(37,99,235,0.38); background: rgba(37,99,235,0.12); color: var(--accent, #60a5fa); }
      #softwareupdateView .cu-agent-chip.is-updated { border-color: rgba(52,199,89,0.45); background: rgba(52,199,89,0.14); color: #22c55e; }
      #softwareupdateView .cu-agent-dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
      #softwareupdateView .cu-notes-box { padding: 14px 20px; border-top: 1px solid var(--line, rgba(148,163,184,0.14)); }
      #softwareupdateView .cu-notes-title { font-size: 12px; font-weight: 600; color: var(--muted, #94a3b8); margin-bottom: 8px; }
      #softwareupdateView .cu-notes-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; font-size: 13px; color: var(--text, #e2e8f0); }
      #softwareupdateView .cu-log-box { padding: 10px 14px; margin: 0 20px 14px; border-radius: 8px; background: rgba(15,23,42,0.45); border: 1px solid var(--line, rgba(148,163,184,0.18)); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; line-height: 1.5; max-height: 120px; overflow-y: auto; color: var(--muted, #cbd5e1); }
      #softwareupdateView .cu-reconnect-banner { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 18px; border-radius: 12px; background: rgba(37,99,235,0.14); border: 1px solid rgba(59,130,246,0.38); color: var(--text, #e2e8f0); font-size: 13px; font-weight: 600; }
      #softwareupdateView .cu-cli-details { border-radius: 12px; background: var(--panel, #ffffff); border: 1px solid var(--line, rgba(148,163,184,0.16)); padding: 12px 18px; }
      #softwareupdateView .cu-cli-details summary { cursor: pointer; font-size: 13px; font-weight: 600; color: var(--text, #e2e8f0); user-select: none; }
      #softwareupdateView .cu-cli-row { display: flex; align-items: center; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
      #softwareupdateView .cu-cli-code { flex: 1; min-width: 240px; padding: 9px 12px; border-radius: 8px; background: rgba(15,23,42,0.55); border: 1px solid var(--line, rgba(148,163,184,0.22)); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; color: #93c5fd; word-break: break-all; }
      html[data-theme="light"] #softwareupdateView .cu-cli-code, html[data-theme="light"] #softwareupdateView .cu-log-box { background: rgba(15,23,42,0.06); color: #1e3a8a; }
    `;
    document.head.appendChild(style);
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
    if (!cfg.auto_update_enabled) {
      return t('自动更新已停用（仅通过手动触发执行版本更新）', 'Auto-update disabled (manual updates only)');
    }
    if (!cfg.schedule_enabled) {
      return t('检测到新版本后立即在后台执行静默更新', 'Silently update in the background as soon as a new version is found');
    }
    const startT = cfg.schedule_start_time || '02:00';
    const endT = cfg.schedule_end_time || '05:00';
    return t(
      `计划执行时段：每日 ${startT} – ${endT}（北京时间）`,
      `Scheduled Window: Daily ${startT} – ${endT} (UTC+8)`
    );
  }

  function buildFallbackPluginStatus(overrides = {}) {
    return {
      ok: true,
      package_name: 'rooftop-lab',
      product_name: 'RoofTop Lab',
      platform: detectLocalPlatform(),
      current_version: '0.6.2',
      latest_version: '0.6.2',
      update_available: false,
      installed_agents: [],
      update_command: DEFAULT_UPDATE_CMD,
      npm_registry: 'https://registry.npmmirror.com',
      bundle_available: false,
      release_notes: [],
      last_checked_at: '',
      last_updated_at: '',
      source: '',
      state: 'IDLE',
      progress_pct: 0,
      progress_step: '',
      log_lines: [],
      updated_hosts: [],
      error: '',
      restarting_sidecar: false,
      ...overrides,
    };
  }

  let pluginStatus = buildFallbackPluginStatus();
  let clientPrefs = loadLocalPrefs();
  let nextScheduleLabel = computeScheduleLabel(clientPrefs);
  let pollTimer = null;
  let reconnectTimer = null;
  let reconnecting = false;
  let savingSettings = false;
  let copiedCmd = false;

  async function pluginApi(path, body) {
    const opts = body === undefined
      ? { method: 'GET' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const resp = await fetch('/api/system/plugin-update' + path, opts);
    if (resp.status === 404) {
      // Graceful fallback to legacy /api/system/client-update
      const legacyPath = path === '/status' ? '' : path;
      const fallbackResp = await fetch('/api/system/client-update' + legacyPath, opts);
      const fallbackData = await fallbackResp.json();
      if (!fallbackResp.ok) throw new Error(fallbackData.error || t('版本服务请求失败', 'Version service request failed'));
      return {
        ...buildFallbackPluginStatus(),
        current_version: String(fallbackData.plugin_version || fallbackData.current_version || '0.6.2').replace(/^v/i, ''),
        latest_version: String(fallbackData.plugin_version || fallbackData.latest_version || '0.6.2').replace(/^v/i, ''),
        update_available: Boolean(fallbackData.update_available),
        installed_agents: Array.isArray(fallbackData.installed_agents) ? fallbackData.installed_agents : [],
        release_notes: Array.isArray(fallbackData.release_notes) ? fallbackData.release_notes : [],
        last_checked_at: fallbackData.last_checked_at || '',
        state: fallbackData.update_state === 'UPDATING' ? 'INSTALLING' : (fallbackData.update_state || 'IDLE'),
        progress_pct: Number(fallbackData.progress_pct || 0),
        progress_step: fallbackData.progress_step || '',
        error: fallbackData.error || '',
      };
    }
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || t('插件更新服务请求失败', 'Plugin update request failed'));
    return data;
  }

  async function fetchClientPrefs() {
    try {
      const resp = await fetch('/api/system/client-update');
      if (!resp.ok) return;
      const data = await resp.json();
      if (data && data.settings) {
        clientPrefs = saveLocalPrefs(data.settings);
        nextScheduleLabel = data.next_schedule_label || computeScheduleLabel(clientPrefs);
      }
    } catch (_e) {}
  }

  async function saveClientPrefsApi(patch) {
    clientPrefs = saveLocalPrefs(patch);
    nextScheduleLabel = computeScheduleLabel(clientPrefs);
    try {
      const resp = await fetch('/api/system/client-update/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data && data.settings) {
          clientPrefs = saveLocalPrefs(data.settings);
          nextScheduleLabel = data.next_schedule_label || computeScheduleLabel(clientPrefs);
        }
      }
    } catch (_e) {}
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

  function formatVersion(v) {
    const clean = String(v || '0.6.2').trim().replace(/^v/i, '');
    return `v${clean}`;
  }

  function sourceLabel(src) {
    if (src === 'data_backend') return t('数据后端直连 (P2P)', 'Data Backend (P2P)');
    if (src === 'npmmirror') return t('国内 npmmirror 镜像', 'China npmmirror');
    return t('本地版本校验', 'Local');
  }

  function buildPanelMarkup() {
    const st = pluginStatus || buildFallbackPluginStatus();
    const cfg = clientPrefs || loadLocalPrefs();
    const autoOn = Boolean(cfg.auto_update_enabled);
    const checkOn = Boolean(cfg.auto_check_enabled);
    const schedOn = Boolean(cfg.schedule_enabled);

    const state = String(st.state || 'IDLE').toUpperCase();
    const busy = ['CHECKING', 'DOWNLOADING', 'INSTALLING', 'RESTARTING'].includes(state) || reconnecting;
    const showProgress = busy || state === 'UPDATED';

    const curVer = formatVersion(st.current_version);
    const latVer = formatVersion(st.latest_version || st.current_version);
    const updateAvail = Boolean(st.update_available);

    let stateTagClass = 'cu-tag-ok';
    let stateTagText = t('已是最新版本', 'Up to Date');
    if (reconnecting || state === 'RESTARTING') {
      stateTagClass = 'cu-tag-warn';
      stateTagText = t('正在重启服务', 'Restarting Sidecar');
    } else if (state === 'DOWNLOADING' || state === 'INSTALLING') {
      stateTagClass = 'cu-tag-warn';
      stateTagText = t('正在更新插件', 'Updating Plugin');
    } else if (state === 'CHECKING') {
      stateTagClass = 'cu-tag-version';
      stateTagText = t('正在检查更新', 'Checking…');
    } else if (state === 'ERROR') {
      stateTagClass = 'cu-tag-warn';
      stateTagText = t('更新异常', 'Update Error');
    } else if (updateAvail) {
      stateTagClass = 'cu-tag-warn';
      stateTagText = t(`发现新版本 ${latVer}`, `New ${latVer} Available`);
    } else if (state === 'UPDATED') {
      stateTagClass = 'cu-tag-ok';
      stateTagText = t('更新已完成', 'Updated');
    }

    const headline = st.error
      ? `<span style="color:#dc2626">${esc(st.error)}</span>`
      : esc(
          st.progress_step
            || (updateAvail
              ? t(`检测到 RoofTop Lab 新版本 ${latVer}，支持免翻墙一键无损更新全部已安装客户端。`, `RoofTop Lab ${latVer} is available for zero-VPN lossless one-click upgrade.`)
              : t(`当前 RoofTop Lab 插件已是最新版本（${curVer}）`, `RoofTop Lab plugin is up to date (${curVer})`))
        );

    const detectedSet = new Set(Array.isArray(st.installed_agents) ? st.installed_agents : []);
    const updatedSet = new Set(Array.isArray(st.updated_hosts) ? st.updated_hosts : []);
    const agentChipsHtml = AGENT_HOSTS.map(host => {
      const isUpd = updatedSet.has(host.id);
      const isDet = detectedSet.has(host.id) || isUpd;
      const cls = isUpd ? 'is-updated' : (isDet ? 'is-detected' : '');
      const suffix = isUpd ? ' ✓' : (isDet ? '' : ` (${t('未安装', 'Not detected')})`);
      return `<span class="cu-agent-chip ${cls}" title="${esc(host.full)}"><span class="cu-agent-dot" aria-hidden="true"></span>${esc(host.label)}${esc(suffix)}</span>`;
    }).join('');

    const notes = Array.isArray(st.release_notes) ? st.release_notes.filter(Boolean) : [];
    const notesHtml = notes.length ? `
      <div class="cu-notes-box">
        <div class="cu-notes-title">${esc(t('更新说明', 'Release Notes'))}</div>
        <ul class="cu-notes-list">${notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>
      </div>
    ` : '';

    const logs = Array.isArray(st.log_lines) ? st.log_lines.filter(Boolean) : [];
    const logsHtml = logs.length ? `
      <div class="cu-log-box" role="log">${logs.map(l => `<div>${esc(l)}</div>`).join('')}</div>
    ` : '';

    const reconnectHtml = (reconnecting || state === 'RESTARTING') ? `
      <div class="cu-reconnect-banner" role="status">
        <span>${esc(t('本地投研服务正在重启并加载新版本，恢复后将自动刷新页面…', 'Local sidecar is restarting with the new version; page will auto-reload once online…'))}</span>
        <button type="button" class="secondary-button" data-cu-action="reload-now">${esc(t('立即刷新', 'Reload Now'))}</button>
      </div>
    ` : '';

    const presetButtons = PRESETS.map(p => {
      const active = (cfg.schedule_preset || 'night_idle') === p.id;
      return `<button type="button" class="cu-seg-btn ${active ? 'is-active' : ''}" data-cu-preset="${esc(p.id)}" data-cu-start="${esc(p.start || '')}" data-cu-end="${esc(p.end || '')}">${esc(isEn() ? p.en : p.zh)}</button>`;
    }).join('');

    const cliCmd = st.update_command || DEFAULT_UPDATE_CMD;

    return `
      <div class="cu-panel" data-no-i18n="1">
        ${reconnectHtml}

        <div class="cu-section-block">
          <div class="cu-section-heading">${esc(t('插件版本与多端自动更新', 'Plugin Version & Auto-Update'))}</div>
          <div class="cu-overview-card">
            <div class="cu-hero-top">
              <div class="cu-hero-left">
                <div class="cu-app-emblem" aria-hidden="true">
                  <svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>
                </div>
                <div class="cu-hero-meta">
                  <div class="cu-title-row">
                    <h3 class="cu-product-title">RoofTop Lab</h3>
                    <span class="cu-tag cu-tag-version">${esc(curVer)}</span>
                    ${updateAvail ? `<span class="cu-tag cu-tag-version">→ ${esc(latVer)}</span>` : ''}
                    <span class="cu-tag ${stateTagClass}">${esc(stateTagText)}</span>
                  </div>
                  <div class="cu-status-headline">${headline}</div>
                </div>
              </div>
              <div class="cu-hero-actions">
                <button type="button" class="secondary-button" data-cu-action="check" ${busy ? 'disabled' : ''}>
                  ${esc(state === 'CHECKING' ? t('正在检查…', 'Checking…') : t('检查更新', 'Check for Updates'))}
                </button>
                <button type="button" class="primary-button" data-cu-action="upgrade" ${busy ? 'disabled' : ''}>
                  ${esc(
                    busy && state !== 'CHECKING'
                      ? t('正在更新…', 'Updating…')
                      : (updateAvail ? t('立即更新插件', 'Update Plugin Now') : t('重新同步 / 升级插件', 'Update Plugin Now'))
                  )}
                </button>
              </div>
            </div>

            ${showProgress ? `
            <div class="cu-progress-strip" role="status">
              <div class="cu-progress-head">
                <span>${esc(st.progress_step || t('正在处理…', 'Working…'))}</span>
                <span>${Number(st.progress_pct || 0)}%</span>
              </div>
              <div class="cu-progress-track">
                <div class="cu-progress-fill" style="width:${Math.min(100, Math.max(8, Number(st.progress_pct || 0)))}%"></div>
              </div>
            </div>` : ''}

            ${logsHtml}

            <div class="cu-spec-grid">
              <div class="cu-spec-cell">
                <span class="cu-spec-label">${esc(t('当前版本', 'Current Version'))}</span>
                <span class="cu-spec-value">${esc(curVer)}</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">${esc(t('最新可用版本', 'Latest Available'))}</span>
                <span class="cu-spec-value">${esc(latVer)}</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">${esc(t('更新通道', 'Update Source'))}</span>
                <span class="cu-spec-value">${esc(sourceLabel(st.source))}</span>
              </div>
              <div class="cu-spec-cell">
                <span class="cu-spec-label">${esc(t('最近检查时间', 'Last Checked'))}</span>
                <span class="cu-spec-value">${esc(st.last_checked_at || t('尚未检查', 'Not checked yet'))}</span>
              </div>
            </div>

            <div class="cu-agent-chips" aria-label="${esc(t('已检测到的 Agent 客户端', 'Detected Agent Apps'))}">
              ${agentChipsHtml}
            </div>

            ${notesHtml}
          </div>
        </div>

        <div class="cu-section-block">
          <details class="cu-cli-details">
            <summary>${esc(t('终端免翻墙一行更新命令', 'One-Line Zero-VPN Terminal Update Command'))}</summary>
            <div class="cu-cli-row">
              <code class="cu-cli-code" id="cuCliUpdateCmd">${esc(cliCmd)}</code>
              <button type="button" class="secondary-button" data-cu-action="copy-cli">
                ${esc(copiedCmd ? t('✓ 已复制', '✓ Copied') : t('复制命令', 'Copy'))}
              </button>
            </div>
          </details>
        </div>

        <div class="cu-section-block">
          <div class="cu-section-heading">${esc(t('自动更新偏好设置', 'Automatic Update Preferences'))}</div>
          <div class="cu-prefs-card" role="group" aria-label="${esc(t('自动更新偏好设置', 'Automatic Update Preferences'))}">
            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">${esc(t('自动同步更新', 'Automatic Updates'))}</div>
                <div class="cu-pref-desc">${esc(t('检测到新版本时自动下载并无损同步运行环境与插件。', 'Automatically download and losslessly sync updates when available.'))}</div>
              </div>
              ${renderAppleSwitch('auto_update_enabled', t('自动同步更新', 'Automatic Updates'), autoOn, false)}
            </div>

            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">${esc(t('自动检查更新', 'Check Automatically'))}</div>
                <div class="cu-pref-desc">${esc(t('在后台运行期间定期检查可用更新。', 'Periodically check for new RoofTop Lab plugin versions in the background.'))}</div>
              </div>
              ${renderAppleSwitch('auto_check_enabled', t('自动检查更新', 'Check Automatically'), checkOn, false)}
            </div>

            <div class="cu-pref-row">
              <div class="cu-pref-info">
                <div class="cu-pref-title">${esc(t('按计划时间段自动更新', 'Scheduled Update Window'))}</div>
                <div class="cu-pref-desc">${esc(t('仅在设定的非使用时间段内执行自动更新。', 'Only install automatic updates during your chosen idle window.'))}</div>
              </div>
              ${renderAppleSwitch('schedule_enabled', t('按计划时间段自动更新', 'Scheduled Update Window'), schedOn, !autoOn)}
            </div>

            <div class="cu-schedule-row ${(!autoOn || !schedOn) ? 'is-disabled' : ''}">
              <div class="cu-schedule-top">
                <div class="cu-pref-info">
                  <div class="cu-pref-title">${esc(t('计划更新时段', 'Idle Window'))}</div>
                  <div class="cu-pref-desc">${esc(t('选择或自定义每日非使用时段（北京时间 UTC+8）', 'Select or customize your daily idle window (UTC+8)'))}</div>
                </div>
                <div class="cu-segmented-group" role="group" aria-label="${esc(t('计划更新时段预设', 'Idle Window Presets'))}">
                  ${presetButtons}
                </div>
              </div>
              <div class="cu-schedule-bottom">
                <div class="cu-time-controls">
                  <label class="cu-time-label">
                    ${esc(t('开始时间', 'Start'))}
                    <input type="time" data-cu-input="schedule_start_time" value="${esc(cfg.schedule_start_time || '02:00')}" ${(!autoOn || !schedOn) ? 'disabled' : ''}>
                  </label>
                  <span>${esc(t('至', 'to'))}</span>
                  <label class="cu-time-label">
                    ${esc(t('结束时间', 'End'))}
                    <input type="time" data-cu-input="schedule_end_time" value="${esc(cfg.schedule_end_time || '05:00')}" ${(!autoOn || !schedOn) ? 'disabled' : ''}>
                  </label>
                  <button type="button" class="secondary-button" data-cu-action="save-schedule" ${(!autoOn || !schedOn || savingSettings) ? 'disabled' : ''}>${esc(t('应用时段', 'Apply'))}</button>
                </div>
                <div class="cu-schedule-caption">${esc(nextScheduleLabel || computeScheduleLabel(cfg))}</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderAll() {
    injectScopedStyles();
    const dedicatedView = document.getElementById('softwareupdateView');
    if (dedicatedView) {
      dedicatedView.innerHTML = `<section class="panel sync-panel settings-content" data-no-i18n="1">
        <h2>${esc(t('版本与更新', 'Updates'))}</h2>
        ${buildPanelMarkup()}
      </section>`;
      bindContainerEvents(dedicatedView);
    }
  }

  function startReconnectLoop() {
    if (reconnectTimer) return;
    reconnecting = true;
    renderAll();
    const startedAt = Date.now();
    let attempts = 0;
    const probe = async () => {
      attempts += 1;
      try {
        // Wait at least 1.5s after graceful restart trigger so we never match the exiting old sidecar
        if (Date.now() - startedAt >= 1500) {
          const resp = await fetch('/api/plugins', { cache: 'no-store' });
          if (resp.ok && attempts >= 2) {
            reconnecting = false;
            reconnectTimer = null;
            try { window.parent?.postMessage({ type: 'rooftop-lab:plugin-updated' }, '*'); } catch (_e) {}
            location.reload();
            return;
          }
        }
      } catch (_e) {
        // Sidecar still restarting
      }
      if (attempts < 45) {
        reconnectTimer = setTimeout(probe, 1000);
      } else {
        reconnecting = false;
        reconnectTimer = null;
        renderAll();
      }
    };
    reconnectTimer = setTimeout(probe, 1200);
  }

  function scheduleProgressPoll() {
    if (pollTimer) clearTimeout(pollTimer);
    if (!pluginStatus) return;
    const st = String(pluginStatus.state || '').toUpperCase();
    if (st === 'RESTARTING') {
      startReconnectLoop();
      return;
    }
    if (['CHECKING', 'DOWNLOADING', 'INSTALLING'].includes(st)) {
      pollTimer = setTimeout(async () => {
        try {
          pluginStatus = await pluginApi('/status');
          window.renderPluginUpdateBadge?.(pluginStatus);
          renderAll();
          scheduleProgressPoll();
        } catch (_e) {
          // Connection dropped mid-upgrade -> sidecar likely restarting
          startReconnectLoop();
        }
      }, 750);
    }
  }

  async function updateSettings(patch) {
    if (savingSettings) return;
    savingSettings = true;
    renderAll();
    try {
      await saveClientPrefsApi(patch);
    } finally {
      savingSettings = false;
      renderAll();
    }
  }

  async function copyCliCommand(cmd) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(cmd);
      } else {
        const ta = document.createElement('textarea');
        ta.value = cmd;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      copiedCmd = true;
      renderAll();
      setTimeout(() => {
        copiedCmd = false;
        renderAll();
      }, 2000);
    } catch (_e) {}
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
          pluginStatus = {
            ...pluginStatus,
            state: 'CHECKING',
            progress_pct: 25,
            progress_step: t('正在检查最新版本…', 'Checking for updates…'),
            error: '',
          };
          renderAll();
          pluginStatus = await pluginApi('/check', { force: true });
          window.renderPluginUpdateBadge?.(pluginStatus);
          renderAll();
          scheduleProgressPoll();
        } catch (err) {
          pluginStatus = { ...pluginStatus, state: 'ERROR', error: err.message };
          renderAll();
        }
      };
    }

    const upgradeBtn = container.querySelector('[data-cu-action="upgrade"]');
    if (upgradeBtn) {
      upgradeBtn.onclick = async () => {
        try {
          pluginStatus = {
            ...pluginStatus,
            state: 'DOWNLOADING',
            progress_pct: 15,
            progress_step: t('正在启动免翻墙一键插件更新…', 'Starting zero-VPN one-click plugin upgrade…'),
            error: '',
          };
          renderAll();
          pluginStatus = await pluginApi('/upgrade', { restart_sidecar: true });
          renderAll();
          scheduleProgressPoll();
        } catch (err) {
          pluginStatus = { ...pluginStatus, state: 'ERROR', error: err.message };
          renderAll();
        }
      };
    }

    const copyBtn = container.querySelector('[data-cu-action="copy-cli"]');
    if (copyBtn) {
      copyBtn.onclick = () => {
        void copyCliCommand(pluginStatus?.update_command || DEFAULT_UPDATE_CMD);
      };
    }

    const reloadBtn = container.querySelector('[data-cu-action="reload-now"]');
    if (reloadBtn) {
      reloadBtn.onclick = () => location.reload();
    }
  }

  window.addEventListener?.('rooftop:lang-changed', () => {
    const dedicatedView = document.getElementById('softwareupdateView');
    if (dedicatedView && dedicatedView.classList.contains('active')) {
      renderAll();
    }
  });

  window.loadClientUpdater = async () => {
    renderAll();
    try {
      const [pStatus] = await Promise.all([
        pluginApi('/status'),
        fetchClientPrefs(),
      ]);
      pluginStatus = pStatus;
      renderAll();
      if (!pluginStatus.last_checked_at) {
        pluginStatus = await pluginApi('/check', { force: false });
        window.renderPluginUpdateBadge?.(pluginStatus);
        renderAll();
      }
      scheduleProgressPoll();
    } catch (_err) {
      pluginStatus = buildFallbackPluginStatus({ state: 'IDLE', last_checked_at: formatNowCn() });
      renderAll();
    }
  };
})();
