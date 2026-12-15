/* 4-Scheme Zero-Cost Notification Architecture & two-way '收到' confirmation gate.
 * - Scheme 1: Official WeChat Official Account (via Data Backend relay, zero setup)
 * - Scheme 2: Official Notification Email (via Data Backend relay, single email field)
 * - Scheme 3: Custom Direct Email SMTP + IMAP (local direct, never touches Data Backend)
 * - Scheme 4: Custom Direct Feishu App Bot / Webhook (local direct, one-click chat_id discovery)
 *
 * Local secrets are DPAPI / local-key encrypted outside the repository.
 * Fresh install has ZERO bound notification channels.
 */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const pill = (text, tone) => {
    const styles = {
      ok: 'background:rgba(49,214,160,.14);color:#31d6a0;border:1px solid rgba(49,214,160,.38)',
      warn: 'background:rgba(245,185,66,.14);color:#f5b942;border:1px solid rgba(245,185,66,.38)',
      muted: 'background:var(--panel);color:var(--muted);border:1px solid var(--line)',
    };
    const st = styles[tone] || styles.muted;
    return `<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;${st}">${esc(text)}</span>`;
  };

  const localBadgeHtml = (on, ok) => (
    on
      ? pill(`● 已启用${ok ? ' · 已配置' : ' · 信息待完善'}`, ok ? 'ok' : 'warn')
      : pill('○ 未绑定', 'muted')
  );

  const officialBadgeHtml = (backendConnected, item, unavailableText) => {
    if (!backendConnected) return pill('○ 数据后端未连接', 'muted');
    if (!item || !item.available) return pill(`○ ${unavailableText}`, 'warn');
    if (item.bound && item.enabled) return pill('● 已绑定 · 已启用', 'ok');
    if (item.bound && !item.enabled) return pill('○ 已绑定 · 已暂停', 'warn');
    return pill('○ 未绑定', 'muted');
  };

  const tagPill = (text, isOfficial) => (
    `<span style="display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;margin-left:8px;${
      isOfficial
        ? 'background:rgba(56,189,248,.14);color:#38bdf8;border:1px solid rgba(56,189,248,.35)'
        : 'background:rgba(167,139,250,.14);color:#a78bfa;border:1px solid rgba(167,139,250,.35)'
    }">${esc(text)}</span>`
  );

  const cardStyle = 'margin-bottom:20px;padding:18px 20px;border-radius:12px;background:var(--panel-2);border:1px solid var(--line)';
  const headStyle = 'display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--line)';
  const actionStyle = 'margin-top:14px;display:flex;gap:10px;flex-wrap:wrap;align-items:center';
  const actionTagMap = { BUY: '买入', SELL: '卖出', REBALANCE: '调仓' };
  const channelNameMap = {
    OFFICIAL_WECHAT: '官方微信',
    OFFICIAL_EMAIL: '官方邮箱',
    EMAIL: '自定义邮箱',
    EMAIL_IMAP: '自定义邮箱IMAP',
    FEISHU: '自定义飞书',
    FEISHU_BOT: '自定义飞书',
    WECHAT: '微信',
    WECHAT_INBOUND: '微信回调',
    OFFICIAL_BACKEND: '官方代发',
  };

  let cachedSettings = {
    feishu_enabled: false,
    feishu_configured: false,
    feishu_mode: 'app_bot',
    feishu_webhook: '',
    feishu_app_id: '',
    feishu_chat_id: '',
    feishu_secret_saved: false,
    enabled: false,
    configured: false,
    host: 'smtp.163.com',
    port: 465,
    user: '',
    recipient: '',
    security: 'SSL',
    password_saved: false,
    imap_enabled: true,
    imap_host: '',
    imap_port: 993,
    confirm_poll_interval_sec: 15,
    official_wechat_enabled: false,
    official_email_enabled: false,
    any_channel_enabled: false,
    active_channels_label: '未绑定通知通道',
    service_running: true,
    service_error: '',
  };
  let cachedOfficial = {
    available: false,
    backend_connected: false,
    error: '',
    official_wechat: {
      available: false,
      bound: false,
      enabled: false,
      account_name: '',
      qr_url: '',
      openid_masked: '',
      bound_at: '',
      pending_code: '',
      pending_command: '',
      pending_expires_at: '',
    },
    official_email: {
      available: false,
      bound: false,
      enabled: false,
      email: '',
      sender_email: '',
      imap_enabled: false,
      updated_at: '',
    },
  };
  let cachedBindCode = null;
  let cachedFeishuChats = [];
  let cachedOutbox = [];
  let cachedConfirmations = [];
  let cachedPoller = { last_poll_at: null, last_poll_error: null };
  let cachedStrategies = [];

  function formatChannelsDispatched(list) {
    if (!Array.isArray(list) || !list.length) return '—';
    return list.map(d => {
      const code = String(d.channel || '').toUpperCase();
      const label = channelNameMap[code] || code;
      return `${label}${d.status === 'SENT' ? '✓' : '✗'}`;
    }).join(' / ');
  }

  function formatConfirmStatus(item) {
    if (item.status === 'CONFIRMED') {
      if (item.position_applied) {
        return '<span style="color:#31d6a0;font-weight:700">✅ 已读「收到」· 仓位已同步</span>';
      }
      return '<span style="color:#31d6a0;font-weight:700">✅ 已读「收到」· 独立提醒已确认</span>';
    }
    if (item.status === 'AWAITING_CONFIRM') {
      const sc = Math.max(1, Number(item.send_count || 1));
      const rsTxt = sc > 1 ? `（已重发第 ${sc - 1} 次）` : '';
      return `<span style="color:#f5b942;font-weight:700">⏳ 待回复「收到」${esc(rsTxt)}· 仓位未变动</span>`;
    }
    if (item.status === 'REJECTED') {
      return '<span style="color:#f87171;font-weight:700">🛑 已回复「不接受调仓内容」· 今日持仓不变</span>';
    }
    if (item.status === 'EXPIRED') {
      return '<span style="color:var(--muted);font-weight:700">⌛ 当日收盘未确认已过期 · 今日持仓不变</span>';
    }
    return esc(item.status || '');
  }

  function renderNotificationsPanel(host, s, official, outbox, confirmations, poller, strategies) {
    if (!host) return;
    const off = official || cachedOfficial;
    const owx = off.official_wechat || {};
    const oem = off.official_email || {};
    const backendConnected = Boolean(off.backend_connected);
    const fsMode = s.feishu_mode || 'app_bot';
    const awaitingCount = (confirmations || []).filter(x => x.status === 'AWAITING_CONFIRM').length;
    const activeLabel = s.active_channels_label || '未绑定通知通道';

    const activeBindCmd = (cachedBindCode && cachedBindCode.command)
      || owx.pending_command
      || (owx.pending_code ? `绑定 ${owx.pending_code}` : '');
    const activeBindExpiry = (cachedBindCode && cachedBindCode.expires_at) || owx.pending_expires_at || '';
    const activeAccountName = (cachedBindCode && cachedBindCode.account_name) || owx.account_name || 'RoofTop Lab 官方公众号';
    const activeQrUrl = (cachedBindCode && cachedBindCode.qr_url) || owx.qr_url || '';

    const strategyOptions = [
      '<option value="">独立调试（不绑定盯盘策略）</option>',
      ...(strategies || []).map(st => {
        const sid = st.strategy_id || String(st.id || '').replace(/^watch-/, '');
        return `<option value="${esc(sid)}" data-title="${esc(st.title || st.name || sid)}">${esc(st.title || st.name || sid)}（现金 ¥${Number(st.cash || 0).toFixed(2)}）</option>`;
      }),
    ].join('');

    const feishuChatOptions = cachedFeishuChats.length
      ? [
        '<option value="">选择机器人已加入的飞书群（选择后自动填入下方会话 ID）</option>',
        ...cachedFeishuChats.map(ch => (
          `<option value="${esc(ch.chat_id)}" ${ch.chat_id === s.feishu_chat_id ? 'selected' : ''}>${esc(ch.name || '未命名群聊')} (${esc(ch.chat_id)})</option>`
        )),
      ].join('')
      : '';

    host.innerHTML = `<section class="panel settings-content">
  <h2>盯盘通知设置</h2>
  <p data-mail-worker>后台通知监测服务：${s.service_running ? '运行中' : '未运行'}${s.service_error ? '；最近错误 ' + esc(s.service_error) : ''} · 当前已启用通道：<strong>${esc(activeLabel)}</strong> · 数据后端代发通道：<strong>${backendConnected ? '已连接' : '未连接（方案二/三本地直连仍可独立使用）'}</strong>${poller && poller.last_poll_at ? ' · 最近回复轮询：' + esc(poller.last_poll_at) : ''}${poller && poller.last_poll_error ? '（轮询异常：' + esc(poller.last_poll_error) + '）' : ''}。</p>
  <p style="margin:-4px 0 18px;font-size:13px;color:var(--muted)">默认零绑定，所有方案均需由您主动绑定并开启。<strong>方案一</strong>由数据后端统一代发（零门槛、无需密钥与授权码）；<strong>方案二 / 方案三</strong>由本机直连发送（不经服务端进行转发）。</p>

  <!-- 方案一：官方通知邮箱代发 -->
  <form data-official-email-form data-notify-block="official-email" style="${cardStyle}">
    <div style="${headStyle}">
      <div style="display:flex;align-items:center;flex-wrap:wrap">
        <h3 style="margin:0">方案一：官方通知邮箱代发</h3>
        ${tagPill('推荐', true)}
      </div>
      <span data-official-email-badge>${officialBadgeHtml(backendConnected, oem, '数据后端尚未配置官方邮箱')}</span>
    </div>
    <p style="margin:0 0 12px;font-size:13px;color:var(--muted)">只需填写您的个人接收邮箱，<strong>无需配置 SMTP 服务器、端口与 16 位授权码</strong>${oem.sender_email ? `（由官方发件箱 <code>${esc(oem.sender_email)}</code> 统一代发）` : ''}。收到买卖/调仓邮件后，直接在邮箱回复<strong>「收到」</strong>即可自动同步客户端盯盘仓位。</p>
    <label style="margin:6px 0 12px"><input name="enabled" type="checkbox" ${oem.enabled ? 'checked' : ''}> 启用方案一（官方通知邮箱代发）</label>
    <div class="wf-fields">
      <label style="grid-column:1/-1">您的接收邮箱（唯一必填项）
        <input name="email" type="email" placeholder="例如：yourname@qq.com 或 yourname@163.com" value="${esc(oem.email || '')}" autocomplete="off">
      </label>
    </div>
    <div style="${actionStyle}">
      <button type="submit" class="primary-button">保存</button>
      <button type="button" data-test-official-email class="secondary-button" ${oem.bound && oem.enabled ? '' : 'disabled'}>测试官方邮件</button>
      <span data-official-email-status role="status" style="font-weight:700;color:#31d6a0"></span>
    </div>
  </form>

  <!-- 方案二：自定义邮箱直连 -->
  <form data-mail-form data-notify-block="email" style="${cardStyle}">
    <div style="${headStyle}">
      <div style="display:flex;align-items:center;flex-wrap:wrap">
        <h3 style="margin:0">方案二：自定义邮箱直连</h3>
      </div>
      <span data-mail-badge>${localBadgeHtml(s.enabled, s.configured)}</span>
    </div>
    <p style="margin:0 0 12px;font-size:13px;color:var(--muted)">由本机客户端直接连接您的个人邮箱 SMTP / IMAP 服务器收发提醒与读取「收到」回复，不经服务端进行转发；16 位授权码使用系统级 DPAPI / 本机密钥加密保存于项目目录之外。</p>
    <label style="margin:8px 0 14px"><input name="enabled" type="checkbox" ${s.enabled ? 'checked' : ''}> 启用方案二（本机直连自定义 SMTP / IMAP 邮箱，取消勾选并留空邮箱即可解绑）</label>
    <div class="wf-fields">
      <label>SMTP 服务器<input name="host" type="text" value="${esc(s.host || 'smtp.163.com')}" autocomplete="off" required></label>
      <label>端口（465 / 587）<input name="port" type="number" value="${esc(s.port ?? 465)}" autocomplete="off" required></label>
      <label>发件邮箱<input name="user" type="email" placeholder="例如：yourname@163.com 或 @qq.com" value="${esc(s.user || '')}" autocomplete="off"></label>
      <label>收件邮箱<input name="recipient" type="email" placeholder="接收买卖提醒与回复「收到」的邮箱" value="${esc(s.recipient || '')}" autocomplete="off"></label>
      <label>16 位授权码（留空则保留已存密文）<input name="password" type="password" value="" placeholder="${s.password_saved ? '授权码已加密保存（留空则保留）' : '填写邮箱 SMTP/IMAP 授权码'}" autocomplete="new-password"></label>
      <label>传输加密协议<select name="security"><option ${s.security === 'SSL' ? 'selected' : ''}>SSL</option><option ${s.security === 'STARTTLS' ? 'selected' : ''}>STARTTLS</option></select></label>
      <label style="grid-column:1/-1;margin-top:4px"><input name="imap_enabled" type="checkbox" ${s.imap_enabled !== false ? 'checked' : ''}> 启用本机 IMAP 自动读取邮件「收到」回复（支持 163 IMAP ID 与 INBOX/已发送 双向检查，每 ${esc(s.confirm_poll_interval_sec ?? 15)} 秒轮询一次）</label>
      <label>IMAP 收件服务器（选填，留空自动按 SMTP 推导）
        <input name="imap_host" type="text" placeholder="留空自动推导（如 smtp.163.com → imap.163.com）" value="${esc(s.imap_host || '')}" autocomplete="off">
      </label>
      <label>IMAP SSL 端口（默认 993）
        <input name="imap_port" type="number" value="${esc(s.imap_port ?? 993)}" autocomplete="off">
      </label>
    </div>
    <div style="${actionStyle}">
      <button type="submit" class="primary-button">保存自定义邮箱设置</button>
      <button type="button" data-mail-test class="secondary-button">发送自定义测试邮件</button>
      <span data-mail-status role="status" style="font-weight:700;color:#31d6a0"></span>
    </div>
  </form>

  <!-- 方案三：自定义飞书机器人直连 -->
  <form data-feishu-form data-notify-block="feishu" style="${cardStyle}">
    <div style="${headStyle}">
      <div style="display:flex;align-items:center;flex-wrap:wrap">
        <h3 style="margin:0">方案三：自定义飞书机器人直连</h3>
      </div>
      <span data-feishu-badge>${localBadgeHtml(s.feishu_enabled, s.feishu_configured)}</span>
    </div>
    <p style="margin:0 0 12px;font-size:13px;color:var(--muted)">由本机直连飞书开放平台，不经服务端进行转发。推荐使用「自建应用机器人」模式，支持一键自动查群 ID 并在群内回复「收到」后自动同步客户端盯盘仓位。</p>
    <label style="margin:8px 0 14px"><input name="feishu_enabled" type="checkbox" ${s.feishu_enabled ? 'checked' : ''}> 启用方案三（本机直连自定义飞书机器人）</label>
    <div class="wf-fields">
      <label style="grid-column:1/-1">飞书机器人接入模式
        <select name="feishu_mode">
          <option value="app_bot" ${fsMode === 'app_bot' ? 'selected' : ''}>飞书自建应用机器人（推荐 · 支持一键查群 ID 与自动读取群内「收到」）</option>
          <option value="webhook" ${fsMode !== 'app_bot' ? 'selected' : ''}>自定义群机器人 Webhook V2（仅单向推送）</option>
        </select>
      </label>
      <label data-feishu-app-field style="${fsMode === 'app_bot' ? '' : 'display:none'}">飞书自建应用 App ID
        <input name="feishu_app_id" type="text" placeholder="cli_xxxxxxxxxxxxxxxx" value="${esc(s.feishu_app_id || '')}" autocomplete="off">
      </label>
      <label data-feishu-app-field style="${fsMode === 'app_bot' ? '' : 'display:none'}">接收会话 ID（群聊 oc_... 支持自动读「收到」，或单聊 ou_...）
        <input name="feishu_chat_id" type="text" placeholder="点击「一键自动查群 ID」自动填入，或手动输入 oc_..." value="${esc(s.feishu_chat_id || '')}" autocomplete="off">
      </label>
      <label data-feishu-chats-wrap style="grid-column:1/-1;${fsMode === 'app_bot' && cachedFeishuChats.length ? '' : 'display:none'}">已发现的机器人所在飞书群（点击选择即自动填入上方会话 ID）
        <select data-feishu-chats-select>${feishuChatOptions}</select>
      </label>
      <label data-feishu-webhook-field style="grid-column:1/-1;${fsMode === 'app_bot' ? 'display:none' : ''}">飞书机器人 Webhook V2 地址
        <input name="feishu_webhook" type="url" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..." value="${esc(s.feishu_webhook || '')}" autocomplete="off">
      </label>
      <label style="grid-column:1/-1"><span data-feishu-secret-label>${fsMode === 'app_bot' ? '飞书自建应用 App Secret（留空则保留已存密钥）' : '飞书签名校验密钥（HMAC-SHA256，选填，留空则保留已存密钥）'}</span>
        <input name="feishu_secret" type="password" placeholder="${s.feishu_secret_saved ? '密钥已加密存储（留空则保留）' : (fsMode === 'app_bot' ? '填写飞书自建应用 App Secret' : '选填：飞书机器人安全签名密钥')}" autocomplete="new-password">
      </label>
    </div>
    <div style="${actionStyle}">
      <button type="submit" class="primary-button">保存自定义飞书设置</button>
      <button type="button" data-discover-feishu-chats data-feishu-app-field class="secondary-button" style="${fsMode === 'app_bot' ? '' : 'display:none'}">一键自动查群 ID</button>
      <button type="button" data-test-feishu class="secondary-button">发送飞书测试通知</button>
      <span data-feishu-status role="status" style="font-weight:700;color:#31d6a0"></span>
    </div>
  </form>

  <!-- 方案四：官方微信公众号推送（暂未开通） -->
  <div data-notify-block="official-wechat" style="${cardStyle}">
    <div style="${headStyle}">
      <h3 style="margin:0">方案四：官方微信公众号推送</h3>
      ${pill('○ 暂未开通', 'muted')}
    </div>
    <p style="margin:0;font-size:13px;color:var(--muted)">当前服务尚未开通</p>
  </div>
</section>`;

    const officialWechatForm = host.querySelector('[data-official-wechat-form]');
    const officialWechatStatus = host.querySelector('[data-official-wechat-status]');
    const officialEmailForm = host.querySelector('[data-official-email-form]');
    const officialEmailStatus = host.querySelector('[data-official-email-status]');
    const mailForm = host.querySelector('[data-mail-form]');
    const mailStatus = host.querySelector('[data-mail-status]');
    const mailBadge = host.querySelector('[data-mail-badge]');
    const feishuForm = host.querySelector('[data-feishu-form]');
    const feishuStatus = host.querySelector('[data-feishu-status]');
    const feishuBadge = host.querySelector('[data-feishu-badge]');

    const post = async (path, body) => {
      const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const x = await res.json();
      if (!res.ok) throw Error(x.error || '请求失败');
      return x;
    };

    const setStatus = (el, text, isErr = false) => {
      if (!el) return;
      el.style.color = isErr ? '#f87171' : '#31d6a0';
      el.textContent = text;
    };

    // --- Scheme 1: Official WeChat handlers ---
    const genCodeBtn = host.querySelector('[data-gen-wechat-code]');
    if (genCodeBtn) {
      genCodeBtn.onclick = async () => {
        genCodeBtn.disabled = true;
        try {
          const res = await post('/api/notifications/official/wechat/bind-code', {});
          cachedBindCode = res;
          renderNotificationsPanel(host, cachedSettings, cachedOfficial, cachedOutbox, cachedConfirmations, cachedPoller, cachedStrategies);
          setStatus(host.querySelector('[data-official-wechat-status]'), `已生成绑定指令「${res.command || ('绑定 ' + res.code)}」，请发送到官方公众号后点击刷新。`);
        } catch (x) {
          setStatus(officialWechatStatus, x.message, true);
        } finally {
          genCodeBtn.disabled = false;
        }
      };
    }

    const copyBindBtn = host.querySelector('[data-copy-bind-code]');
    if (copyBindBtn && activeBindCmd) {
      copyBindBtn.onclick = async () => {
        try {
          await navigator.clipboard.writeText(activeBindCmd);
          setStatus(officialWechatStatus, `已复制「${activeBindCmd}」到剪贴板。`);
        } catch (_) {
          setStatus(officialWechatStatus, `请手动复制指令：${activeBindCmd}`);
        }
      };
    }

    const refreshOffBtn = host.querySelector('[data-refresh-official]');
    if (refreshOffBtn) {
      refreshOffBtn.onclick = async () => {
        refreshOffBtn.disabled = true;
        try {
          await window.loadNotifications();
          setStatus(host.querySelector('[data-official-wechat-status]'), '已刷新官方通道绑定状态。');
        } catch (x) {
          setStatus(officialWechatStatus, x.message, true);
        } finally {
          refreshOffBtn.disabled = false;
        }
      };
    }

    const owxToggle = officialWechatForm && officialWechatForm.elements ? officialWechatForm.elements.official_wechat_enabled : null;
    if (owxToggle) {
      owxToggle.onchange = async () => {
        owxToggle.disabled = true;
        try {
          await post('/api/notifications/official/wechat/toggle', { enabled: owxToggle.checked });
          await window.loadNotifications();
          setStatus(host.querySelector('[data-official-wechat-status]'), owxToggle.checked ? '已开启官方微信公众号推送。' : '已暂停官方微信公众号推送。');
        } catch (x) {
          owxToggle.checked = !owxToggle.checked;
          setStatus(officialWechatStatus, x.message, true);
        } finally {
          owxToggle.disabled = false;
        }
      };
    }

    const testOwxBtn = host.querySelector('[data-test-official-wechat]');
    if (testOwxBtn) {
      testOwxBtn.onclick = async () => {
        testOwxBtn.disabled = true;
        try {
          const res = await post('/api/notifications/official/test', { channel: 'official_wechat' });
          await window.loadNotifications();
          setStatus(host.querySelector('[data-official-wechat-status]'), `官方微信测试消息已发送（耗时 ${res.latency_ms}ms）。`);
        } catch (x) {
          setStatus(officialWechatStatus, x.message, true);
        } finally {
          testOwxBtn.disabled = false;
        }
      };
    }

    const unbindOwxBtn = host.querySelector('[data-unbind-official-wechat]');
    if (unbindOwxBtn) {
      unbindOwxBtn.onclick = async () => {
        unbindOwxBtn.disabled = true;
        try {
          await post('/api/notifications/official/wechat/unbind', {});
          cachedBindCode = null;
          await window.loadNotifications();
          setStatus(host.querySelector('[data-official-wechat-status]'), '已解绑官方微信公众号。');
        } catch (x) {
          setStatus(officialWechatStatus, x.message, true);
        } finally {
          unbindOwxBtn.disabled = false;
        }
      };
    }

    // --- Scheme 2: Official Email handlers ---
    officialEmailForm.onsubmit = async e => {
      e.preventDefault();
      const btn = officialEmailForm.querySelector('button[type="submit"]');
      btn.disabled = true;
      try {
        const emailVal = (officialEmailForm.elements.email.value || '').trim();
        const enabledVal = officialEmailForm.elements.enabled.checked;
        await post('/api/notifications/official/email/bind', { enabled: enabledVal, email: emailVal });
        await window.loadNotifications();
        setStatus(host.querySelector('[data-official-email-status]'), enabledVal ? '官方通知邮箱设置已保存并启用。' : '官方通知邮箱设置已保存。');
      } catch (x) {
        setStatus(officialEmailStatus, x.message, true);
      } finally {
        btn.disabled = false;
      }
    };

    const testOemBtn = host.querySelector('[data-test-official-email]');
    if (testOemBtn) {
      testOemBtn.onclick = async () => {
        testOemBtn.disabled = true;
        try {
          const res = await post('/api/notifications/official/test', { channel: 'official_email' });
          await window.loadNotifications();
          setStatus(host.querySelector('[data-official-email-status]'), `官方测试邮件已发送（耗时 ${res.latency_ms}ms）。`);
        } catch (x) {
          setStatus(officialEmailStatus, x.message, true);
        } finally {
          testOemBtn.disabled = false;
        }
      };
    }

    // --- Scheme 3: Custom Local Direct Email handlers ---
    mailForm.onsubmit = async e => {
      e.preventDefault();
      const b = mailForm.querySelector('button[type="submit"]');
      b.disabled = true;
      try {
        const v = Object.fromEntries(new FormData(mailForm));
        v.port = Number(v.port);
        v.enabled = mailForm.elements.enabled.checked;
        v.imap_enabled = mailForm.elements.imap_enabled.checked;
        v.imap_port = Number(v.imap_port || 993);
        const next = await post('/api/notifications/settings', v);
        cachedSettings = { ...cachedSettings, ...next };
        mailForm.elements.password.value = '';
        if (mailBadge) mailBadge.innerHTML = localBadgeHtml(next.enabled, next.configured);
        setStatus(mailStatus, '自定义邮箱直连设置已加密保存。');
      } catch (x) {
        setStatus(mailStatus, x.message, true);
      } finally {
        b.disabled = false;
      }
    };

    host.querySelector('[data-mail-test]').onclick = async e => {
      e.target.disabled = true;
      try {
        await post('/api/notifications/test', {});
        setStatus(mailStatus, '测试邮件已发送，请查收您的邮箱。');
      } catch (x) {
        setStatus(mailStatus, x.message, true);
      } finally {
        e.target.disabled = false;
      }
    };

    // --- Scheme 4: Custom Local Direct Feishu handlers ---
    const fsModeSelect = feishuForm.elements.feishu_mode;
    const syncFeishuModeFields = () => {
      const isApp = fsModeSelect.value === 'app_bot';
      feishuForm.querySelectorAll('[data-feishu-app-field]').forEach(el => { el.style.display = isApp ? '' : 'none'; });
      feishuForm.querySelectorAll('[data-feishu-webhook-field]').forEach(el => { el.style.display = isApp ? 'none' : ''; });
      const chatsWrap = feishuForm.querySelector('[data-feishu-chats-wrap]');
      if (chatsWrap) chatsWrap.style.display = (isApp && cachedFeishuChats.length) ? '' : 'none';
      const lbl = feishuForm.querySelector('[data-feishu-secret-label]');
      if (lbl) {
        lbl.textContent = isApp
          ? '飞书自建应用 App Secret（留空则保留已存密钥）'
          : '飞书签名校验密钥（HMAC-SHA256，选填，留空则保留已存密钥）';
      }
    };
    if (fsModeSelect) fsModeSelect.onchange = syncFeishuModeFields;

    const chatsSelect = feishuForm.querySelector('[data-feishu-chats-select]');
    if (chatsSelect) {
      chatsSelect.onchange = () => {
        if (chatsSelect.value) {
          feishuForm.elements.feishu_chat_id.value = chatsSelect.value;
          setStatus(feishuStatus, `已填入群会话 ID：${chatsSelect.value}，请点击「保存自定义飞书设置」。`);
        }
      };
    }

    const discoverBtn = host.querySelector('[data-discover-feishu-chats]');
    if (discoverBtn) {
      discoverBtn.onclick = async () => {
        discoverBtn.disabled = true;
        try {
          const res = await post('/api/notifications/feishu/discover-chats', {
            feishu_app_id: (feishuForm.elements.feishu_app_id.value || '').trim(),
            feishu_secret: (feishuForm.elements.feishu_secret.value || '').trim(),
          });
          cachedFeishuChats = Array.isArray(res.chats) ? res.chats : [];
          const chatsWrap = feishuForm.querySelector('[data-feishu-chats-wrap]');
          const sel = feishuForm.querySelector('[data-feishu-chats-select]');
          if (!cachedFeishuChats.length) {
            setStatus(feishuStatus, '未查到机器人所在的飞书群，请先在飞书中将自建应用机器人拉入目标群聊。', true);
          } else {
            if (sel) {
              sel.innerHTML = [
                '<option value="">选择机器人已加入的飞书群（选择后自动填入上方会话 ID）</option>',
                ...cachedFeishuChats.map(ch => (
                  `<option value="${esc(ch.chat_id)}">${esc(ch.name || '未命名群聊')} (${esc(ch.chat_id)})</option>`
                )),
              ].join('');
              if (cachedFeishuChats.length === 1) {
                sel.value = cachedFeishuChats[0].chat_id;
                feishuForm.elements.feishu_chat_id.value = cachedFeishuChats[0].chat_id;
              }
            }
            if (chatsWrap) chatsWrap.style.display = '';
            setStatus(
              feishuStatus,
              cachedFeishuChats.length === 1
                ? `已自动查到并填入唯一群聊：${cachedFeishuChats[0].name} (${cachedFeishuChats[0].chat_id})，请保存设置。`
                : `已查到 ${cachedFeishuChats.length} 个飞书群，请在下拉框中选择目标群聊。`,
            );
          }
        } catch (x) {
          setStatus(feishuStatus, x.message, true);
        } finally {
          discoverBtn.disabled = false;
        }
      };
    }

    feishuForm.onsubmit = async e => {
      e.preventDefault();
      const b = feishuForm.querySelector('button[type="submit"]');
      b.disabled = true;
      try {
        const fd = Object.fromEntries(new FormData(feishuForm));
        fd.feishu_enabled = feishuForm.elements.feishu_enabled.checked;
        const next = await post('/api/notifications/channels', fd);
        cachedSettings = { ...cachedSettings, ...next };
        feishuForm.elements.feishu_secret.value = '';
        if (feishuBadge) feishuBadge.innerHTML = localBadgeHtml(next.feishu_enabled, next.feishu_configured);
        setStatus(feishuStatus, '自定义飞书机器人设置已加密保存。');
      } catch (x) {
        setStatus(feishuStatus, x.message, true);
      } finally {
        b.disabled = false;
      }
    };

    host.querySelector('[data-test-feishu]').onclick = async e => {
      e.target.disabled = true;
      try {
        const res = await post('/api/notifications/test-channel', { channel: 'feishu' });
        setStatus(feishuStatus, `飞书通知推送成功（耗时 ${res.latency_ms}ms）。`);
      } catch (x) {
        setStatus(feishuStatus, x.message, true);
      } finally {
        e.target.disabled = false;
      }
    };
  }

  window.loadNotifications = async () => {
    const host = document.getElementById('notificationsView');
    if (!host) return;
    const firstLoad = !host.dataset.notifLoaded;
    if (!host.querySelector('.settings-content')) {
      renderNotificationsPanel(host, cachedSettings, cachedOfficial, cachedOutbox, cachedConfirmations, cachedPoller, cachedStrategies);
    }
    const isEn = Boolean(window.RoofTopI18n?.isEn?.());
    const tok = firstLoad ? (window.RoofTopUiLoading?.begin?.({
      view: 'notifications',
      key: 'notifications-load',
      label: isEn ? 'Loading alert notification settings…' : '正在加载盯盘通知配置…',
      maxMs: 22000,
    }) || 0) : 0;
    try {
      const [notifResp, stratResp] = await Promise.all([
        fetch('/api/notifications'),
        fetch('/api/overview/strategies').catch(() => null),
      ]);
      const r = await notifResp.json();
      if (!notifResp.ok) throw Error(r.error || '读取失败');
      cachedSettings = { ...cachedSettings, ...(r.settings || {}) };
      if (r.official && typeof r.official === 'object') {
        cachedOfficial = r.official;
        if (cachedOfficial.official_wechat && cachedOfficial.official_wechat.bound) {
          cachedBindCode = null;
        }
      }
      cachedOutbox = Array.isArray(r.outbox) ? r.outbox : [];
      cachedConfirmations = Array.isArray(r.trade_confirmations) ? r.trade_confirmations : [];
      cachedPoller = r.poller || cachedPoller;
      if (stratResp && stratResp.ok) {
        try {
          const sr = await stratResp.json();
          cachedStrategies = Array.isArray(sr.watch_strategies) ? sr.watch_strategies : (Array.isArray(sr.accounts) ? sr.accounts : []);
        } catch (_) {}
      }
      host.dataset.notifLoaded = '1';
      renderNotificationsPanel(host, cachedSettings, cachedOfficial, cachedOutbox, cachedConfirmations, cachedPoller, cachedStrategies);
    } catch (_e) {
      if (!host.querySelector('.settings-content')) {
        renderNotificationsPanel(host, cachedSettings, cachedOfficial, cachedOutbox, cachedConfirmations, cachedPoller, cachedStrategies);
      }
    } finally {
      window.RoofTopUiLoading?.end?.(tok);
    }
  };

  const initNotificationsImmediate = () => {
    const host = document.getElementById('notificationsView');
    if (host && !host.querySelector('.settings-content')) {
      renderNotificationsPanel(host, cachedSettings, cachedOfficial, cachedOutbox, cachedConfirmations, cachedPoller, cachedStrategies);
    }
    if (new URLSearchParams(location.search).get('view') === 'notifications') {
      void window.loadNotifications();
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initNotificationsImmediate);
  } else {
    initNotificationsImmediate();
  }
})();
