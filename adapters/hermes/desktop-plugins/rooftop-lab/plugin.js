/**
 * RoofTop Lab Desktop Plugin for Hermes Agent (1:1 DSH UI & Feature Parity)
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
    brandTitle: 'RoofTop Lab',
    tabOverview: 'Overview',
    tabStrategyRefs: 'Factor & Strategy Market',
    tabStrategy: 'Backtest',
    tabGraphs: 'Event Forecast',
    tabReports: 'Finance Library',
    tabSearch: 'Find',
    quickFindTip: 'Quick find views & features (Ctrl+K)',
    tabSettings: '⚙️ Plugin Settings',
    backToViews: '← Back to Views',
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
    settingsTitle: 'RoofTop Lab · 5-View Quantitative Research Workbench',
    openWorkbenchBtn: 'Open RoofTop Lab Workbench',
    settingsOnline: 'Local research sidecar (:18765) is connected. Click "RoofTop Lab :18765" in the bottom status bar or the button above to open the 5-view workbench.',
    settingsOffline: 'Local research sidecar (:18765) is standby. Calling any rooftop_* tool in chat starts it automatically.',
    settingsChecking: 'Checking local research sidecar (:18765)…',
  },
  zh: {
    brandTitle: 'RoofTop Lab',
    tabOverview: '总览',
    tabStrategyRefs: '因子&策略市场',
    tabStrategy: '回测',
    tabGraphs: '事件预测',
    tabReports: '财经资料库',
    tabSearch: '查找',
    quickFindTip: '快速查找页面与功能 (Ctrl+K)',
    tabSettings: '⚙️ 插件设置',
    backToViews: '← 返回扩展视图',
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
    settingsTitle: 'RoofTop Lab · 量化投研五视图工作台',
    openWorkbenchBtn: '打开 RoofTop Lab 工作台',
    settingsOnline: '本地投研服务 (:18765) 连接正常。点击底部状态栏右下角「RoofTop Lab :18765」或上方按钮即可打开五视图投研工作台。',
    settingsOffline: '本地投研服务 (:18765) 待启动。在对话中调用任意 rooftop_* 工具将自动启动 Sidecar。',
    settingsChecking: '正在检测本地投研服务 (:18765)...',
  },
}

const TIER_LABEL_EN_MAP = {
  '核心终端 (永久豁免)': 'Core Terminal (Permanent)',
  '正式会员 (¥20/月)': 'Member (¥20/mo)',
  '新用户2周免费体验': '2-Week Free Trial',
  '待立即付费 (¥20/月)': 'Payment Required (¥20/mo)',
  '未开通会员': 'No Membership',
}

const TIER_LABEL_ZH_MAP = {
  'Core Terminal (Permanent)': '核心终端 (永久豁免)',
  'Member (¥20/mo)': '正式会员 (¥20/月)',
  '2-Week Free Trial': '新用户2周免费体验',
  'Payment Required (¥20/mo)': '待立即付费 (¥20/月)',
  'No Membership': '未开通会员',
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
  return TIER_LABEL_ZH_MAP[trimmed] || trimmed
}

function tierTagStyle(tierCode, isActive) {
  const base = {
    height: '34px',
    minHeight: '34px',
    padding: '0 11px',
    borderRadius: '9px',
    fontSize: '12.5px',
    fontWeight: isActive ? 600 : 500,
    whiteSpace: 'nowrap',
    border: '1px solid rgba(148, 163, 184, 0.28)',
    background: 'rgba(148, 163, 184, 0.1)',
    color: '#cbd5e1',
  }
  if (isActive) {
    return {
      ...base,
      border: '1px solid #38bdf8',
      background: 'rgba(56, 189, 248, 0.18)',
      color: '#38bdf8',
    }
  }
  if (tierCode === 'PERMANENT') {
    return {
      ...base,
      border: '1px solid rgba(245, 158, 11, 0.42)',
      background: 'rgba(245, 158, 11, 0.12)',
      color: '#fbbf24',
    }
  }
  if (tierCode === 'MEMBER') {
    return {
      ...base,
      border: '1px solid rgba(56, 189, 248, 0.4)',
      background: 'rgba(56, 189, 248, 0.12)',
      color: '#38bdf8',
    }
  }
  if (tierCode === 'TRIAL') {
    return {
      ...base,
      border: '1px solid rgba(34, 197, 94, 0.38)',
      background: 'rgba(34, 197, 94, 0.1)',
      color: '#4ade80',
    }
  }
  if (tierCode === 'UNPAID') {
    return {
      ...base,
      border: '1px solid rgba(239, 68, 68, 0.42)',
      background: 'rgba(239, 68, 68, 0.12)',
      color: '#f87171',
    }
  }
  return base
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

// 1:1 DSH route parity: "回测" opens Strategy Backtest ("models") first.
const MAIN_VIEWS = [
  { id: 'overview', labelKey: 'tabOverview', route: 'overview' },
  { id: 'strategyrefs', labelKey: 'tabStrategyRefs', route: 'strategyrefs' },
  { id: 'strategy', labelKey: 'tabStrategy', route: 'models' },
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

function BrandIconSvg() {
  return jsxs('svg', {
    width: 15,
    height: 15,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
    children: [
      jsx('path', { d: 'M5 4v16M3 8h4v8H3zM12 6v14M10 10h4v6h-4zM18 9l3-3M18 9l3 7M18 9l-4 4' }),
      jsx('circle', { cx: 18, cy: 9, r: 2 }),
    ],
  })
}

function SearchIconSvg() {
  return jsxs('svg', {
    width: 13,
    height: 13,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2.1,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
    style: { flexShrink: 0, opacity: 0.86 },
    children: [
      jsx('circle', { cx: 11, cy: 11, r: 7 }),
      jsx('path', { d: 'm20 20-3.5-3.5' }),
    ],
  })
}

function UserIconSvg() {
  return jsxs('svg', {
    width: 12,
    height: 12,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
    style: { flexShrink: 0, opacity: 0.88 },
    children: [
      jsx('circle', { cx: 12, cy: 8, r: 4 }),
      jsx('path', { d: 'M4 20c0-4 3.6-7 8-7s8 3 8 7' }),
    ],
  })
}

function CrownIconSvg() {
  return jsx('svg', {
    width: 12,
    height: 12,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
    style: { flexShrink: 0, opacity: 0.88 },
    children: jsx('path', { d: 'm3 8 4.5 4L12 5l4.5 7L21 8l-2 11H5L3 8z' }),
  })
}

function RoofTopLabPane() {
  const hostT = usePluginI18n(ID)
  const { uiLang, rawUiLang, t } = useRoofTopHermesLang(hostT)
  const [activeView, setActiveView] = useState('overview')
  const [settingsMode, setSettingsMode] = useState(false)
  const [settingsSubView, setSettingsSubView] = useState('')
  const [settingsSection, setSettingsSection] = useState('')
  const [frameSrc, setFrameSrc] = useState(() => withAgentApp(`${SIDECAR_BASE}/?view=overview`))
  const [reloadNonce, setReloadNonce] = useState(0)
  const [sidecarOnline, setSidecarOnline] = useState(false)
  const [sidecarChecked, setSidecarChecked] = useState(false)
  const [iframeLoaded, setIframeLoaded] = useState(false)
  const [backendConnected, setBackendConnected] = useState(null)
  const [backendDetail, setBackendDetail] = useState('')
  const [userLabel, setUserLabel] = useState('')
  const [tierCode, setTierCode] = useState('NONE')
  const [tierLabel, setTierLabel] = useState('')
  const iframeRef = useRef(null)
  const lastManualNavRef = useRef({ view: 'overview', at: 0 })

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
      fetch(`${SIDECAR_BASE}/api/ui-preferences`, { cache: 'no-store' })
        .then((res) => (res && res.ok ? res.json() : null))
        .catch(() => null),
    ]).then(([isOnline, dbData, authData, profData, prefData]) => {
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
      const detail =
        dbData && typeof dbData.base_url === 'string' && dbData.base_url
          ? `${dbData.base_url}${connected ? ' (CONNECTED)' : ''}`
          : ''
      setBackendDetail(detail)

      const serverLang = normalizeUiLang((prefData && prefData.lang) || (authData && authData.ui_lang))
      if (serverLang && !rawUiLang) {
        persistAndBroadcastLang(serverLang)
      }
      const rawUser = String((profData && profData.username) || (authData && authData.username) || '').trim()
      const loggedIn = Boolean(((authData && authData.registered) || rawUser) && rawUser)
      setUserLabel(loggedIn ? rawUser : '')
      const blacklisted = Boolean(
        (authData && authData.mac_blacklisted) || (profData && profData.mac_blacklisted),
      )
      const nextTier = loggedIn
        ? String((profData && profData.membership_tier) || (authData && authData.membership_tier) || 'MEMBER').trim().toUpperCase()
        : blacklisted
          ? 'UNPAID'
          : 'NONE'
      setTierCode(nextTier || 'NONE')
      setTierLabel(
        loggedIn
          ? (profData && profData.membership_label) || (authData && authData.membership_label) || ''
          : blacklisted
            ? (authData && authData.membership_label) || t('tierUnpaid')
            : '',
      )
    })
  }, [rawUiLang, t])

  const navigateExtensionView = useCallback((viewId) => {
    haptic('tap')
    const normalized = normalizeView(viewId)
    lastManualNavRef.current = { view: normalized, at: Date.now() }
    setActiveView(normalized)
    setSettingsMode(false)
    setSettingsSubView('')
    setSettingsSection('')
    const targetRoute = normalized === 'strategy' ? 'models' : normalized
    const nextUrl = withAgentApp(`${SIDECAR_BASE}/?view=${encodeURIComponent(targetRoute)}`)
    if (iframeLoaded && iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.postMessage(
          { type: 'rooftop-lab:navigate', view: targetRoute },
          '*',
        )
        return
      } catch {
        // Fallback to src navigation below
      }
    }
    setFrameSrc(nextUrl)
  }, [iframeLoaded])

  const openQuickFind = useCallback(() => {
    haptic('tap')
    try {
      iframeRef.current?.focus()
    } catch {
      // ignore
    }
    if (iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.postMessage({ type: 'rooftop-lab:quick-open' }, '*')
        return
      } catch {
        // Fallback below
      }
    }
  }, [])

  const openSettingsSection = useCallback((subView = 'userinfo', section = '') => {
    const cleanSub = typeof subView === 'string' ? subView.trim().toLowerCase() : 'userinfo'
    if (
      cleanSub === 'strategyrefs' ||
      cleanSub === 'market' ||
      cleanSub === 'catalog' ||
      cleanSub === 'factor-strategy-market'
    ) {
      navigateExtensionView('strategyrefs')
      return
    }
    haptic('tap')
    const finalSub = cleanSub || 'userinfo'
    const finalSec = String(section || '').trim()
    setSettingsMode(true)
    setSettingsSubView(finalSub)
    setSettingsSection(finalSec)
    const context = finalSec ? { section: finalSec } : {}
    if (iframeLoaded && iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.postMessage(
          { type: 'rooftop-lab:navigate-settings', view: finalSub, section: finalSec, context },
          '*',
        )
        return
      } catch {
        // Fallback below
      }
    }
    setFrameSrc(buildSettingsUrl(finalSub, finalSec))
  }, [iframeLoaded, navigateExtensionView])

  const togglePluginSettings = useCallback(() => {
    if (settingsMode) {
      navigateExtensionView(activeView)
    } else {
      openSettingsSection('userinfo', 'profile')
    }
  }, [activeView, navigateExtensionView, openSettingsSection, settingsMode])

  useEffect(() => {
    const onKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && String(event.key || '').toLowerCase() === 'k') {
        event.preventDefault()
        openQuickFind()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [openQuickFind])

  useEffect(() => {
    refreshStatus()
    const timer = setInterval(refreshStatus, 6000)
    const onMessage = (ev) => {
      const msg = ev && ev.data
      if (!msg || typeof msg !== 'object') return
      if (msg.type === 'rooftop-lab:auth-changed') {
        refreshStatus()
        return
      }
      if (msg.type === 'rooftop-lab:open-settings') {
        const sub = typeof msg.view === 'string' ? msg.view.trim() : 'userinfo'
        const lowerSub = sub.toLowerCase()
        if (
          lowerSub === 'strategyrefs' ||
          lowerSub === 'market' ||
          lowerSub === 'catalog' ||
          lowerSub === 'factor-strategy-market'
        ) {
          setActiveView('strategyrefs')
          setSettingsSubView('')
          setSettingsSection('')
          setSettingsMode(false)
          return
        }
        const sec =
          typeof msg.section === 'string'
            ? msg.section.trim()
            : msg.context && typeof msg.context.section === 'string'
              ? msg.context.section.trim()
              : ''
        setSettingsSubView(sub)
        setSettingsSection(sec)
        setSettingsMode(true)
        return
      }
      if (msg.type === 'rooftop-lab:close-settings' || msg.type === 'rooftop-lab:open-extension') {
        if (msg.view) {
          const nextView = normalizeView(msg.view)
          const guard = lastManualNavRef.current
          if (!(guard && Date.now() - guard.at < 1200 && nextView !== guard.view)) {
            setActiveView(nextView)
          }
        }
        setSettingsSubView('')
        setSettingsSection('')
        setSettingsMode(false)
        return
      }
      if (msg.type === 'rooftop-lab:view-changed') {
        const nextView = normalizeView(msg.view ?? msg.route)
        const guard = lastManualNavRef.current
        if (guard && Date.now() - guard.at < 1200 && nextView !== guard.view) {
          return
        }
        setActiveView(nextView)
        setSettingsMode(false)
        setSettingsSubView('')
        setSettingsSection('')
      }
    }
    window.addEventListener('message', onMessage)
    return () => {
      clearInterval(timer)
      window.removeEventListener('message', onMessage)
    }
  }, [refreshStatus, reloadNonce])

  const handleReload = useCallback(() => {
    haptic('tap')
    setReloadNonce((n) => n + 1)
    refreshStatus()
  }, [refreshStatus])

  const mcpText =
    backendConnected === true
      ? t('mcpConnected')
      : backendConnected === false
        ? t('mcpDisconnected')
        : t('mcpChecking')
  const isUserActive = settingsMode && settingsSubView === 'userinfo' && settingsSection !== 'membership'
  const isTierActive = settingsMode && settingsSubView === 'userinfo' && settingsSection === 'membership'

  return jsxs('div', {
    className: 'flex h-full min-h-0 w-full flex-col',
    style: { background: '#0d121c', color: '#e6eef8' },
    children: [
      jsxs('header', {
        role: 'toolbar',
        'aria-label': t('brandTitle'),
        className: 'topbar flex flex-wrap items-center justify-between gap-2 text-[13px]',
        style: {
          minHeight: '56px',
          padding: '8px 14px',
          borderBottom: '1px solid #2d3b54',
          background: '#0f1726',
          color: '#e6eef8',
          flexShrink: 0,
        },
        children: [
          jsxs('div', {
            className: 'flex flex-wrap items-center gap-1.5',
            children: [
              jsxs('span', {
                className: 'inline-flex items-center gap-1.5 pr-1 font-semibold',
                style: { fontSize: '15px', color: '#f8fafc', whiteSpace: 'nowrap' },
                children: [
                  jsx(BrandIconSvg, {}),
                  jsx('span', { children: t('brandTitle') }),
                ],
              }),
              jsx('span', {
                'aria-hidden': 'true',
                style: { width: '1px', height: '18px', background: 'rgba(148, 163, 184, 0.25)' },
              }),
              settingsMode
                ? jsx('button', {
                    type: 'button',
                    onClick: () => navigateExtensionView(activeView),
                    className: 'inline-flex items-center font-medium transition-colors',
                    style: {
                      height: '34px',
                      minHeight: '34px',
                      padding: '0 12px',
                      borderRadius: '9px',
                      fontSize: '13px',
                      border: '1px solid #38bdf8',
                      color: '#38bdf8',
                      background: 'rgba(56, 189, 248, 0.12)',
                      whiteSpace: 'nowrap',
                      cursor: 'pointer',
                    },
                    children: t('backToViews'),
                  })
                : jsxs('nav', {
                    'aria-label': t('brandTitle'),
                    className: 'flex flex-wrap items-center gap-1',
                    children: MAIN_VIEWS.map((item) => {
                      const isActive = !settingsMode && activeView === item.id
                      return jsx(
                        'button',
                        {
                          type: 'button',
                          'aria-pressed': isActive ? 'true' : 'false',
                          onClick: () => navigateExtensionView(item.id),
                          className: 'tab-pill inline-flex items-center justify-center transition-colors',
                          style: {
                            height: '34px',
                            minHeight: '34px',
                            padding: '0 12px',
                            borderRadius: '9px',
                            fontSize: '15px',
                            fontWeight: isActive ? 700 : 600,
                            border: 0,
                            whiteSpace: 'nowrap',
                            cursor: 'pointer',
                            background: isActive ? 'rgba(56, 189, 248, 0.16)' : 'transparent',
                            color: isActive ? '#38bdf8' : '#cbd5e1',
                          },
                          children: t(item.labelKey),
                        },
                        item.id,
                      )
                    }),
                  }),
            ],
          }),
          jsxs('div', {
            className: 'flex flex-wrap items-center gap-1.5',
            children: [
              jsx(Tip, {
                label: t('quickFindTip'),
                children: jsxs('button', {
                  type: 'button',
                  onClick: openQuickFind,
                  className: 'action-btn inline-flex items-center gap-1.5 font-medium transition-colors',
                  style: {
                    height: '34px',
                    minHeight: '34px',
                    padding: '0 11px',
                    borderRadius: '9px',
                    fontSize: '12.5px',
                    color: '#e2e8f0',
                    background: 'transparent',
                    border: '1px solid rgba(148, 163, 184, 0.28)',
                    whiteSpace: 'nowrap',
                    cursor: 'pointer',
                  },
                  children: [
                    jsx(SearchIconSvg, {}),
                    jsx('span', { children: t('tabSearch') }),
                    jsx('kbd', {
                      style: {
                        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
                        fontSize: '10px',
                        lineHeight: '14px',
                        padding: '0 4px',
                        borderRadius: '4px',
                        border: '1px solid rgba(148, 163, 184, 0.3)',
                        color: '#94a3b8',
                        background: 'rgba(15, 23, 42, 0.55)',
                      },
                      children: 'Ctrl K',
                    }),
                  ],
                }),
              }),
              jsxs('span', {
                role: 'status',
                title: backendDetail || mcpText,
                className: 'status-tag inline-flex items-center gap-1.5 font-medium',
                style: {
                  height: '34px',
                  minHeight: '34px',
                  padding: '0 11px',
                  borderRadius: '9px',
                  fontSize: '12.5px',
                  whiteSpace: 'nowrap',
                  border:
                    backendConnected === true
                      ? '1px solid rgba(34, 197, 94, 0.35)'
                      : backendConnected === false
                        ? '1px solid rgba(239, 68, 68, 0.38)'
                        : '1px solid rgba(148, 163, 184, 0.28)',
                  background:
                    backendConnected === true
                      ? 'rgba(34, 197, 94, 0.1)'
                      : backendConnected === false
                        ? 'rgba(239, 68, 68, 0.12)'
                        : 'rgba(148, 163, 184, 0.1)',
                  color: backendConnected === false ? '#fca5a5' : '#e2e8f0',
                },
                children: [
                  jsx('span', {
                    'aria-hidden': 'true',
                    style: {
                      width: '7px',
                      height: '7px',
                      borderRadius: '50%',
                      flexShrink: 0,
                      display: 'inline-block',
                      background:
                        backendConnected === true
                          ? '#22c55e'
                          : backendConnected === false
                            ? '#ef4444'
                            : '#f59e0b',
                    },
                  }),
                  jsx('span', { children: mcpText }),
                ],
              }),
              jsx(Tip, {
                label: userLabel ? `${t('usernamePrefix')}${userLabel}` : t('userTip'),
                children: jsxs('button', {
                  type: 'button',
                  onClick: () => openSettingsSection('userinfo', 'profile'),
                  className: 'status-tag inline-flex items-center gap-1.5 font-medium transition-colors',
                  style: {
                    height: '34px',
                    minHeight: '34px',
                    padding: '0 11px',
                    borderRadius: '9px',
                    fontSize: '12.5px',
                    fontWeight: isUserActive ? 600 : 500,
                    whiteSpace: 'nowrap',
                    cursor: 'pointer',
                    border: isUserActive ? '1px solid #38bdf8' : '1px solid rgba(148, 163, 184, 0.28)',
                    background: isUserActive ? 'rgba(56, 189, 248, 0.18)' : 'rgba(148, 163, 184, 0.1)',
                    color: isUserActive ? '#38bdf8' : '#cbd5e1',
                  },
                  children: [
                    jsx(UserIconSvg, {}),
                    jsx('span', { children: userLabel || t('userNotLoggedIn') }),
                  ],
                }),
              }),
              jsx(Tip, {
                label: t('tierTip'),
                children: jsxs('button', {
                  type: 'button',
                  'data-tier': tierCode,
                  onClick: () => openSettingsSection('userinfo', 'membership'),
                  className: 'status-tag inline-flex items-center gap-1.5 font-medium transition-colors',
                  style: {
                    ...tierTagStyle(tierCode, isTierActive),
                    cursor: 'pointer',
                  },
                  children: [
                    jsx(CrownIconSvg, {}),
                    jsx('span', { children: translateTierLabel(tierLabel, uiLang) || t('tierNotActivated') }),
                  ],
                }),
              }),
              jsx('button', {
                type: 'button',
                'aria-pressed': settingsMode ? 'true' : 'false',
                onClick: togglePluginSettings,
                className: 'action-btn inline-flex items-center font-medium transition-colors',
                style: {
                  height: '34px',
                  minHeight: '34px',
                  padding: '0 11px',
                  borderRadius: '9px',
                  fontSize: '12.5px',
                  whiteSpace: 'nowrap',
                  cursor: 'pointer',
                  ...(settingsMode
                    ? {
                        color: '#38bdf8',
                        border: '1px solid #38bdf8',
                        background: 'rgba(56, 189, 248, 0.12)',
                      }
                    : {
                        color: '#e2e8f0',
                        border: '1px solid rgba(148, 163, 184, 0.28)',
                        background: 'transparent',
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
        style: { background: '#0d121c' },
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
                  style: { background: '#0d121c' },
                },
                `frame:${reloadNonce}`,
              )
            : sidecarChecked
              ? jsxs('div', {
                  className: 'flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-xs',
                  style: { color: '#94a3b8' },
                  children: [
                    jsx('div', {
                      className: 'text-sm font-medium',
                      style: { color: '#f8fafc' },
                      children: t('offlineTitle'),
                    }),
                    jsx('div', {
                      style: { color: '#94a3b8' },
                      children: t('offlineHint'),
                    }),
                    jsx('button', {
                      type: 'button',
                      onClick: handleReload,
                      className: 'mt-1 rounded px-3 py-1.5 text-xs font-medium transition-colors',
                      style: {
                        color: '#ffffff',
                        background: '#0284c7',
                        border: 0,
                        borderRadius: '8px',
                        cursor: 'pointer',
                      },
                      children: t('retryBtn'),
                    }),
                  ],
                })
              : null,
          !sidecarChecked || (sidecarOnline && !iframeLoaded)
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
  const hostT = usePluginI18n(ID)
  const { t } = useRoofTopHermesLang(hostT)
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
            children: t('settingsTitle'),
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
              color: '#38bdf8',
              border: '1px solid #38bdf8',
            },
            children: t('openWorkbenchBtn'),
          }),
        ],
      }),
      jsx('div', {
        style: { color: 'var(--ui-text-secondary)' },
        children:
          online === true
            ? t('settingsOnline')
            : online === false
              ? t('settingsOffline')
              : t('settingsChecking'),
      }),
      jsx('iframe', {
        src: withAgentApp(`${SIDECAR_BASE}/?mode=plugin-settings&view=userinfo`),
        title: 'RoofTop Lab Plugin Settings',
        className: 'w-full rounded border',
        style: { height: '640px', borderColor: '#2d3b54', background: '#0d121c' },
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
