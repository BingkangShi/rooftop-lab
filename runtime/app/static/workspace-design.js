/* Local navigation only; no settings writes or network timers. */
(() => {
  const extensionDestinations = [
    ['overview', '总览', '总览 · 市场行情、策略总收益、运行中策略与持仓 K 线'],
    ['marketquote', '独立 K 线', '总览 · 近 3 年多时间尺度独立 K 线与全球指数切换'],
    ['strategyrefs', '因子&策略市场', '因子&策略市场 · 官方推荐与每日最新更新策略/选股因子收藏并使用'],
    ['models', '回测 · 策略回测', '回测 · 本地已收藏与自建策略的统一闭环回测与运行框架图'],
    ['strategy', '回测 · 因子回测', '回测 · 本地已收藏与自建因子的统一截面回测与五维评估诊断'],
    ['graphs', '事件预测', '事件预测 · 因果事件图谱、多角色情景推演与时间-价格预测曲线'],
    ['reports', '财经资料库', '财经资料库 · 向量语义散点图谱、研报、公告与多模态财经资料'],
    ['__plugin_settings__', '⚙️ 插件设置', '打开 RoofTop Lab 插件设置（用户信息、会员管理、盯盘通知、研究池与外观等）'],
  ];

  const pluginSettingsDestinations = [
    ['userinfo', '用户信息', '用户信息 · 账号登录切换、个人资料管理与会员管理'],
    ['notifications', '盯盘通知', '插件设置 · 官方邮箱/微信代发与自定义 SMTP/飞书提醒绑定'],
    ['researchpool', '研究池与数据同步', '插件设置 · 核心观察标的池、数据后端同步与数据源延迟检测'],
    ['portfolio', '持仓管理', '插件设置 · 自动盯盘策略持仓与手工实盘持仓登记'],
    ['skills', 'Skills 目录管理', '插件设置 · 用户域 / 市场域 / Infra Skills 目录与文件管理'],
    ['syncsettings', '数据更新与连接', '插件设置 · 行情与资讯轮询频率及数据后端连接状态'],
    ['apiusage', '后端状态与用量', '插件设置 · 数据后端配额统计与并行内核状态遥测'],
    ['displaysettings', '外观与涨跌配色', '插件设置 · 浅色/深色主题、界面语言与 K 线红绿涨跌配色'],
  ];

  const isSettingsMode = () => (
    typeof window.isPluginSettingsMode === 'function'
      ? Boolean(window.isPluginSettingsMode())
      : document.body.classList.contains('plugin-settings-mode')
  );

  const dialog = document.createElement('dialog');
  dialog.className = 'workspace-command-dialog';
  dialog.setAttribute('aria-labelledby', 'workspaceCommandTitle');
  dialog.innerHTML = '<header class="workspace-command-head"><h2 id="workspaceCommandTitle">快速查找</h2><button type="button" aria-label="关闭快速查找">×</button></header><input type="search" aria-label="快速查找页面与功能" placeholder="输入总览、因子&amp;策略市场、回测、事件预测、财经资料库、插件设置…" autocomplete="off"><div class="workspace-command-results"></div>';
  document.body.append(dialog);
  const titleEl = dialog.querySelector('#workspaceCommandTitle');
  const input = dialog.querySelector('input');
  const results = dialog.querySelector('.workspace-command-results');

  function render() {
    results.replaceChildren();
    const isEn = Boolean(window.RoofTopI18n?.isEn?.());
    if (titleEl) titleEl.textContent = isEn ? 'Find' : '快速查找';
    const settingsActive = isSettingsMode();
    const list = settingsActive ? pluginSettingsDestinations : extensionDestinations;
    input.placeholder = settingsActive
      ? (isEn ? 'Find: User Info, Membership, Alerts, Research Pool, Portfolio, Skills, Appearance…' : '查找：输入用户信息、会员管理、盯盘通知、研究池、持仓、Skills、外观…')
      : (isEn ? 'Find: Overview, Market, Backtest, Event Forecast, Finance Library, Plugin Settings…' : '查找：输入总览、因子&策略市场、回测、事件预测、财经资料库、插件设置…');
    const query = input.value.trim().toLocaleLowerCase();
    const trText = s => (typeof window.RoofTopI18n?.translateText === 'function' ? window.RoofTopI18n.translateText(s) : '');
    for (const [route, label, section] of list.filter(row => `${row.join(' ')} ${trText(row[1])} ${trText(row[2])}`.toLocaleLowerCase().includes(query))) {
      const button = document.createElement('button');
      const name = document.createElement('span');
      const group = document.createElement('small');
      button.type = 'button';
      name.textContent = label;
      group.textContent = section;
      button.append(name, group);
      button.onclick = () => {
        dialog.close();
        if (route === '__plugin_settings__') {
          if (typeof window.openPluginSettings === 'function') {
            window.openPluginSettings('userinfo', { section: 'profile' });
          } else {
            window.navigateWorkspace?.('userinfo', { section: 'profile' });
          }
        } else {
          window.navigateWorkspace?.(route);
        }
        document.getElementById('pageTitle')?.focus();
      };
      results.append(button);
    }
    if (!results.children.length) {
      const p = document.createElement('p');
      p.textContent = settingsActive ? '没有匹配设置项，请尝试“用户信息”、“通知”或“Skills”。' : '没有匹配功能，请尝试“总览”、“因子&策略市场”、“回测”、“事件预测”或“财经资料库”。';
      results.append(p);
    }
  }

  function open() {
    if (dialog.open) return;
    input.value = '';
    render();
    dialog.showModal();
    input.focus();
  }

  window.openWorkspaceQuickFind = open;
  window.addEventListener('message', ev => {
    if (ev.data?.type === 'rooftop-lab:quick-open') open();
  });
  window.addEventListener('rooftop:lang-changed', () => {
    if (dialog.open) render();
  });

  document.getElementById('workspaceQuickOpen')?.addEventListener('click', open);
  dialog.querySelector('header button').onclick = () => dialog.close();
  dialog.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      dialog.close();
    }
  });
  input.addEventListener('input', render);
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      dialog.close();
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      results.querySelector('button')?.focus();
    }
    if (event.key === 'Enter') {
      event.preventDefault();
      results.querySelector('button')?.click();
    }
  });
  results.addEventListener('keydown', event => {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const buttons = [...results.querySelectorAll('button')];
    const index = buttons.indexOf(document.activeElement);
    buttons[(index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length]?.focus();
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      open();
    }
  });
})();
