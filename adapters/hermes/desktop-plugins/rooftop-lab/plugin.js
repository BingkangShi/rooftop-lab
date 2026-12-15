/**
 * RoofTop Lab Desktop Plugin for Hermes Agent
 * Location: $HERMES_HOME/desktop-plugins/rooftop-lab/plugin.js
 *
 * Plain uncompiled ESM — uses `jsx` / `jsxs` from `react/jsx-runtime` and
 * strictly verified `@hermes/plugin-sdk` exports (`cn`, `haptic`, `host`, `Tip`, `usePluginI18n`).
 */

import { cn, haptic, host, Tip, usePluginI18n } from '@hermes/plugin-sdk'
import { useCallback, useEffect, useRef, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'rooftop-lab'
const AGENT_APP_NAME = 'Hermes Agent'
const SIDECAR_BASE = 'http://127.0.0.1:18765'
const UI_LANG_STORAGE_KEY = 'rooftop-ui-lang'
const UI_LANG_SYNC_EVENT = 'rooftop-lab:hermes-lang-sync'

function withAgentApp(url) {
  if (!url) return url
  if (/[?&]agent_app=/.test(url)) return url
  const sep = url.includes('?') ? '&' : '?'
  return `${url}${sep}agent_app=${encodeURIComponent(AGENT_APP_NAME)}`
}

const HERMES_I18N = {
  en: {
    tabOverview: 'Overview',
    tabStrategyRefs: 'Factor & Strategy Market',
    tabStrategy: 'Backtest',
    tabGraphs: 'Event Forecast',
    tabReports: 'Finance Library',
    tabSearch: 'Find',
    tabSettings: '⚙️ Plugin Settings',
    mcpConnected: 'RoofTop MCP Server: Connected',
    mcpDisconnected: 'RoofTop MCP Server: Disconnected',
    mcpChecking: 'RoofTop MCP Server: Checking…',
    userNotLoggedIn: 'Not Signed In',
    usernamePrefix: 'Username: ',
    userTip: 'Open Plugin Settings · User Info',
    tierNotActivated: 'No Membership',
    tierUnpaid: 'Payment Required (¥20/mo)',
    tierTip: 'Open Plugin Settings · Membership Management',
    offlineTitle: 'RoofTop Lab Local Research Service (:18765) Standby',
    offlineHint: 'Call any mcp_rooftop_lab_* tool in chat to launch the Python Sidecar automatically, or click Retry below.',
    retryBtn: 'Retry Connection :18765',
    chipTip: 'RoofTop Lab 5-View Research Workbench (:18765)',
    chipToast: 'RoofTop Lab ready: switch between Overview, Factor & Strategy Market, Backtest, Event Forecast, and Finance Library in the RoofTop Lab pane.',
  },
  zh: {
    tabOverview: '总览',
    tabStrategyRefs: '因子&策略市场',
    tabStrategy: '回测',
    tabGraphs: '事件预测',
    tabReports: '财经资料库',
    tabSearch: '查找',
    tabSettings: '⚙️ 插件设置',
    mcpConnected: 'RoofTop MCP服务器：连接正常',
    mcpDisconnected: 'RoofTop MCP服务器：连接异常',
    mcpChecking: 'RoofTop MCP服务器：检测中…',
    userNotLoggedIn: '未登录',
    usernamePrefix: '用户名：',
    userTip: '点击进入插件设置 · 用户信息',
    tierNotActivated: '未开通会员',
    tierUnpaid: '待立即付费 (¥20/月)',
    tierTip: '点击进入插件设置 · 会员管理',
    offlineTitle: 'RoofTop Lab 本地投研服务 (:18765) 待启动',
    offlineHint: '在对话中调用任意 mcp_rooftop_lab_* 工具将自动拉起 Python Sidecar，或点击下方重试连接。',
    retryBtn: '重试连接 :18765',
    chipTip: 'RoofTop Lab 五视图投研工作台 (:18765)',
    chipToast: 'RoofTop Lab 已就绪：可在右侧 RoofTop Lab 面板切换总览 / 因子&策略市场 / 回测 / 事件预测 / 财经资料库。',
  },
}

const TIER_LABEL_EN_MAP = {
  '核心终端 (永久豁免)': 'Core Terminal (Permanent)',
  '正式会员 (¥20/月)': 'Member (¥20/mo)',
  '新用户2周免费体验': '2-Week Free Trial',
  '待立即付费 (¥20/月)': 'Payment Required (¥20/mo)',
  '未开通会员': 'No Membership',
}

function normalizeUiLang(raw) {
  if (typeof raw !== 'string') return null
  const v = raw.trim().toLowerCase()
  if (v === 'en' || v.startsWith('en-')) return 'en'
  if (v === 'zh' || v.startsWith('zh-')) return 'zh'
  return null
}

function readStoredLang() {
  try {
    return normalizeUiLang(window.localStorage.getItem(UI_LANG_STORAGE_KEY))
  } catch {
    return null
  }
}

function persistAndBroadcastLang(nextLang) {
  const norm = normalizeUiLang(nextLang)
  if (!norm) return
  try {
    if (window.localStorage.getItem(UI_LANG_STORAGE_KEY) !== norm) {
      window.localStorage.setItem(UI_LANG_STORAGE_KEY, norm)
    }
  } catch {
    // Ignore storage errors
  }
  try {
    window.dispatchEvent(new CustomEvent(UI_LANG_SYNC_EVENT, { detail: norm }))
  } catch {
    // Ignore
  }
}

function translateTierLabel(rawLabel, lang) {
  const trimmed = String(rawLabel || '').trim()
  if (!trimmed) return ''
  if (lang === 'en') return TIER_LABEL_EN_MAP[trimmed] || trimmed
  return trimmed
}

function useRoofTopHermesLang(hostT) {
  const [uiLang, setUiLang] = useState(() => readStoredLang())

  useEffect(() => {
    let cancelled = false
    const apply = (candidate) => {
      const norm = normalizeUiLang(candidate)
      if (!norm || cancelled) return
      try {
        if (window.localStorage.getItem(UI_LANG_STORAGE_KEY) !== norm) {
          window.localStorage.setItem(UI_LANG_STORAGE_KEY, norm)
        }
      } catch {
        // Ignore
      }
      setUiLang((prev) => (prev === norm ? prev : norm))
    }

    fetch(`${SIDECAR_BASE}/api/ui-preferences`, { cache: 'no-store' })
      .then((res) => (res && res.ok ? res.json() : null))
      .then((data) => {
        if (data && data.lang) apply(data.lang)
      })
      .catch(() => undefined)

    const onMessage = (ev) => {
      const msg = ev && ev.data
      if (msg && typeof msg === 'object' && msg.type === 'rooftop-lab:lang-changed') {
        apply(msg.lang)
      }
    }
    const onStorage = (ev) => {
      if (ev && ev.key === UI_LANG_STORAGE_KEY) apply(ev.newValue)
    }
    const onInternal = (ev) => {
      apply(ev && ev.detail)
    }

    window.addEventListener('message', onMessage)
    window.addEventListener('storage', onStorage)
    window.addEventListener(UI_LANG_SYNC_EVENT, onInternal)
    return () => {
      cancelled = true
      window.removeEventListener('message', onMessage)
      window.removeEventListener('storage', onStorage)
      window.removeEventListener(UI_LANG_SYNC_EVENT, onInternal)
    }
  }, [])

  const t = useCallback(
    (key) => {
      const resolved = uiLang || 'zh'
      if (resolved === 'en' && HERMES_I18N.en[key]) return HERMES_I18N.en[key]
      if (resolved === 'zh' && HERMES_I18N.zh[key]) return HERMES_I18N.zh[key]
      return hostT(key)
    },
    [hostT, uiLang],
  )

  return { uiLang: uiLang || 'zh', rawUiLang: uiLang, t }
}

const MAIN_VIEWS = [
  { id: 'overview', labelKey: 'tabOverview', route: 'overview' },
  { id: 'strategyrefs', labelKey: 'tabStrategyRefs', route: 'strategyrefs' },
  { id: 'strategy', labelKey: 'tabStrategy', route: 'strategy' },
  { id: 'graphs', labelKey: 'tabGraphs', route: 'graphs' },
  { id: 'reports', labelKey: 'tabReports', route: 'reports' },
]

function normalizeView(raw) {
  const v = typeof raw === 'string' ? raw.trim().toLowerCase() : ''
  if (v === 'strategyrefs' || v === 'market' || v === 'catalog' || v === 'factor-strategy-market') {
    return 'strategyrefs'
  }
  if (
    v === 'strategy' ||
    v === 'backtest' ||
    v === 'models' ||
    v === 'dataskillbt' ||
    v === 'factorskillbt'
  ) {
    return 'strategy'
  }
  if (v === 'graphs' || v === 'events' || v === 'event-forecast' || v === 'forecast') {
    return 'graphs'
  }
  if (v === 'reports' || v === 'library' || v === 'finance-library') {
    return 'reports'
  }
  return 'overview'
}

function buildSettingsUrl(subView = 'userinfo', section = '') {
  const qs = new URLSearchParams({ mode: 'plugin-settings', view: subView })
  if (section) qs.set('section', section)
  return withAgentApp(`${SIDECAR_BASE}/?${qs.toString()}`)
}

function RoofTopLabPane() {
  const hostT = usePluginI18n(ID)
  const { uiLang, rawUiLang, t } = useRoofTopHermesLang(hostT)
  const [activeId, setActiveId] = useState('overview')
  const [frameMode, setFrameMode] = useState('ext')
  const [frameSrc, setFrameSrc] = useState(() => withAgentApp(`${SIDECAR_BASE}/?view=overview`))
  const [reloadNonce, setReloadNonce] = useState(0)
  const [sidecarOnline, setSidecarOnline] = useState(false)
  const [sidecarChecked, setSidecarChecked] = useState(false)
  const [iframeLoaded, setIframeLoaded] = useState(false)
  const [backendConnected, setBackendConnected] = useState(null)
  const [userLabel, setUserLabel] = useState('')
  const [tierLabel, setTierLabel] = useState('')
  const iframeRef = useRef(null)

  useEffect(() => {
    if (typeof document === 'undefined' || document.getElementById('rt-hermes-spin-style')) return
    const style = document.createElement('style')
    style.id = 'rt-hermes-spin-style'
    style.textContent = '@keyframes rtHermesSpin{from{transform:rotate(0deg)}to{transform:rotate(360deg)}}'
    document.head.appendChild(style)
  }, [])

  useEffect(() => {
    setIframeLoaded(false)
    const fallback = setTimeout(() => setIframeLoaded(true), 8000)
    return () => clearTimeout(fallback)
  }, [frameSrc, reloadNonce])

  const refreshStatus = useCallback(() => {
    Promise.all([
      fetch(`${SIDECAR_BASE}/api/plugins`, { method: 'GET' })
        .then((res) => Boolean(res && res.ok))
        .catch(() => false),
      fetch(`${SIDECAR_BASE}/api/data-backend/status`, { cache: 'no-store' })
        .then((res) => res.json())
        .catch(() => null),
      fetch(`${SIDECAR_BASE}/api/auth/status`, {
        cache: 'no-store',
        headers: { 'X-Rooftop-Agent-App': encodeURIComponent(AGENT_APP_NAME) },
      })
        .then((res) => res.json())
        .catch(() => null),
      fetch(`${SIDECAR_BASE}/api/account/profile`, {
        cache: 'no-store',
        headers: { 'X-Rooftop-Agent-App': encodeURIComponent(AGENT_APP_NAME) },
      })
        .then((res) => res.json())
        .catch(() => null),
    ]).then(([isOnline, dbData, authData, profData]) => {
      setSidecarOnline(isOnline)
      setSidecarChecked(true)
      const connected = Boolean(
        isOnline &&
          dbData &&
          (dbData.status === 'CONNECTED' ||
            dbData.connected === true ||
            dbData.reachable === true ||
            (dbData.backend && dbData.backend.status === 'ok')),
      )
      setBackendConnected(connected)
      const serverLang = normalizeUiLang(authData && authData.ui_lang)
      if (serverLang && !rawUiLang) {
        persistAndBroadcastLang(serverLang)
      }
      const rawUser = String((profData && profData.username) || (authData && authData.username) || '').trim()
      const loggedIn = Boolean(((authData && authData.registered) || rawUser) && rawUser)
      setUserLabel(loggedIn ? rawUser : '')
      const blacklisted = Boolean(
        (authData && authData.mac_blacklisted) || (profData && profData.mac_blacklisted),
      )
      setTierLabel(
        loggedIn
          ? (profData && profData.membership_label) || (authData && authData.membership_label) || ''
          : blacklisted
            ? (authData && authData.membership_label) || t('tierUnpaid')
            : '',
      )
    })
  }, [rawUiLang, t])

  useEffect(() => {
    refreshStatus()
    const timer = setInterval(refreshStatus, 8000)
    const onMessage = (ev) => {
      const msg = ev && ev.data
      if (!msg || typeof msg !== 'object') return
      if (msg.type === 'rooftop-lab:auth-changed') {
        refreshStatus()
        return
      }
      if (msg.type === 'rooftop-lab:view-changed' || msg.type === 'rooftop-lab:open-extension') {
        setActiveId(normalizeView(msg.view ?? msg.route))
        setFrameMode('ext')
      }
    }
    window.addEventListener('message', onMessage)
    return () => {
      clearInterval(timer)
      window.removeEventListener('message', onMessage)
    }
  }, [refreshStatus, reloadNonce])

  const selectMainView = useCallback(
    (item) => {
      haptic('tap')
      setActiveId(item.id)
      const nextUrl = withAgentApp(`${SIDECAR_BASE}/?view=${encodeURIComponent(item.route)}`)
      if (frameMode === 'ext' && iframeRef.current && iframeRef.current.contentWindow) {
        try {
          iframeRef.current.contentWindow.postMessage(
            { type: 'rooftop-lab:navigate', view: item.route },
            '*',
          )
          return
        } catch {
          // Fallback to updating iframe src below
        }
      }
      setFrameMode('ext')
      setFrameSrc(nextUrl)
    },
    [frameMode],
  )

  const openQuickFind = useCallback(() => {
    haptic('tap')
    if (iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.postMessage({ type: 'rooftop-lab:quick-open' }, '*')
        return
      } catch {
        // Fallback below
      }
    }
    setActiveId('reports')
    setFrameMode('ext')
    setFrameSrc(withAgentApp(`${SIDECAR_BASE}/?view=reports`))
  }, [])

  const openSettingsSection = useCallback((subView, section = '') => {
    const cleanSub = typeof subView === 'string' ? subView.trim().toLowerCase() : ''
    if (
      cleanSub === 'strategyrefs' ||
      cleanSub === 'market' ||
      cleanSub === 'catalog' ||
      cleanSub === 'factor-strategy-market'
    ) {
      selectMainView(MAIN_VIEWS[1])
      return
    }
    haptic('tap')
    setActiveId(`settings:${subView}:${section}`)
    const nextUrl = buildSettingsUrl(subView, section)
    if (iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.postMessage(
          { type: 'rooftop-lab:navigate-settings', view: subView, section },
          '*',
        )
        if (frameMode === 'settings') return
      } catch {
        // Fallback below
      }
    }
    setFrameMode('settings')
    setFrameSrc(nextUrl)
  }, [frameMode, selectMainView])

  const handleReload = useCallback(() => {
    haptic('tap')
    setReloadNonce((n) => n + 1)
  }, [])

  return jsxs('div', {
    className: 'flex h-full min-h-0 w-full flex-col',
    children: [
      jsxs('div', {
        className: 'topbar flex flex-wrap items-center justify-between gap-2 text-[13px]',
        style: {
          minHeight: '56px',
          padding: '10px 16px',
          borderBottom: '1px solid var(--ui-stroke-secondary)',
          color: 'var(--ui-text-secondary)',
        },
        children: [
          jsxs('div', {
            className: 'flex flex-wrap items-center gap-1.5',
            children: MAIN_VIEWS.map((item) => {
              const isActive = activeId === item.id
              return jsx(
                'button',
                {
                  type: 'button',
                  onClick: () => selectMainView(item),
                  className: cn(
                    'tab-pill inline-flex items-center justify-content font-semibold transition-colors',
                    'hover:bg-(--chrome-action-hover)',
                  ),
                  style: {
                    height: '36px',
                    minHeight: '36px',
                    padding: '0 14px',
                    borderRadius: '9px',
                    fontSize: '15.5px',
                    fontWeight: isActive ? 700 : 600,
                    ...(isActive
                      ? {
                          color: 'var(--ui-accent)',
                          border: '1px solid var(--ui-accent)',
                        }
                      : {
                          color: 'var(--ui-text-secondary)',
                          border: '1px solid transparent',
                        }),
                  },
                  children: t(item.labelKey),
                },
                item.id,
              )
            }),
          }),
          jsxs('div', {
            className: 'flex flex-wrap items-center gap-2',
            children: [
              jsx('button', {
                type: 'button',
                onClick: openQuickFind,
                className: cn(
                  'action-btn inline-flex items-center font-medium transition-colors',
                  'hover:bg-(--chrome-action-hover)',
                ),
                style: {
                  height: '36px',
                  minHeight: '36px',
                  padding: '0 13px',
                  borderRadius: '9px',
                  fontSize: '13px',
                  color: 'var(--ui-text-secondary)',
                  border: '1px solid var(--ui-stroke-secondary)',
                },
                children: t('tabSearch'),
              }),
              jsxs('span', {
                className: 'status-tag inline-flex items-center gap-1.5 font-medium',
                style: {
                  height: '36px',
                  minHeight: '36px',
                  padding: '0 13px',
                  borderRadius: '9px',
                  fontSize: '12.5px',
                  color: backendConnected ? 'var(--ui-accent)' : 'var(--ui-text-secondary)',
                  border: '1px solid var(--ui-stroke-secondary)',
                },
                children: [
                  jsx('span', {
                    'aria-hidden': 'true',
                    children: backendConnected ? '●' : '○',
                  }),
                  jsx('span', {
                    children:
                      backendConnected === true
                        ? t('mcpConnected')
                        : backendConnected === false
                          ? t('mcpDisconnected')
                          : t('mcpChecking'),
                  }),
                ],
              }),
              jsx(Tip, {
                label: userLabel ? `${t('usernamePrefix')}${userLabel}` : t('userTip'),
                children: jsx('button', {
                  type: 'button',
                  onClick: () => openSettingsSection('userinfo', 'profile'),
                  className: cn(
                    'status-tag inline-flex items-center font-medium transition-colors',
                    'hover:bg-(--chrome-action-hover)',
                  ),
                  style: {
                    height: '36px',
                    minHeight: '36px',
                    padding: '0 13px',
                    borderRadius: '9px',
                    fontSize: '12.5px',
                    color:
                      activeId === 'settings:userinfo:profile'
                        ? 'var(--ui-accent)'
                        : 'var(--ui-text-secondary)',
                    border: '1px solid var(--ui-stroke-secondary)',
                  },
                  children: userLabel || t('userNotLoggedIn'),
                }),
              }),
              jsx(Tip, {
                label: t('tierTip'),
                children: jsx('button', {
                  type: 'button',
                  onClick: () => openSettingsSection('userinfo', 'membership'),
                  className: cn(
                    'status-tag inline-flex items-center font-medium transition-colors',
                    'hover:bg-(--chrome-action-hover)',
                  ),
                  style: {
                    height: '36px',
                    minHeight: '36px',
                    padding: '0 13px',
                    borderRadius: '9px',
                    fontSize: '12.5px',
                    color:
                      activeId === 'settings:userinfo:membership'
                        ? 'var(--ui-accent)'
                        : 'var(--ui-text-secondary)',
                    border: '1px solid var(--ui-stroke-secondary)',
                  },
                  children: translateTierLabel(tierLabel, uiLang) || t('tierNotActivated'),
                }),
              }),
              jsx('button', {
                type: 'button',
                onClick: () => openSettingsSection('userinfo', 'profile'),
                className: cn(
                  'action-btn inline-flex items-center font-medium transition-colors',
                  'hover:bg-(--chrome-action-hover)',
                ),
                style: {
                  height: '36px',
                  minHeight: '36px',
                  padding: '0 13px',
                  borderRadius: '9px',
                  fontSize: '13px',
                  ...(activeId.startsWith('settings:')
                    ? {
                        color: 'var(--ui-accent)',
                        border: '1px solid var(--ui-accent)',
                      }
                    : {
                        color: 'var(--ui-text-secondary)',
                        border: '1px solid var(--ui-stroke-secondary)',
                      }),
                },
                children: t('tabSettings'),
              }),
            ],
          }),
        ],
      }),
      jsxs('div', {
        className: 'relative flex min-h-0 flex-1 flex-col',
        children: [
          sidecarOnline
            ? jsx(
                'iframe',
                {
                  ref: iframeRef,
                  src: frameSrc,
                  title: 'RoofTop Lab',
                  onLoad: () => setIframeLoaded(true),
                  className: 'min-h-0 w-full flex-1 border-0',
                },
                `frame:${reloadNonce}`,
              )
            : sidecarChecked
              ? jsxs('div', {
                  className: 'flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-xs',
                  style: { color: 'var(--ui-text-secondary)' },
                  children: [
                    jsx('div', {
                      className: 'text-sm font-medium',
                      children: t('offlineTitle'),
                    }),
                    jsx('div', {
                      style: { color: 'var(--ui-text-tertiary)' },
                      children: t('offlineHint'),
                    }),
                    jsx('button', {
                      type: 'button',
                      onClick: handleReload,
                      className: cn(
                        'mt-1 rounded px-3 py-1 text-xs font-medium transition-colors',
                        'hover:bg-(--chrome-action-hover)',
                      ),
                      style: {
                        color: 'var(--ui-accent)',
                        border: '1px solid var(--ui-stroke-secondary)',
                      },
                      children: t('retryBtn'),
                    }),
                  ],
                })
              : null,
          (!sidecarChecked || (sidecarOnline && !iframeLoaded))
            ? jsx('div', {
                role: 'progressbar',
                'aria-busy': 'true',
                style: {
                  position: 'absolute',
                  inset: 0,
                  zIndex: 50,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  background: 'rgba(4, 9, 20, 0.72)',
                  backdropFilter: 'blur(2.5px)',
                },
                children: jsxs('div', {
                  style: {
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '20px 26px',
                    borderRadius: '14px',
                    background: 'rgba(15, 23, 42, 0.94)',
                    border: '1px solid rgba(148, 163, 184, 0.28)',
                    color: '#f1f5f9',
                    fontSize: '13px',
                    fontWeight: 600,
                  },
                  children: [
                    jsx('div', {
                      'aria-hidden': 'true',
                      style: {
                        width: '38px',
                        height: '38px',
                        borderRadius: '50%',
                        border: '3.5px solid rgba(56, 189, 248, 0.22)',
                        borderTopColor: '#38bdf8',
                        borderRightColor: '#22d3ee',
                        animation: 'rtHermesSpin 0.78s linear infinite',
                      },
                    }),
                    jsx('span', {
                      children: uiLang === 'en' ? 'Loading RoofTop Lab workbench…' : '正在加载 RoofTop Lab 投研工作台…',
                    }),
                  ],
                }),
              })
            : null,
        ],
      }),
    ],
  })
}

const WORKSPACE_PANE_KEY = `${ID}:workbench`
const WORKSPACE_PANE_FULL_ID = `plugin-workspace:${WORKSPACE_PANE_KEY}`
const STATIC_PANE_FULL_ID = `${ID}:pane`
let activeWorkspaceClose = null

function openOrFocusRoofTopPane() {
  if (typeof host.openWorkspace === 'function') {
    try {
      if (activeWorkspaceClose) {
        const visAtom =
          typeof host.paneVisibility === 'function'
            ? host.paneVisibility(WORKSPACE_PANE_FULL_ID)
            : null
        const isVisible = Boolean(
          visAtom && typeof visAtom.get === 'function' ? visAtom.get() : false,
        )
        if (typeof host.undismissPane === 'function') {
          host.undismissPane(WORKSPACE_PANE_FULL_ID)
        }
        if (typeof host.revealPane === 'function') {
          host.revealPane(WORKSPACE_PANE_FULL_ID)
        }
        if (isVisible) return true
        // Re-open cleanly if pane was dismissed or closed externally
        try {
          activeWorkspaceClose()
        } catch {
          // ignore
        }
        activeWorkspaceClose = null
      }
      const closeFn = host.openWorkspace(WORKSPACE_PANE_KEY, {
        title: 'RoofTop Lab',
        surface: 'tool-panel',
        minWidth: '460px',
        render: () => jsx(RoofTopLabPane, {}),
        onClose: () => {
          activeWorkspaceClose = null
        },
      })
      activeWorkspaceClose = typeof closeFn === 'function' ? closeFn : () => {}
      return true
    } catch {
      // Fallback to static pane reveal below
    }
  }
  try {
    if (typeof host.undismissPane === 'function') {
      host.undismissPane(STATIC_PANE_FULL_ID)
    }
    if (typeof host.revealPane === 'function') {
      host.revealPane(STATIC_PANE_FULL_ID)
      return true
    }
  } catch {
    // ignore
  }
  return false
}

function RoofTopLabChip() {
  const hostT = usePluginI18n(ID)
  const { t } = useRoofTopHermesLang(hostT)

  const handleClick = () => {
    haptic('tap')
    const opened = openOrFocusRoofTopPane()
    if (!opened) {
      host.notify({ kind: 'info', message: t('chipToast') })
    }
  }

  return jsx(Tip, {
    label: t('chipTip'),
    children: jsx('button', {
      type: 'button',
      'data-rooftop-chip': '1',
      className: cn(
        'inline-flex h-full items-center gap-1 px-1.5 text-[0.6875rem] transition-colors',
        'text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground',
      ),
      onClick: handleClick,
      children: 'RoofTop Lab :18765',
    }),
  })
}

function RoofTopLabSettingsPage() {
  const [online, setOnline] = useState(null)
  useEffect(() => {
    let alive = true
    fetch(`${SIDECAR_BASE}/api/plugins`)
      .then((r) => {
        if (alive) setOnline(r.ok)
      })
      .catch(() => {
        if (alive) setOnline(false)
      })
    return () => {
      alive = false
    }
  }, [])
  return jsxs('div', {
    className: 'flex flex-col gap-3 p-4 text-xs',
    children: [
      jsxs('div', {
        className: 'flex items-center justify-between gap-2',
        children: [
          jsx('div', {
            className: 'text-sm font-semibold',
            children: 'RoofTop Lab · 量化投研五视图工作台',
          }),
          jsx('button', {
            type: 'button',
            onClick: () => {
              haptic('tap')
              openOrFocusRoofTopPane()
            },
            className: cn(
              'rounded px-2.5 py-1 text-xs font-medium transition-colors',
              'hover:bg-(--chrome-action-hover)',
            ),
            style: {
              color: 'var(--ui-accent)',
              border: '1px solid var(--ui-accent)',
            },
            children: '打开 RoofTop Lab 工作台',
          }),
        ],
      }),
      jsx('div', {
        style: { color: 'var(--ui-text-secondary)' },
        children:
          online === true
            ? '本地投研服务 (:18765) 连接正常。点击底部状态栏右下角「RoofTop Lab :18765」或上方按钮即可打开五视图投研工作台。'
            : online === false
              ? '本地投研服务 (:18765) 待启动。在对话中调用任意 rooftop_* 工具将自动启动 Sidecar。'
              : '正在检测本地投研服务 (:18765)...',
      }),
      jsx('iframe', {
        src: withAgentApp(`${SIDECAR_BASE}/?mode=plugin-settings&view=userinfo`),
        title: 'RoofTop Lab Plugin Settings',
        className: 'w-full rounded border',
        style: { height: '560px', borderColor: 'var(--ui-stroke-secondary)' },
      }),
    ],
  })
}

export default {
  id: ID,
  name: 'RoofTop Lab',
  description: 'RoofTop Lab 量化投研、因子与策略市场、因果事件预测与财经资料库五视图工作台',
  defaultEnabled: true,
  register(ctx) {
    ctx.i18n.register(HERMES_I18N)

    if (typeof host.openWorkspace !== 'function') {
      ctx.register({
        id: 'pane',
        area: 'panes',
        title: 'RoofTop Lab',
        data: {
          placement: 'right',
          width: '560px',
          minWidth: '380px',
          collapsible: true,
          dock: { pane: 'workspace', pos: 'right' },
          tabTitle: () => 'RoofTop Lab',
          tabTitleText: () => 'RoofTop Lab',
        },
        render: () => jsx(RoofTopLabPane, {}),
      })
    }

    ctx.register({
      id: 'chip',
      area: 'statusBar.right',
      order: 130,
      render: () => jsx(RoofTopLabChip, {}),
    })

    if (typeof ctx.registerSettingsPage === 'function') {
      ctx.registerSettingsPage({
        id: 'settings',
        title: 'RoofTop Lab',
        order: 40,
        render: () => jsx(RoofTopLabSettingsPage, {}),
      })
    }

    if (typeof ctx.onDispose === 'function') {
      ctx.onDispose(() => {
        if (activeWorkspaceClose) {
          try {
            activeWorkspaceClose()
          } catch {
            // ignore
          }
          activeWorkspaceClose = null
        }
      })
    }
  },
}
