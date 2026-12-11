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
const SIDECAR_BASE = 'http://127.0.0.1:18765'

const TOOLBAR_VIEWS = [
  { id: 'overview', labelKey: 'tabOverview', mode: 'ext', route: 'overview' },
  { id: 'strategy', labelKey: 'tabStrategy', mode: 'ext', route: 'strategy' },
  { id: 'graphs', labelKey: 'tabGraphs', mode: 'ext', route: 'graphs' },
  { id: 'reports', labelKey: 'tabReports', mode: 'ext', route: 'reports' },
  { id: 'search', labelKey: 'tabSearch', mode: 'ext', route: 'reports' },
  { id: 'running', labelKey: 'tabRunning', mode: 'settings', route: 'apiusage' },
  { id: 'settings', labelKey: 'tabSettings', mode: 'settings', route: 'dshllm' },
]

function buildIframeUrl(viewItem) {
  if (viewItem.mode === 'settings') {
    return `${SIDECAR_BASE}/?mode=plugin-settings&view=${encodeURIComponent(viewItem.route)}`
  }
  return `${SIDECAR_BASE}/?view=${encodeURIComponent(viewItem.route)}`
}

function RoofTopLabPane() {
  const t = usePluginI18n(ID)
  const [activeId, setActiveId] = useState('overview')
  const [frameMode, setFrameMode] = useState('ext')
  const [frameSrc, setFrameSrc] = useState(`${SIDECAR_BASE}/?view=overview`)
  const [reloadNonce, setReloadNonce] = useState(0)
  const [sidecarOnline, setSidecarOnline] = useState(false)
  const iframeRef = useRef(null)

  useEffect(() => {
    let cancelled = false
    const checkHealth = () => {
      fetch(`${SIDECAR_BASE}/api/plugins`, { method: 'GET' })
        .then((res) => {
          if (!cancelled) setSidecarOnline(Boolean(res && res.ok))
        })
        .catch(() => {
          if (!cancelled) setSidecarOnline(false)
        })
    }
    checkHealth()
    const timer = setInterval(checkHealth, 8000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [reloadNonce])

  const selectTab = useCallback(
    (item) => {
      haptic('tap')
      setActiveId(item.id)
      const nextUrl = buildIframeUrl(item)
      if (item.mode === 'ext' && frameMode === 'ext' && iframeRef.current && iframeRef.current.contentWindow) {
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
      setFrameMode(item.mode)
      setFrameSrc(nextUrl)
    },
    [frameMode],
  )

  const handleReload = useCallback(() => {
    haptic('tap')
    setReloadNonce((n) => n + 1)
  }, [])

  return jsxs('div', {
    className: 'flex h-full min-h-0 w-full flex-col',
    children: [
      jsxs('div', {
        className: 'flex flex-wrap items-center justify-between gap-1.5 px-2.5 py-1.5 text-xs',
        style: {
          borderBottom: '1px solid var(--ui-stroke-secondary)',
          color: 'var(--ui-text-secondary)',
        },
        children: [
          jsxs('div', {
            className: 'flex flex-wrap items-center gap-1',
            children: TOOLBAR_VIEWS.map((item) => {
              const isActive = activeId === item.id
              return jsx(
                'button',
                {
                  type: 'button',
                  onClick: () => selectTab(item),
                  className: cn(
                    'rounded px-2 py-0.5 text-xs font-medium transition-colors',
                    'hover:bg-(--chrome-action-hover)',
                  ),
                  style: isActive
                    ? {
                        color: 'var(--ui-accent)',
                        border: '1px solid var(--ui-accent)',
                      }
                    : {
                        color: 'var(--ui-text-secondary)',
                        border: '1px solid transparent',
                      },
                  children: t(item.labelKey),
                },
                item.id,
              )
            }),
          }),
          jsxs('div', {
            className: 'flex items-center gap-1.5',
            children: [
              jsx('span', {
                className: 'text-[11px]',
                style: {
                  color: sidecarOnline ? 'var(--ui-accent)' : 'var(--ui-text-tertiary)',
                },
                children: sidecarOnline ? t('statusReady') : t('statusWaiting'),
              }),
              jsx(Tip, {
                label: t('reloadTip'),
                children: jsx('button', {
                  type: 'button',
                  onClick: handleReload,
                  className: cn(
                    'rounded px-1.5 py-0.5 text-xs transition-colors',
                    'hover:bg-(--chrome-action-hover)',
                  ),
                  style: {
                    color: 'var(--ui-text-secondary)',
                    border: '1px solid var(--ui-stroke-secondary)',
                  },
                  children: '↻',
                }),
              }),
            ],
          }),
        ],
      }),
      sidecarOnline
        ? jsx(
            'iframe',
            {
              ref: iframeRef,
              src: frameSrc,
              title: 'RoofTop Lab',
              className: 'min-h-0 w-full flex-1 border-0',
            },
            `${frameMode}:${reloadNonce}`,
          )
        : jsxs('div', {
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
          }),
    ],
  })
}

function RoofTopLabChip() {
  const t = usePluginI18n(ID)

  return jsx(Tip, {
    label: t('chipTip'),
    children: jsx('button', {
      type: 'button',
      className: cn(
        'inline-flex h-full items-center gap-1 px-1.5 text-[0.6875rem] transition-colors',
        'text-(--ui-text-tertiary) hover:bg-(--chrome-action-hover) hover:text-foreground',
      ),
      onClick: () => {
        haptic('tap')
        host.notify({ kind: 'info', message: t('chipToast') })
      },
      children: 'RoofTop Lab :18765',
    }),
  })
}

export default {
  id: ID,
  name: 'RoofTop Lab',
  register(ctx) {
    ctx.i18n.register({
      en: {
        tabOverview: '总览',
        tabStrategy: '回测',
        tabGraphs: '事件预测',
        tabReports: '财经资料库',
        tabSearch: '查找',
        tabRunning: '运行中',
        tabSettings: '插件设置',
        statusReady: '● :18765 已就绪',
        statusWaiting: '○ :18765 待唤醒',
        reloadTip: '刷新 RoofTop Lab 视图',
        offlineTitle: 'RoofTop Lab 本地投研服务 (:18765) 待启动',
        offlineHint: '在对话中调用任意 mcp_rooftop_lab_* 工具将自动拉起 Python Sidecar，或点击下方重试连接。',
        retryBtn: '重试连接 :18765',
        chipTip: 'RoofTop Lab 四视图投研工作台 (:18765)',
        chipToast: 'RoofTop Lab 已就绪：可在右侧 RoofTop Lab 面板切换总览 / 回测 / 事件预测 / 财经资料库。',
      },
      zh: {
        tabOverview: '总览',
        tabStrategy: '回测',
        tabGraphs: '事件预测',
        tabReports: '财经资料库',
        tabSearch: '查找',
        tabRunning: '运行中',
        tabSettings: '插件设置',
        statusReady: '● :18765 已就绪',
        statusWaiting: '○ :18765 待唤醒',
        reloadTip: '刷新 RoofTop Lab 视图',
        offlineTitle: 'RoofTop Lab 本地投研服务 (:18765) 待启动',
        offlineHint: '在对话中调用任意 mcp_rooftop_lab_* 工具将自动拉起 Python Sidecar，或点击下方重试连接。',
        retryBtn: '重试连接 :18765',
        chipTip: 'RoofTop Lab 四视图投研工作台 (:18765)',
        chipToast: 'RoofTop Lab 已就绪：可在右侧 RoofTop Lab 面板切换总览 / 回测 / 事件预测 / 财经资料库。',
      },
    })

    ctx.register({
      id: 'pane',
      area: 'panes',
      title: 'RoofTop Lab',
      data: { placement: 'right', width: '560px' },
      render: () => jsx(RoofTopLabPane, {}),
    })

    ctx.register({
      id: 'chip',
      area: 'statusBar.right',
      order: 130,
      render: () => jsx(RoofTopLabChip, {}),
    })
  },
}
