/* RoofTop Lab — Topbar MCP/User/Membership Status Controller & Plugin Settings #userinfoView */
(() => {
  'use strict';

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const isEn = () => {
    if (typeof window !== 'undefined' && window.RoofTopI18n && typeof window.RoofTopI18n.isEn === 'function') {
      return Boolean(window.RoofTopI18n.isEn());
    }
    return typeof document !== 'undefined' && String(document.documentElement?.lang || '').toLowerCase().startsWith('en');
  };

  const state = {
    dbStatus: null,
    authStatus: null,
    profile: null,
    loadedOnce: false,
    inFlight: null,
    authDrawerOpen: false,
    authTab: 'login', // 'login' | 'register'
    busyAction: '',
    profileNotice: null, // { ok: boolean, text: string }
    authNotice: null,    // { ok: boolean, text: string }
    payNotice: null,     // { ok: boolean, text: string }
  };

  function resolveHostAgentApp() {
    try {
      const qsAgent = new URLSearchParams(window.location.search).get('agent_app');
      if (qsAgent && qsAgent.trim()) {
        try { sessionStorage.setItem('rooftop.host_agent_app', qsAgent.trim()); } catch (_) {}
        return qsAgent.trim();
      }
      if (window.__ROOFTOP_DSH_PROXY_BASE__) {
        return 'DeepSeek Harness (DSH)';
      }
      const saved = sessionStorage.getItem('rooftop.host_agent_app');
      if (saved && saved.trim()) return saved.trim();
    } catch (_) {}
    return '';
  }

  async function fetchJson(url, options = undefined) {
    const opts = { cache: 'no-store', ...(options || {}) };
    const hostAgent = resolveHostAgentApp();
    if (hostAgent) {
      opts.headers = {
        ...(opts.headers || {}),
        'X-Rooftop-Agent-App': encodeURIComponent(hostAgent),
        'X-Rooftop-Endpoint-Kind': 'agent_plugin',
      };
    }
    const resp = await fetch(url, opts);
    let data = null;
    try {
      data = await resp.json();
    } catch (_) {
      data = null;
    }
    if (!resp.ok) {
      const msg = (data && (data.message || data.error)) || `HTTP ${resp.status}`;
      const err = new Error(String(msg));
      err.payload = data;
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function isDataBackendConnected(dbPayload) {
    if (!dbPayload || typeof dbPayload !== 'object') return false;
    return Boolean(
      dbPayload.status === 'CONNECTED' ||
      dbPayload.connected === true ||
      dbPayload.reachable === true ||
      (dbPayload.backend && dbPayload.backend.status === 'ok')
    );
  }

  function computeDisplaySnapshot(d = undefined) {
    const db = (d && d.dbStatus !== undefined) ? d.dbStatus : state.dbStatus;
    const auth = (d && d.authStatus !== undefined) ? d.authStatus : state.authStatus;
    const prof = (d && d.profile !== undefined) ? d.profile : state.profile;

    const backendConnected = (d || state.loadedOnce) ? isDataBackendConnected(db) : null;
    const rawUsername = String(prof?.username || auth?.username || auth?.user?.username || '').trim();
    const loggedIn = Boolean((auth?.registered === true || prof?.registered === true || Boolean(rawUsername)) && Boolean(rawUsername));
    const username = loggedIn ? rawUsername : '';
    const blacklisted = Boolean(auth?.mac_blacklisted || prof?.mac_blacklisted);

    const tierCode = loggedIn
      ? String(prof?.membership_tier || auth?.membership_tier || 'MEMBER').trim().toUpperCase()
      : (blacklisted ? 'UNPAID' : 'NONE');

    const en = isEn();
    const mcpText = backendConnected === true
      ? (en ? 'RoofTop MCP Server: Connected' : 'RoofTop MCP服务器：连接正常')
      : backendConnected === false
        ? (en ? 'RoofTop MCP Server: Disconnected' : 'RoofTop MCP服务器：连接异常')
        : (en ? 'RoofTop MCP Server: Checking…' : 'RoofTop MCP服务器：检测中…');

    const userTagText = loggedIn ? username : '未登录';

    let tierTagText = '';
    if (loggedIn) {
      tierTagText = String(prof?.membership_label || auth?.membership_label || '正式会员 (¥20/月)').trim();
    } else if (blacklisted) {
      tierTagText = String(auth?.membership_label || '待立即付费 (¥20/月)').trim();
    } else {
      tierTagText = en ? 'No Membership' : '未开通会员';
    }

    return {
      backendConnected,
      mcpText,
      loggedIn,
      isRegistered: loggedIn,
      blacklisted,
      username,
      registeredAt: String(prof?.registered_at || auth?.user?.registered_at || auth?.registered_at || '').trim(),
      baseUrl: String(db?.base_url || '').trim(),
      dbError: String(db?.error || '').trim(),
      tierCode,
      tierTagText,
      userTagText,
      dataPushAllowed: Boolean(loggedIn && (prof?.data_push_allowed ?? auth?.data_push_allowed ?? false)),
      paymentRequired: Boolean(prof?.payment_required ?? auth?.payment_required ?? false),
      statusNotice: String(auth?.status_notice || prof?.payment_required_reason || auth?.payment_required_reason || '').trim(),
      membershipPriceCny: Number(prof?.membership_price_cny ?? auth?.membership_price_cny ?? 20),
      membershipExpiresAt: String(prof?.membership_expires_at || auth?.user?.membership_expires_at || '').trim(),
      trialExpiresAt: String(prof?.trial_expires_at || auth?.user?.trial_expires_at || '').trim(),
      trialDaysRemaining: prof?.trial_days_remaining ?? auth?.user?.trial_days_remaining ?? null,
      balanceCny: Number(prof?.balance_cny ?? auth?.user?.balance_cny ?? 0),
      promoCreditCny: Number(prof?.promo_api_credit_cny ?? auth?.promo_api_credit_cny ?? 0),
    };
  }

  function updateStandaloneTopStripTags(d = undefined) {
    const snap = computeDisplaySnapshot(d);
    const mcpTag = document.getElementById('topMcpBackendTag');
    const mcpTextEl = document.getElementById('topMcpBackendText');
    const userBtn = document.getElementById('topUserNameTag');
    const userTextEl = document.getElementById('topUserNameText');
    const tierTag = document.getElementById('topMemberTierTag');
    const tierTextEl = document.getElementById('topMemberTierText');

    if (mcpTag && mcpTextEl) {
      const st = snap.backendConnected === true ? 'connected' : (snap.backendConnected === false ? 'disconnected' : 'checking');
      mcpTag.setAttribute('data-mcp-state', st);
      mcpTextEl.textContent = snap.mcpText;
      mcpTag.title = snap.backendConnected === true
        ? `${snap.mcpText}${snap.baseUrl ? ` (${snap.baseUrl})` : ''}`
        : `${snap.mcpText}${snap.dbError ? `：${snap.dbError}` : ''}`;
    }

    if (userBtn && userTextEl) {
      userTextEl.textContent = snap.userTagText;
      userBtn.title = snap.loggedIn
        ? `点击进入「用户信息」(${snap.username})`
        : '点击进入「用户信息」';
    }

    if (tierTag && tierTextEl) {
      tierTag.setAttribute('data-tier', snap.tierCode);
      tierTextEl.textContent = snap.tierTagText;
      tierTag.title = `当前会员状态：${snap.tierTagText} · 点击进入会员管理`;
    }
  }

  async function refreshAccountAndBackendState(forceVerify = false) {
    if (state.inFlight && !forceVerify) return state.inFlight;
    const task = (async () => {
      const authUrl = forceVerify ? '/api/auth/status?refresh=1' : '/api/auth/status';
      const [dbRes, authRes, profRes] = await Promise.allSettled([
        fetchJson('/api/data-backend/status'),
        fetchJson(authUrl),
        fetchJson('/api/account/profile'),
      ]);
      state.dbStatus = dbRes.status === 'fulfilled' ? dbRes.value : (dbRes.reason?.payload || { status: 'UNAVAILABLE', error: dbRes.reason?.message || '连接异常' });
      if (authRes.status === 'fulfilled' && authRes.value) state.authStatus = authRes.value;
      if (profRes.status === 'fulfilled' && profRes.value) state.profile = profRes.value;
      state.loadedOnce = true;
      updateStandaloneTopStripTags();
      const viewEl = document.getElementById('userinfoView');
      if (viewEl && viewEl.classList.contains('active')) {
        renderUserInfoView(viewEl);
      }
      return computeDisplaySnapshot();
    })().finally(() => {
      state.inFlight = null;
    });
    state.inFlight = task;
    return task;
  }

  function broadcastUserAuthChanged() {
    const snap = computeDisplaySnapshot();
    const detail = {
      registered: snap.loggedIn,
      username: snap.username,
      membership_tier: snap.tierCode,
      membership_label: snap.tierTagText,
    };
    try {
      window.dispatchEvent(new CustomEvent('rooftop:user-auth-changed', { detail }));
    } catch (_) {}
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type: 'rooftop-lab:auth-changed', profile: detail }, '*');
      }
    } catch (_) {}
  }

  function tierPillClass(tierCode) {
    if (tierCode === 'PERMANENT') return 'uas-pill uas-pill-gold';
    if (tierCode === 'MEMBER') return 'uas-pill uas-pill-blue';
    if (tierCode === 'TRIAL') return 'uas-pill uas-pill-ok';
    if (tierCode === 'UNPAID') return 'uas-pill uas-pill-warn';
    return 'uas-pill';
  }

  function renderFeedback(notice) {
    if (!notice || !notice.text) return '';
    return `<div class="uas-feedback ${notice.ok ? 'is-ok' : 'is-err'}" role="status">${esc(notice.text)}</div>`;
  }

  function renderUserInfoView(root) {
    if (!root) return;
    const snap = computeDisplaySnapshot();
    const registeredDisplay = snap.loggedIn && snap.registeredAt ? snap.registeredAt : '—';
    const busy = Boolean(state.busyAction);
    const showDrawer = Boolean(!snap.loggedIn || state.authDrawerOpen);

    let expiryDisplay = '待开通正式会员';
    if (snap.tierCode === 'PERMANENT') {
      expiryDisplay = '永久有效（核心终端永久豁免）';
    } else if (snap.tierCode === 'MEMBER') {
      expiryDisplay = snap.membershipExpiresAt ? `至 ${snap.membershipExpiresAt}` : '正式会员有效期内';
    } else if (snap.tierCode === 'TRIAL') {
      const rem = snap.trialDaysRemaining !== null && snap.trialDaysRemaining !== undefined
        ? `（剩余 ${Math.max(0, Number(snap.trialDaysRemaining))} 天）`
        : '';
      expiryDisplay = `${snap.trialExpiresAt || '新用户 14 天体验期'}${rem}`;
    }

    const plans = [
      { months: 1, label: '月度正式会员 · 1个月', price: 20, desc: '按月灵活开通，解锁全部实时行情、回测沙箱、事件预测与财经资料推送。', recommended: false },
      { months: 3, label: '季度正式会员 · 3个月', price: 60, desc: '覆盖完整财报季与策略调仓周期，持续同步最新市场因子与异构策略。', recommended: true },
      { months: 12, label: '年度正式会员 · 12个月', price: 240, desc: '全年无间断量化投研、多角色因果事件推演与实时盯盘提醒支持。', recommended: false },
    ];

    root.innerHTML = `
      <div class="uas-shell">
        <section id="userProfileSection" class="uas-card" aria-labelledby="uasProfileHeading">
          <div class="uas-card-head">
            <div class="uas-card-titles">
              <div class="uas-title-row">
                <h2 id="uasProfileHeading">用户信息</h2>
              </div>
            </div>
            <div class="uas-head-actions">
              <button type="button" class="${showDrawer && snap.loggedIn ? 'secondary-button' : 'primary-button'}" data-uas-action="toggle-auth-drawer" ${busy ? 'disabled' : ''}>
                ${snap.loggedIn ? (showDrawer ? '收起切换账号' : '切换账号') : '登录账号'}
              </button>
            </div>
          </div>

          <div class="uas-spec-grid">
            <div class="uas-spec-item">
              <span class="uas-spec-label">用户名</span>
              <span class="uas-spec-val">${esc(snap.username || '未登录')}</span>
            </div>
            <div class="uas-spec-item">
              <span class="uas-spec-label">注册时间</span>
              <span class="uas-spec-val uas-mono">${esc(registeredDisplay)}</span>
            </div>
          </div>

          ${renderFeedback(state.profileNotice)}

          ${showDrawer ? `
          <div id="uasAuthDrawer" class="uas-auth-drawer">
            <div class="uas-card-head">
              <div class="uas-card-titles">
                <strong style="font-size:15px">${snap.loggedIn ? '切换账号' : '登录账号'}</strong>
              </div>
              <div class="uas-auth-tabs" role="tablist" aria-label="登录与注册切换">
                <button type="button" role="tab" class="uas-auth-tab ${state.authTab === 'login' ? 'is-active' : ''}" aria-selected="${state.authTab === 'login'}" data-uas-auth-tab="login">登录已有账号</button>
                <button type="button" role="tab" class="uas-auth-tab ${state.authTab === 'register' ? 'is-active' : ''}" aria-selected="${state.authTab === 'register'}" data-uas-auth-tab="register">注册新账号</button>
              </div>
            </div>

            ${state.authTab === 'login' ? `
            <form id="uasLoginForm" class="uas-form-row">
              <label class="uas-field">
                <span>用户名</span>
                <input type="text" name="username" autocomplete="username" required placeholder="输入用户名" ${busy ? 'disabled' : ''}>
              </label>
              <label class="uas-field">
                <span>登录密码</span>
                <input type="password" name="password" autocomplete="current-password" required placeholder="输入登录密码" ${busy ? 'disabled' : ''}>
              </label>
              <button type="submit" class="primary-button" ${busy ? 'disabled' : ''}>
                ${state.busyAction === 'login' ? '正在登录…' : '登录账号'}
              </button>
            </form>` : `
            <form id="uasRegisterForm" class="uas-form-row">
              <label class="uas-field">
                <span>注册新用户名</span>
                <input type="text" name="username" autocomplete="username" required placeholder="设置登录用户名" ${busy ? 'disabled' : ''}>
              </label>
              <label class="uas-field">
                <span>设置登录密码</span>
                <input type="password" name="password" autocomplete="new-password" required placeholder="设置登录密码（至少 6 位）" ${busy ? 'disabled' : ''}>
              </label>
              <button type="submit" class="primary-button" ${busy ? 'disabled' : ''}>
                ${state.busyAction === 'register' ? '正在注册…' : '注册并登录'}
              </button>
            </form>`}
            ${renderFeedback(state.authNotice)}
          </div>` : ''}
        </section>

        <section id="membershipManagementSection" class="uas-card" aria-labelledby="uasMembershipHeading">
          <div class="uas-card-head">
            <div class="uas-card-titles">
              <div class="uas-title-row">
                <h2 id="uasMembershipHeading">会员管理</h2>
                <span class="${tierPillClass(snap.tierCode)}">${esc(snap.tierTagText)}</span>
                <span class="${snap.dataPushAllowed ? 'uas-pill uas-pill-ok' : 'uas-pill uas-pill-warn'}">
                  ${snap.dataPushAllowed ? '✓ 实时数据与回测权限已开启' : '⚠ 数据推送待解锁'}
                </span>
              </div>
              <p class="uas-sub">查看当前账号会员等级、免费体验期或到期时间，并支持使用账户余额一键开通或续期正式会员（标准资费 ¥${snap.membershipPriceCny}/月）。</p>
            </div>
          </div>

          ${snap.tierCode === 'PERMANENT' ? `
          <div class="uas-banner uas-banner-permanent" role="status">
            <span>★ 当前为「核心终端 (永久豁免)」，已享有全部数据与回测服务永久权限</span>
            <span class="uas-pill uas-pill-gold">PERMANENT · 永久有效</span>
          </div>` : ''}

          ${snap.tierCode !== 'PERMANENT' && (snap.paymentRequired || !snap.dataPushAllowed) ? `
          <div class="uas-banner uas-banner-warn" role="status">
            <span>${esc(snap.statusNotice || '当前账号尚未解锁完整数据推送，请先登录并开通正式会员（¥20/月）以激活实时行情、因子回测与事件预测服务。')}</span>
          </div>` : ''}

          <div class="uas-spec-grid">
            <div class="uas-spec-item">
              <span class="uas-spec-label">当前会员等级</span>
              <span class="uas-spec-val">${esc(snap.tierTagText)} (${esc(snap.tierCode)})</span>
            </div>
            <div class="uas-spec-item">
              <span class="uas-spec-label">数据与回测服务权限</span>
              <span class="uas-spec-val">${snap.dataPushAllowed ? '已解锁全部行情 / 回测 / 事件图谱 / 资料库' : '受限（开通正式会员后立即解锁）'}</span>
            </div>
            <div class="uas-spec-item">
              <span class="uas-spec-label">会员有效期 / 体验剩余</span>
              <span class="uas-spec-val">${esc(expiryDisplay)}</span>
            </div>
            <div class="uas-spec-item">
              <span class="uas-spec-label">标准资费与账户余额</span>
              <span class="uas-spec-val uas-mono">¥${snap.membershipPriceCny.toFixed(0)}/月 · 余额 ¥${snap.balanceCny.toFixed(2)}${snap.promoCreditCny > 0 ? `（含体验金 ¥${snap.promoCreditCny.toFixed(2)}）` : ''}</span>
            </div>
          </div>

          <div class="uas-plans-grid" role="group" aria-label="正式会员开通与续费方案">
            ${plans.map(plan => `
              <article class="uas-plan-card ${plan.recommended ? 'is-recommended' : ''}">
                <div>
                  <div class="uas-plan-head">
                    <span class="uas-plan-title">${esc(plan.label)}</span>
                    ${plan.recommended ? '<span class="uas-pill uas-pill-blue">推荐方案</span>' : ''}
                  </div>
                  <div class="uas-plan-price" style="margin:8px 0 6px">¥${plan.price} <small>/ ${plan.months}个月（¥20/月）</small></div>
                  <p class="uas-plan-desc">${esc(plan.desc)}</p>
                </div>
                <button
                  type="button"
                  class="${plan.recommended ? 'primary-button' : 'secondary-button'}"
                  data-uas-pay-months="${plan.months}"
                  ${busy || !snap.loggedIn ? 'disabled' : ''}
                >
                  ${state.busyAction === `pay-${plan.months}`
                    ? '正在处理…'
                    : (!snap.loggedIn
                      ? '请先登录账号后开通'
                      : (snap.tierCode === 'PERMANENT'
                        ? `核心终端已永久豁免（可选续期 ${plan.months}个月）`
                        : `${snap.tierCode === 'MEMBER' ? '续费' : '立即开通'} ${plan.months}个月（¥${plan.price}）`))}
                </button>
              </article>
            `).join('')}
          </div>
          ${renderFeedback(state.payNotice)}
        </section>
      </div>
    `;

    bindUserInfoEvents(root);
  }

  function bindUserInfoEvents(root) {
    root.querySelector('[data-uas-action="toggle-auth-drawer"]')?.addEventListener('click', () => {
      state.authDrawerOpen = !state.authDrawerOpen;
      state.authNotice = null;
      renderUserInfoView(root);
    });

    root.querySelectorAll('[data-uas-auth-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        state.authTab = btn.getAttribute('data-uas-auth-tab') === 'register' ? 'register' : 'login';
        state.authNotice = null;
        renderUserInfoView(root);
      });
    });

    const loginForm = root.querySelector('#uasLoginForm');
    if (loginForm) {
      loginForm.addEventListener('submit', async ev => {
        ev.preventDefault();
        const fd = new FormData(loginForm);
        const username = String(fd.get('username') || '').trim();
        const password = String(fd.get('password') || '');
        if (!username || !password) {
          state.authNotice = { ok: false, text: '请输入用户名和登录密码。' };
          renderUserInfoView(root);
          return;
        }
        state.busyAction = 'login';
        state.authNotice = null;
        renderUserInfoView(root);
        try {
          await fetchJson('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
          });
          state.authDrawerOpen = false;
          await refreshAccountAndBackendState(false);
          state.profileNotice = { ok: true, text: `已登录账号：${state.profile?.username || username}` };
          broadcastUserAuthChanged();
          if (typeof window.showToast === 'function') window.showToast(`已登录账号 ${username}`);
        } catch (err) {
          state.authNotice = { ok: false, text: `登录失败：${err.message || err}` };
        } finally {
          state.busyAction = '';
          renderUserInfoView(root);
        }
      });
    }

    const registerForm = root.querySelector('#uasRegisterForm');
    if (registerForm) {
      registerForm.addEventListener('submit', async ev => {
        ev.preventDefault();
        const fd = new FormData(registerForm);
        const username = String(fd.get('username') || '').trim();
        const password = String(fd.get('password') || '');
        if (!username || !password) {
          state.authNotice = { ok: false, text: '请填写注册新用户名和登录密码。' };
          renderUserInfoView(root);
          return;
        }
        state.busyAction = 'register';
        state.authNotice = null;
        renderUserInfoView(root);
        try {
          await fetchJson('/api/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
          });
          state.authDrawerOpen = false;
          await refreshAccountAndBackendState(false);
          state.profileNotice = { ok: true, text: `账号 ${state.profile?.username || username} 注册并登录成功！` };
          broadcastUserAuthChanged();
          if (typeof window.showToast === 'function') window.showToast(`账号 ${username} 注册成功`);
        } catch (err) {
          state.authNotice = { ok: false, text: `注册失败：${err.message || err}` };
        } finally {
          state.busyAction = '';
          renderUserInfoView(root);
        }
      });
    }

    root.querySelectorAll('[data-uas-pay-months]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const months = Number(btn.getAttribute('data-uas-pay-months') || 1);
        state.busyAction = `pay-${months}`;
        state.payNotice = null;
        renderUserInfoView(root);
        try {
          const res = await fetchJson('/api/account/membership/pay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ months }),
          });
          await refreshAccountAndBackendState(false);
          const okMsg = String(res?.message || `已成功开通 ${months} 个月正式会员，数据与回测权限已激活！`);
          state.payNotice = { ok: true, text: okMsg };
          broadcastUserAuthChanged();
          if (typeof window.showToast === 'function') window.showToast(okMsg);
        } catch (err) {
          state.payNotice = { ok: false, text: `会员开通未完成：${err.message || err}` };
        } finally {
          state.busyAction = '';
          renderUserInfoView(root);
        }
      });
    });
  }

  function focusTargetSection(sectionName) {
    const clean = String(sectionName || '').trim().toLowerCase();
    if (!clean) return;
    const targetId = clean === 'membership' ? 'membershipManagementSection' : (clean === 'profile' ? 'userProfileSection' : '');
    if (!targetId) return;
    requestAnimationFrame(() => {
      const card = document.getElementById(targetId);
      if (!card) return;
      card.classList.remove('is-section-focused');
      void card.offsetWidth;
      card.classList.add('is-section-focused');
      if (clean === 'profile') {
        try {
          window.scrollTo({ top: 0, behavior: 'auto' });
        } catch {
          window.scrollTo(0, 0);
        }
      } else {
        card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  async function loadUserAccountSettings(context = {}) {
    const root = document.getElementById('userinfoView');
    if (!root) return;
    const targetSection = context?.section || new URLSearchParams(location.search).get('section') || '';
    renderUserInfoView(root);
    if (targetSection) focusTargetSection(targetSection);
    if (!state.loadedOnce) {
      const tok = window.RoofTopUiLoading?.begin?.({
        view: 'userinfo',
        key: 'userinfo-load',
        label: isEn() ? 'Loading account & membership…' : '正在加载用户信息与会员状态…',
        maxMs: 22000,
      }) || 0;
      try {
        await refreshAccountAndBackendState(false);
        renderUserInfoView(root);
        if (targetSection) focusTargetSection(targetSection);
      } finally {
        window.RoofTopUiLoading?.end?.(tok);
      }
    } else {
      void refreshAccountAndBackendState(false);
    }
  }

  function bindTopStripButtons() {
    document.getElementById('topUserNameTag')?.addEventListener('click', () => {
      if (typeof window.openPluginSettings === 'function') {
        window.openPluginSettings('userinfo', { section: 'profile' });
      } else {
        window.navigateWorkspace?.('userinfo', { section: 'profile' });
      }
    });
    document.getElementById('topMemberTierTag')?.addEventListener('click', () => {
      if (typeof window.openPluginSettings === 'function') {
        window.openPluginSettings('userinfo', { section: 'membership' });
      } else {
        window.navigateWorkspace?.('userinfo', { section: 'membership' });
      }
    });
  }

  window.loadUserAccountSettings = loadUserAccountSettings;
  window.refreshTopbarAccountStatus = refreshAccountAndBackendState;
  window.computeRoofTopUserSnapshot = computeDisplaySnapshot;

  const shouldSkipHostFrameBgPoll = () => {
    if (!document.body?.classList?.contains('in-host-frame')) return false;
    const viewEl = document.getElementById('userinfoView');
    return !(viewEl && viewEl.classList.contains('active'));
  };

  bindTopStripButtons();
  if (document.getElementById('userinfoView')?.classList.contains('active')) {
    void loadUserAccountSettings();
  } else if (!shouldSkipHostFrameBgPoll()) {
    void refreshAccountAndBackendState(false);
  }

  window.setInterval(() => {
    if (!document.hidden && !shouldSkipHostFrameBgPoll()) {
      void refreshAccountAndBackendState(false);
    }
  }, 8000);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !shouldSkipHostFrameBgPoll()) {
      void refreshAccountAndBackendState(false);
    }
  });

  window.addEventListener('rooftop:lang-changed', () => {
    updateStandaloneTopStripTags();
    const viewEl = document.getElementById('userinfoView');
    if (viewEl && viewEl.classList.contains('active')) {
      renderUserInfoView(viewEl);
    }
  });
})();
