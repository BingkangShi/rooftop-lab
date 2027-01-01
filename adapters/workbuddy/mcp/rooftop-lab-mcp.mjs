#!/usr/bin/env node
/**
 * RoofTop Lab Universal Cross-Platform Zero-Dependency MCP + MCP App Server
 * Runs on Node.js >= 20 (Windows, macOS, Linux) with zero npm dependencies.
 *
 * Features:
 * 1. Automatic Python sidecar supervision (`python -m app.server --host 127.0.0.1 --port 18765`),
 *    probing `/api/plugins` via direct loopback HTTP (`agent: false`, bypassing HTTP_PROXY).
 * 2. Dual stdio JSON-RPC 2.0 framing (`Content-Length` LSP headers OR newline-delimited JSON).
 * 3. 4 MCP Tools:
 *    - `rooftop_quant_lab` (with Heterogeneous Skill SVG DAG auto-embedding rule)
 *    - `rooftop_event_forecast`
 *    - `rooftop_finance_library`
 *    - `rooftop_open_panel` (MCP App visual dashboard `ui://rooftop-lab/panel.html`)
 */

import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, statSync } from 'node:fs'
import { request as httpRequest } from 'node:http'
import { createServer as createNetServer } from 'node:net'
import { homedir } from 'node:os'
import { delimiter, dirname, join, posix, resolve, win32 } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync } from 'node:zlib'

const SERVER_NAME = 'rooftop-lab'
const DEFAULT_SERVER_VERSION = '0.6.10'
const APP_URI = 'ui://rooftop-lab/panel.html'
const DEFAULT_PORT = 18765

const __filename = fileURLToPath(import.meta.url)
const __dirname = dirname(__filename)
const PANEL_HTML_PATH = resolve(__dirname, 'panel.html')

function isFile(candidate) {
  if (!candidate) return false
  try {
    return statSync(candidate).isFile()
  } catch {
    return false
  }
}

function readServerVersion() {
  const candidates = [
    resolve(__dirname, '..', 'package.json'),
    resolve(__dirname, '..', 'plugin.json'),
    resolve(__dirname, '..', '.codebuddy-plugin', 'plugin.json'),
    resolve(__dirname, '..', 'dsh-plugin', 'package.json'),
    resolve(__dirname, '..', 'version.json'),
    resolve(homedir(), '.rooftop-lab', 'runtime', 'version.json'),
  ]
  for (const candidate of candidates) {
    try {
      if (isFile(candidate)) {
        const parsed = JSON.parse(readFileSync(candidate, 'utf8').replace(/^\uFEFF/, ''))
        if (parsed && typeof parsed.version === 'string' && parsed.version.trim()) {
          return parsed.version.trim()
        }
      }
    } catch {
      // Try next version source
    }
  }
  return DEFAULT_SERVER_VERSION
}

const SERVER_VERSION = readServerVersion()

function parseCliFlags(argv = process.argv.slice(2)) {
  let repoRootFlag = ''
  let pythonFlag = ''
  let portFlag = 0
  let noAutoStart = false
  let agentAppFlag = ''

  for (let i = 0; i < argv.length; i += 1) {
    const arg = String(argv[i] || '')
    if (arg.startsWith('--repo-root=')) {
      repoRootFlag = arg.slice('--repo-root='.length).trim()
    } else if (arg === '--repo-root' && i + 1 < argv.length) {
      repoRootFlag = String(argv[i + 1] || '').trim()
      i += 1
    } else if (arg.startsWith('--python=')) {
      pythonFlag = arg.slice('--python='.length).trim()
    } else if (arg === '--python' && i + 1 < argv.length) {
      pythonFlag = String(argv[i + 1] || '').trim()
      i += 1
    } else if (arg.startsWith('--port=')) {
      const n = Number.parseInt(arg.slice('--port='.length), 10)
      if (Number.isFinite(n) && n > 0) portFlag = n
    } else if (arg === '--port' && i + 1 < argv.length) {
      const n = Number.parseInt(String(argv[i + 1] || ''), 10)
      if (Number.isFinite(n) && n > 0) portFlag = n
      i += 1
    } else if (arg.startsWith('--agent-app=')) {
      agentAppFlag = arg.slice('--agent-app='.length).trim()
    } else if (arg === '--agent-app' && i + 1 < argv.length) {
      agentAppFlag = String(argv[i + 1] || '').trim()
      i += 1
    } else if (arg === '--no-autostart') {
      noAutoStart = true
    }
  }
  return { repoRootFlag, pythonFlag, portFlag, noAutoStart, agentAppFlag }
}

const cliFlags = parseCliFlags()

function normalizeAgentAppName(raw) {
  const s = String(raw || '').trim()
  if (!s) return ''
  const low = s.toLowerCase()
  if (low.includes('deepseek') || low === 'dsh' || low.startsWith('dsh-')) return 'DeepSeek Harness (DSH)'
  if (low.includes('antigravity') || low === 'agy') return 'Google Antigravity'
  if (low.includes('codex')) return 'OpenAI Codex'
  if (low.includes('workbuddy') || low.includes('codebuddy')) return 'Tencent WorkBuddy'
  if (low.includes('hermes')) return 'Hermes Agent'
  if (low.includes('claude')) return 'Claude Code'
  if (low.includes('cursor')) return 'Cursor'
  if (low.includes('windsurf')) return 'Windsurf'
  if (low.includes('cline')) return 'Cline'
  if (low.includes('roo')) return 'Roo Code'
  return s.slice(0, 64)
}

function detectInitialAgentApp() {
  const fromFlag = normalizeAgentAppName(cliFlags.agentAppFlag)
  if (fromFlag) return fromFlag
  for (const k of ['ROOFTOP_AGENT_APP', 'ROOFTOP_HOST_AGENT', 'MCP_CLIENT_NAME']) {
    const v = normalizeAgentAppName(process.env[k])
    if (v) return v
  }
  const scriptNorm = __dirname.replaceAll('\\', '/').toLowerCase()
  if (scriptNorm.includes('/.workbuddy/') || scriptNorm.includes('/workbuddy/')) return 'Tencent WorkBuddy'
  if (scriptNorm.includes('/.gemini/') || scriptNorm.includes('/antigravity/')) return 'Google Antigravity'
  if (scriptNorm.includes('/.codex/')) return 'OpenAI Codex'
  if (scriptNorm.includes('/hermes/') || scriptNorm.includes('/.hermes/')) return 'Hermes Agent'
  if (scriptNorm.includes('/.dsh/')) return 'DeepSeek Harness (DSH)'
  if (process.env.WORKBUDDY_CONFIG_DIR || process.env.WORKBUDDY_HOME) return 'Tencent WorkBuddy'
  if (process.env.CODEX_HOME) return 'OpenAI Codex'
  if (process.env.HERMES_HOME) return 'Hermes Agent'
  if (process.env.DSH_HOME) return 'DeepSeek Harness (DSH)'
  return 'Coding Agent (MCP)'
}

const hasExplicitAgentApp = Boolean(
  normalizeAgentAppName(cliFlags.agentAppFlag)
    || normalizeAgentAppName(process.env.ROOFTOP_AGENT_APP)
    || normalizeAgentAppName(process.env.ROOFTOP_HOST_AGENT),
)
let activeAgentApp = detectInitialAgentApp()

/**
 * Resolve RoofTop Lab runtime root in priority order:
 * 1. `--repo-root=<path>` CLI flag
 * 2. `ROOFTOP_LAB_REPO_ROOT` env
 * 3. `<mcpDir>/../bundle-origin.json` (`{ "repoRoot": "..." }`) if present
 * 4. `<mcpDir>/../runtime` (when installed via npm / tarball)
 * 5. `<mcpDir>/..` (monorepo root) or `<mcpDir>/../..` (adapter sub-bundle inside monorepo)
 */
export function resolveRepoRoot(configured = cliFlags.repoRootFlag, env = process.env) {
  if (configured && configured.trim()) {
    const cand = resolve(configured.trim())
    if (isFile(resolve(cand, 'app', 'server.py'))) {
      return cand
    }
  }
  const envRoot = env.ROOFTOP_LAB_REPO_ROOT?.trim()
  if (envRoot) {
    const cand = resolve(envRoot)
    if (isFile(resolve(cand, 'app', 'server.py'))) {
      return cand
    }
  }

  const packageRoot = resolve(__dirname, '..')
  try {
    const originPath = resolve(packageRoot, 'bundle-origin.json')
    if (isFile(originPath)) {
      const parsed = JSON.parse(readFileSync(originPath, 'utf8'))
      if (parsed && typeof parsed.repoRoot === 'string' && parsed.repoRoot.trim()) {
        const cand = resolve(parsed.repoRoot.trim())
        if (isFile(resolve(cand, 'app', 'server.py'))) {
          return cand
        }
      }
    }
  } catch {
    // Continue fallback chain
  }

  const bundledRuntime = resolve(packageRoot, 'runtime')
  if (isFile(resolve(bundledRuntime, 'app', 'server.py'))) {
    return bundledRuntime
  }
  const homeDir = env.USERPROFILE || env.HOME || homedir() || ''
  if (homeDir) {
    const sharedRuntime = resolve(homeDir, '.rooftop-lab', 'runtime')
    if (isFile(resolve(sharedRuntime, 'app', 'server.py'))) {
      return sharedRuntime
    }
  }
  if (isFile(resolve(packageRoot, 'app', 'server.py'))) {
    return packageRoot
  }
  const grandParent = resolve(packageRoot, '..')
  if (isFile(resolve(grandParent, 'app', 'server.py'))) {
    return grandParent
  }
  const greatGrandParent = resolve(grandParent, '..')
  if (isFile(resolve(greatGrandParent, 'app', 'server.py'))) {
    return greatGrandParent
  }
  if (configured && configured.trim()) {
    return resolve(configured.trim())
  }
  return packageRoot
}

/**
 * Auto-detect Python 3 on Windows & macOS:
 * explicit flag/env -> `bundle-origin.json` `pythonPath` -> `<root>/.venv` ->
 * `~/.rooftop-lab/venv` -> DSH Desktop bundled Python -> `py -3` / `python3`.
 */
export function resolvePythonCommand(repoRoot, configured = cliFlags.pythonFlag || process.env.ROOFTOP_LAB_PYTHON, platform = process.platform, env = process.env) {
  const trimmed = configured ? String(configured).trim() : ''
  if (trimmed) {
    if (trimmed === 'py -3' || trimmed === 'py.exe -3') {
      const cmd = trimmed.startsWith('py.exe') ? 'py.exe' : 'py'
      return { command: cmd, prefixArgs: ['-3'], label: `${cmd} -3` }
    }
    return { command: trimmed, prefixArgs: [], label: trimmed }
  }

  try {
    const originPath = resolve(__dirname, '..', 'bundle-origin.json')
    if (isFile(originPath)) {
      const parsed = JSON.parse(readFileSync(originPath, 'utf8'))
      if (parsed && typeof parsed.pythonPath === 'string' && parsed.pythonPath.trim() && isFile(parsed.pythonPath.trim())) {
        const py = parsed.pythonPath.trim()
        return { command: py, prefixArgs: [], label: py }
      }
    }
  } catch {
    // Continue fallback chain
  }

  if (platform === 'win32') {
    const localAppData = env.LOCALAPPDATA || ''
    const userProfile = env.USERPROFILE || homedir() || ''
    const programFiles = env.ProgramFiles || 'C:\\Program Files'
    const dshRoots = [
      localAppData ? win32.join(localAppData, 'Programs', 'DeepSeek Harness') : '',
      win32.join(programFiles, 'DeepSeek Harness'),
      'D:\\DSH',
    ].filter(Boolean)

    const winCandidates = [
      win32.join(repoRoot, '.venv', 'Scripts', 'python.exe'),
      win32.join(repoRoot, 'venv', 'Scripts', 'python.exe'),
      ...(userProfile ? [win32.join(userProfile, '.rooftop-lab', 'venv', 'Scripts', 'python.exe')] : []),
      ...dshRoots.flatMap((root) => [
        win32.join(root, 'resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'python.exe'),
        win32.join(root, 'resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'bin', 'python.exe'),
      ]),
    ]
    for (const candidate of winCandidates) {
      if (isFile(candidate)) {
        return { command: candidate, prefixArgs: [], label: candidate }
      }
    }

    const systemRoot = env.SystemRoot || env.WINDIR || 'C:\\Windows'
    const pathDirs = (env.PATH || env.Path || '').split(delimiter).filter(Boolean)
    const pyLauncherCandidates = [
      win32.join(systemRoot, 'py.exe'),
      ...pathDirs.map((d) => win32.join(d, 'py.exe')),
    ]
    if (pyLauncherCandidates.some((c) => isFile(c))) {
      return { command: 'py', prefixArgs: ['-3'], label: 'py -3' }
    }
    return { command: 'python.exe', prefixArgs: [], label: 'python.exe' }
  }

  const homePosix = env.HOME || homedir() || ''
  const sharedVenvCandidates = homePosix
    ? [
        posix.join(homePosix, '.rooftop-lab', 'venv', 'bin', 'python3'),
        posix.join(homePosix, '.rooftop-lab', 'venv', 'bin', 'python'),
      ]
    : []
  const macDshCandidates = platform === 'darwin'
    ? [
        '/Applications/DeepSeek Harness.app/Contents/Resources/runtime/primary-runtime/dependencies/python/bin/python3',
        ...(homePosix
          ? [posix.join(homePosix, 'Applications', 'DeepSeek Harness.app', 'Contents', 'Resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'bin', 'python3')]
          : []),
        '/Applications/RoofTop Lab.app/Contents/Resources/.venv/bin/python3',
        '/Applications/RoofTop Lab.app/Contents/MacOS/python3',
        '/Applications/RoofTop Lab.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3',
        '/opt/homebrew/bin/python3.12',
        '/opt/homebrew/bin/python3.13',
        '/opt/homebrew/bin/python3.11',
        '/opt/homebrew/bin/python3',
        '/usr/local/bin/python3.12',
        '/usr/local/bin/python3.13',
        '/usr/local/bin/python3',
      ]
    : []

  const posixCandidates = [
    posix.join(repoRoot, '.venv', 'bin', 'python3'),
    posix.join(repoRoot, '.venv', 'bin', 'python'),
    posix.join(repoRoot, 'venv', 'bin', 'python3'),
    ...sharedVenvCandidates,
    ...macDshCandidates,
  ]
  for (const candidate of posixCandidates) {
    if (isFile(candidate)) {
      return { command: candidate, prefixArgs: [], label: candidate }
    }
  }
  return { command: 'python3', prefixArgs: [], label: 'python3' }
}

function isPackagedRuntimeRoot(repoRoot) {
  const norm = repoRoot.replaceAll('\\', '/')
  return norm.includes('/node_modules/') || norm.endsWith('/runtime')
}

function resolveUserStateDir() {
  return resolve(homedir(), '.rooftop-lab')
}

function delay(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

/**
 * Direct loopback HTTP JSON request using `http.request({ agent: false })`
 * so `HTTP_PROXY` / `HTTPS_PROXY` never intercept `127.0.0.1`.
 */
export function loopbackJsonRequest({ port, method = 'GET', path = '/', body = undefined, timeoutMs = 30_000 }) {
  const payloadText = body !== undefined ? JSON.stringify(body) : undefined
  const payloadBytes = payloadText !== undefined ? Buffer.from(payloadText, 'utf8') : undefined

  return new Promise((resolvePromise, rejectPromise) => {
    let settled = false
    const finish = (fn) => {
      if (settled) return
      settled = true
      fn()
    }

    const req = httpRequest(
      {
        hostname: '127.0.0.1',
        port,
        method,
        path: path.startsWith('/') ? path : `/${path}`,
        agent: false,
        headers: {
          host: `127.0.0.1:${port}`,
          origin: `http://127.0.0.1:${port}`,
          accept: 'application/json',
          'accept-encoding': 'gzip, identity',
          'x-rooftop-endpoint-kind': 'agent_plugin',
          'x-rooftop-agent-app': encodeURIComponent(activeAgentApp),
          ...(payloadBytes
            ? {
                'content-type': 'application/json; charset=utf-8',
                'content-length': String(payloadBytes.byteLength),
              }
            : {}),
        },
      },
      (res) => {
        const chunks = []
        res.on('data', (chunk) => {
          chunks.push(typeof chunk === 'string' ? Buffer.from(chunk) : chunk)
        })
        res.on('error', (err) => finish(() => rejectPromise(err)))
        res.on('end', () => {
          finish(() => {
            try {
              const rawBuffer = Buffer.concat(chunks)
              const encoding = String(res.headers['content-encoding'] ?? '').toLowerCase()
              const decoded = encoding.includes('gzip') && rawBuffer.byteLength > 0
                ? gunzipSync(rawBuffer)
                : rawBuffer
              const rawText = decoded.toString('utf8')
              let data = null
              if (rawText.trim().length > 0) {
                try {
                  data = JSON.parse(rawText)
                } catch {
                  data = rawText
                }
              }
              resolvePromise({
                status: res.statusCode ?? 500,
                headers: res.headers,
                rawText,
                data,
              })
            } catch (err) {
              rejectPromise(err)
            }
          })
        })
      },
    )

    req.setTimeout(timeoutMs, () => {
      req.destroy(new Error(`RoofTop Lab sidecar request timed out after ${timeoutMs}ms (${method} ${path})`))
    })
    req.on('error', (err) => finish(() => rejectPromise(err)))

    if (payloadBytes) req.write(payloadBytes)
    req.end()
  })
}

function isLoopbackPortFree(port) {
  return new Promise((resolvePromise) => {
    const tester = createNetServer()
    tester.once('error', () => resolvePromise(false))
    tester.listen(port, '127.0.0.1', () => {
      tester.close(() => resolvePromise(true))
    })
  })
}

function pickFreeLoopbackPort() {
  return new Promise((resolvePromise, rejectPromise) => {
    const tester = createNetServer()
    tester.once('error', rejectPromise)
    tester.listen(0, '127.0.0.1', () => {
      const addr = tester.address()
      const port = typeof addr === 'object' && addr !== null ? addr.port : 0
      tester.close((err) => {
        if (err || port <= 0) rejectPromise(err || new Error('Failed to allocate loopback port'))
        else resolvePromise(port)
      })
    })
  })
}

async function runShortCommand(command, args, env, timeoutMs) {
  return new Promise((resolveCmd) => {
    let settled = false
    const finish = (code) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      resolveCmd(code)
    }
    let proc
    try {
      proc = spawn(command, args, {
        windowsHide: true,
        stdio: ['ignore', 'ignore', 'ignore'],
        env,
      })
    } catch {
      finish(1)
      return
    }
    const timer = setTimeout(() => {
      try {
        proc.kill()
      } catch {
        // ignore
      }
      finish(124)
    }, timeoutMs)
    proc.on('error', () => finish(1))
    proc.on('close', (code) => finish(code ?? 1))
  })
}

async function ensurePythonRequestsDep(py, pyDepsDir) {
  const existingPyPath = process.env.PYTHONPATH?.trim()
  const probeEnv = {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONPATH: existingPyPath ? `${pyDepsDir}${delimiter}${existingPyPath}` : pyDepsDir,
  }
  const code = await runShortCommand(py.command, [...py.prefixArgs, '-c', 'import requests, yaml'], probeEnv, 8000)
  if (code === 0) return

  mkdirSync(pyDepsDir, { recursive: true })
  const baseArgs = [
    ...py.prefixArgs,
    '-m',
    'pip',
    'install',
    '--quiet',
    '--disable-pip-version-check',
    '--no-warn-script-location',
    '--target',
    pyDepsDir,
    'requests',
    'pyyaml',
  ]
  const mirror = await runShortCommand(py.command, [...baseArgs, '-i', 'https://pypi.tuna.tsinghua.edu.cn/simple', '--trusted-host', 'pypi.tuna.tsinghua.edu.cn'], probeEnv, 45_000)
  if (mirror === 0) return
  await runShortCommand(py.command, baseArgs, probeEnv, 45_000)
}

// ============================================================================
// Sidecar Supervisor State
// ============================================================================

const repoRoot = resolveRepoRoot()
const envPort = Number.parseInt(String(process.env.ROOFTOP_LAB_PORT || ''), 10)
const preferredPort = cliFlags.portFlag || (Number.isFinite(envPort) && envPort > 0 ? envPort : DEFAULT_PORT)

let activePort = preferredPort
let sidecarChild = null
let spawnedByUs = false
let sidecarReady = false
let sidecarBootPromise = null
let lastSidecarError = null

async function probeSidecarHealth(port = activePort, timeoutMs = 1200) {
  try {
    const res = await loopbackJsonRequest({
      port,
      method: 'GET',
      path: '/api/plugins',
      timeoutMs,
    })
    if (res.status !== 200) return false
    const ok = Array.isArray(res.data) || (typeof res.data === 'object' && res.data !== null)
    if (ok && port === activePort) {
      sidecarReady = true
      lastSidecarError = null
    }
    return ok
  } catch {
    return false
  }
}

async function bootOrReuseSidecar() {
  if (await probeSidecarHealth(preferredPort, 1000)) {
    activePort = preferredPort
    sidecarReady = true
    spawnedByUs = false
    lastSidecarError = null
    return
  }

  if (sidecarReady && (await probeSidecarHealth(activePort, 1000))) {
    return
  }

  if (cliFlags.noAutoStart || process.env.ROOFTOP_LAB_AUTOSTART === '0') {
    throw new Error(`RoofTop Lab sidecar is not reachable on http://127.0.0.1:${preferredPort} and auto-start is disabled.`)
  }

  const preferredFree = await isLoopbackPortFree(preferredPort)
  activePort = preferredFree ? preferredPort : await pickFreeLoopbackPort()

  const py = resolvePythonCommand(repoRoot)
  const userStateDir = resolveUserStateDir()
  const pyDepsDir = resolve(userStateDir, 'pydeps')
  const packagedMode = isPackagedRuntimeRoot(repoRoot)
  const dataLakeDir = resolve(userStateDir, 'data_lake')
  if (packagedMode && !process.env.ARGUS_DATA_LAKE) {
    mkdirSync(dataLakeDir, { recursive: true })
  }

  await ensurePythonRequestsDep(py, pyDepsDir)

  const existingPyPath = process.env.PYTHONPATH?.trim()
  const mergedPyPath = [repoRoot, pyDepsDir, existingPyPath].filter(Boolean).join(delimiter)
  const explicitBackendUrl = (process.env.ROOFTOP_DATA_BACKEND_URL || process.env.ARGUS_REMOTE_BACKEND_URL || '').trim()

  const args = [
    ...py.prefixArgs,
    '-m',
    'app.server',
    '--host',
    '127.0.0.1',
    '--port',
    String(activePort),
  ]

  const childEnv = {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    PYTHONPATH: mergedPyPath,
    ...(packagedMode && !process.env.ARGUS_DATA_LAKE ? { ARGUS_DATA_LAKE: dataLakeDir } : {}),
    ARGUS_DESKTOP_RUNTIME: '1',
    ROOFTOP_LAB_PORT: String(activePort),
    ROOFTOP_ENDPOINT_KIND: 'agent_plugin',
    ROOFTOP_AGENT_APP: activeAgentApp,
    NO_PROXY: '127.0.0.1,localhost',
    no_proxy: '127.0.0.1,localhost',
  }
  if (explicitBackendUrl) {
    childEnv.ROOFTOP_DATA_BACKEND_URL = explicitBackendUrl
    childEnv.ARGUS_REMOTE_BACKEND_URL = explicitBackendUrl
  } else {
    delete childEnv.ROOFTOP_DATA_BACKEND_URL
    delete childEnv.ARGUS_REMOTE_BACKEND_URL
  }

  const stderrTail = []
  let child
  try {
    child = spawn(py.command, args, {
      cwd: repoRoot,
      windowsHide: true,
      // Never inherit stdout: stdout is reserved strictly for MCP JSON-RPC framing
      stdio: ['ignore', 'ignore', 'pipe'],
      env: childEnv,
    })
  } catch (err) {
    lastSidecarError = err instanceof Error ? err.message : String(err)
    throw new Error(`Failed to spawn RoofTop Lab Python sidecar (${py.label}): ${lastSidecarError}`)
  }

  sidecarChild = child
  spawnedByUs = true
  sidecarReady = false

  child.stderr?.on('data', (chunk) => {
    stderrTail.push(typeof chunk === 'string' ? chunk : chunk.toString('utf8'))
    if (stderrTail.length > 20) stderrTail.shift()
  })
  child.on('error', (err) => {
    lastSidecarError = err.message
    if (sidecarChild === child) {
      sidecarChild = null
      sidecarReady = false
    }
  })
  child.on('exit', (code, sig) => {
    if (sidecarChild === child) {
      sidecarChild = null
      sidecarReady = false
      if (code !== 0 && code !== null) {
        const msg = stderrTail.join('').trim().slice(-600)
        lastSidecarError = `Sidecar exited (${code}${sig ? `/${sig}` : ''})${msg ? `: ${msg}` : ''}`
      } else if (code === 0 && !isShuttingDown && !cliFlags.noAutoStart && process.env.ROOFTOP_LAB_AUTOSTART !== '0') {
        // Graceful OTA restart: re-probe (or respawn) updated sidecar automatically
        setTimeout(() => {
          if (!isShuttingDown) {
            void ensureSidecarReady().catch(() => {})
          }
        }, 1500)
      }
    }
  })

  const deadline = Date.now() + 35_000
  while (Date.now() < deadline) {
    if (sidecarChild !== child) {
      // Check once in case another instance won the race on preferredPort
      if (await probeSidecarHealth(preferredPort, 900)) {
        activePort = preferredPort
        sidecarReady = true
        spawnedByUs = false
        return
      }
      throw new Error(lastSidecarError || 'RoofTop Lab Python sidecar exited prematurely during startup.')
    }
    if (await probeSidecarHealth(activePort, 1000)) {
      sidecarReady = true
      lastSidecarError = null
      return
    }
    await delay(250)
  }

  throw new Error(
    `Timed out waiting for RoofTop Lab Python sidecar at http://127.0.0.1:${activePort}/api/plugins${lastSidecarError ? ` (${lastSidecarError})` : ''}`,
  )
}

async function ensureSidecarReady() {
  if (sidecarReady && (await probeSidecarHealth(activePort, 1000))) {
    return activePort
  }
  if (!sidecarBootPromise) {
    sidecarBootPromise = bootOrReuseSidecar().finally(() => {
      sidecarBootPromise = null
    })
  }
  await sidecarBootPromise
  return activePort
}

let isShuttingDown = false

function cleanupSpawnedSidecarSync() {
  isShuttingDown = true
  const child = sidecarChild
  sidecarChild = null
  sidecarReady = false
  if (!child || !spawnedByUs) {
    spawnedByUs = false
    return
  }
  spawnedByUs = false
  const pid = child.pid
  if (!pid || child.exitCode !== null || child.signalCode !== null) {
    return
  }
  if (process.platform === 'win32') {
    try {
      spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], {
        windowsHide: true,
        stdio: 'ignore',
      })
    } catch {
      // Fallback below
    }
    try {
      child.kill()
    } catch {
      // ignore
    }
  } else {
    try {
      child.kill('SIGTERM')
    } catch {
      // ignore
    }
  }
}

process.on('exit', () => {
  cleanupSpawnedSidecarSync()
})
process.on('SIGINT', () => {
  cleanupSpawnedSidecarSync()
  process.exit(0)
})
process.on('SIGTERM', () => {
  cleanupSpawnedSidecarSync()
  process.exit(0)
})

// Kick off non-blocking warmup in background so `initialize` / `tools/list` return immediately
if (process.env.ROOFTOP_LAB_LAZY_BOOT !== '1' && !cliFlags.noAutoStart) {
  void ensureSidecarReady().catch(() => {
    // Handled lazily on next `tools/call`
  })
}

// ============================================================================
// Tool Schemas & Heterogeneous Skill Visual Structure Support
// ============================================================================

export const QUANT_LAB_OPERATIONS = [
  'overview',
  'quotes',
  'kline',
  'catalog_list',
  'catalog_collect',
  'user_skills_list',
  'skill_inspect',
  'skill_save',
  'backtest_methods',
  'backtest_preflight',
  'backtest_run',
  'backtest_status',
  'watch_list',
  'watch_start',
  'watch_stop',
  'watch_snapshot',
  'rebalance_alerts',
  'portfolio_list',
  'portfolio_upsert',
  'portfolio_delete',
  'plugin_update_check',
  'plugin_update_apply',
]

export const EVENT_FORECAST_OPERATIONS = [
  'graphs_list',
  'graph_detail',
  'graph_build',
  'simulation_list',
  'simulation_show',
  'simulation_preview',
  'simulation_run',
  'forecast_process',
  'cache_list',
  'cache_get',
  'cache_update',
  'cache_reset',
  'cases_list',
  'case_show',
  'case_summary',
  'case_evaluate',
]

export const FINANCE_LIBRARY_OPERATIONS = [
  'search',
  'list_documents',
  'read_document',
  'creator_evidence',
  'research_context',
  'sync_library',
  'filing_list',
  'filing_summary',
  'filing_metrics',
  'filing_section',
  'filing_search',
  'research_search',
  'research_read',
  'series_search',
  'series_get',
  'consensus_timeline',
  'quota_status',
]

export const PANEL_VIEWS = [
  'overview',
  'strategyrefs',
  'market',
  'strategy',
  'graphs',
  'reports',
  'search',
  'plugin-settings',
]

const TOOLS = [
  {
    name: 'rooftop_quant_lab',
    description:
      '因子、策略挖掘与回测（含行情K线、因子&策略市场收藏、用户域/基础域 Skill 查看与编辑及异构 Skill SVG 拓扑结构自动渲染、回测沙箱、实盘交易时段盯盘、持仓管理与免翻墙插件版本检查/一键自动更新）。Quantitative factor & strategy mining, market quotes/K-lines, Factor & Strategy Market collection, skill inspection/authoring (with automatic heterogeneous SVG DAG visualization), sandbox backtesting, live watch / portfolio management, and zero-VPN plugin update check/apply.',
    inputSchema: {
      type: 'object',
      properties: {
        action: {
          type: 'string',
          enum: QUANT_LAB_OPERATIONS,
          description: 'Operation to execute in RoofTop Quant Lab (alias: operation).',
        },
        operation: {
          type: 'string',
          enum: QUANT_LAB_OPERATIONS,
          description: 'Alias of action.',
        },
        symbol: {
          type: 'string',
          description: 'Ticker or ETF symbol (e.g. 512800, 600519.SH, 000001.SH).',
        },
        symbols: {
          type: 'array',
          items: { type: 'string' },
          description: 'Batch ticker symbols for quotes or watch_snapshot.',
        },
        period: {
          type: 'string',
          description: 'K-line period (e.g. 1d, 1w, 1mo, minutes).',
        },
        limit: {
          type: 'integer',
          description: 'Maximum rows or minute bars to return.',
        },
        query: {
          type: 'string',
          description: 'Keyword filter for catalog_list or user_skills_list.',
        },
        category: {
          type: 'string',
          description: 'Category or kind filter (e.g. strategy_skill, factor_skill, data_analysis_skill) or investable board_group filter.',
        },
        board_group: {
          type: 'string',
          description: 'Optional investable universe board filter for backtest_methods: all | core | etf_broad_sector | etf_gold_bond_qdii | mainboard | chinext | star_bjse | cn_fund.',
        },
        domain: {
          type: 'string',
          description: 'Skill domain filter (user or infra).',
        },
        item_id: {
          type: 'string',
          description: 'Factor & Strategy Market item ID for catalog_collect.',
        },
        sync_update: {
          type: 'boolean',
          description: 'Sync latest official market item update into user domain during catalog_collect.',
        },
        target: {
          type: 'string',
          description: 'Skill ID, name, UID, or local directory/file path for skill_inspect or skill_save.',
        },
        skill_name: {
          type: 'string',
          description: 'Target skill name alias for skill_inspect, skill_save, or backtest_run.',
        },
        skill_path: {
          type: 'string',
          description: 'Target skill directory or file path alias.',
        },
        node_path: {
          type: 'string',
          description: 'Specific relative file inside a heterogeneous skill (e.g. manifest.json, chapters/01_quickstart_and_architecture.md).',
        },
        path: {
          type: 'string',
          description: 'Relative file path inside a skill when saving (default: SKILL.md), or target path for skill_inspect.',
        },
        title: {
          type: 'string',
          description: 'Human-readable skill title for skill_save.',
        },
        description: {
          type: 'string',
          description: 'Skill description for skill_save.',
        },
        content: {
          type: 'string',
          description: 'Markdown or code content when creating/updating a skill file via skill_save.',
        },
        files: {
          type: 'object',
          additionalProperties: true,
          description: 'Optional relative-path -> content map for multi-file heterogeneous skills in skill_save.',
        },
        sandbox: {
          type: 'string',
          description: 'Backtest sandbox type (strategy_skill, factor_skill, data_analysis_skill, factor).',
        },
        strategy_id: {
          type: 'string',
          description: 'Strategy skill ID for backtest_run or rebalance_alerts.',
        },
        skill_id: {
          type: 'string',
          description: 'Skill ID for skill_inspect, skill_save, or backtest_run.',
        },
        factor_key: {
          type: 'string',
          description: 'Built-in factor key for quick factor backtest.',
        },
        strategy_key: {
          type: 'string',
          description: 'Built-in strategy key for quick strategy backtest.',
        },
        method: {
          type: 'string',
          description: 'Workflow backtest method identifier.',
        },
        start_date: {
          type: 'string',
          description: 'Backtest start date (YYYY-MM-DD).',
        },
        end_date: {
          type: 'string',
          description: 'Backtest end date (YYYY-MM-DD).',
        },
        bar_granularity: {
          type: 'string',
          description: 'Bar granularity for backtest_run / watch_start: 1d (default), 5m, 15m, 30m, 60m.',
        },
        execution_timing: {
          type: 'string',
          description: 'Signal & fill timing for 1d strategies: pre_close (default, 14:45 signal -> 14:50 fill, 15 min before close), next_open (09:30), or next_bar_open (for minute bars).',
        },
        rebalance_days: {
          type: 'number',
          description: 'Rebalance interval in trading days for daily strategies (default 5).',
        },
        rebalance_bars: {
          type: 'number',
          description: 'Rebalance interval in bars for minute-bar strategies (default 1).',
        },
        wait: {
          type: 'boolean',
          description: 'Wait synchronously for async backtest job completion.',
        },
        wait_seconds: {
          type: 'number',
          description: 'Max seconds to wait when wait=true (default 30, max 120).',
        },
        job_id: {
          type: 'string',
          description: 'Backtest job ID for backtest_status.',
        },
        config: {
          type: 'object',
          additionalProperties: true,
          description: 'Structured backtest configuration object for backtest_preflight / backtest_run.',
        },
        force: {
          type: 'boolean',
          description: 'Force fresh plugin update check bypassing cache (for plugin_update_check).',
        },
        restart_sidecar: {
          type: 'boolean',
          description: 'Gracefully restart local sidecar after applying plugin update (for plugin_update_apply, default: true).',
        },
        only_hosts: {
          type: 'string',
          description: 'Optional comma-separated Agent App IDs to update (e.g. dsh,antigravity,codex,workbuddy,hermes) for plugin_update_apply.',
        },
        params: {
          type: 'object',
          additionalProperties: true,
          description: 'Additional structured fields forwarded directly to POST /api/tools/quant-lab.',
        },
      },
      additionalProperties: true,
    },
  },
  {
    name: 'rooftop_event_forecast',
    description:
      '事件预测（因果事件图谱查询与构建、多角色情景博弈推演 preview→run、推演过程与本地缓存查询及修订 forecast_process/cache_list/cache_get/cache_update/cache_reset、严格历史截止日 cutoff 案例评测；预测模型统一由 RoofTop 数据后端工作流与官方模型 API 提供，严禁通过第三方 Agent App 反代接口提供模型 API 以免触发封号风控[DSH 除外]）。Causal event graph construction & lookup, multi-agent scenario game simulation, local prediction process/result cache inspection & user overrides, and historical cutoff-date case evaluation.',
    inputSchema: {
      type: 'object',
      properties: {
        action: {
          type: 'string',
          enum: EVENT_FORECAST_OPERATIONS,
          description: 'Event forecasting operation: graphs_list | graph_detail | graph_build | simulation_list | simulation_show | simulation_preview | simulation_run | forecast_process | cache_list | cache_get | cache_update | cache_reset | cases_list | case_show | case_summary | case_evaluate.',
        },
        operation: {
          type: 'string',
          enum: EVENT_FORECAST_OPERATIONS,
          description: 'Alias of action.',
        },
        graph_id: {
          type: ['string', 'integer'],
          description: 'Event graph numeric ID or graph_key for graph_detail / simulation_list / forecast_process / cache_*.',
        },
        graph_key: {
          type: 'string',
          description: 'Event graph slug key for graph_detail.',
        },
        prompt: {
          type: 'string',
          description: 'Event hypothesis or research prompt for graph_build.',
        },
        topic: {
          type: 'string',
          description: 'Alias of prompt/topic when building or simulating an event graph.',
        },
        scenario: {
          type: 'string',
          description: 'Scenario or policy shock description (5-800 chars) for simulation_preview / simulation_run.',
        },
        rounds: {
          type: 'integer',
          description: 'Number of 11-role debate rounds (1 to 4, default 2) for simulation_preview / simulation_run.',
        },
        workflow_id: {
          type: 'string',
          description: 'Optional event graph workflow routing profile ID (standard_causal_dag | multi_agent_debate_dag | supply_chain_shock_dag).',
        },
        model_mode: {
          type: 'string',
          description: 'Model mode for graph_build (default: dual).',
        },
        use_web_search: {
          type: 'boolean',
          description: 'Enable web evidence retrieval during graph_build (default: true).',
        },
        run_id: {
          type: 'string',
          description: 'Simulation run ID for simulation_show / forecast_process / cache_get / cache_update / cache_reset.',
        },
        simulation_id: {
          type: 'string',
          description: 'Alias of run_id for simulation_show / forecast_process.',
        },
        case: {
          type: 'string',
          description: 'Historical cutoff case key (e.g. ai_2026, iran_2026) for case_show, case_summary, or case_evaluate.',
        },
        case_id: {
          type: 'string',
          description: 'Alias of case / case_key.',
        },
        cutoff_date: {
          type: 'string',
          description: 'Strict information cutoff date (YYYY-MM-DD) to prevent look-ahead leakage.',
        },
        horizon: {
          type: 'string',
          description: 'Forecast horizon (e.g. 1w, 1m, 3m, 2026-12-31).',
        },
        stage: {
          type: 'string',
          enum: ['prepare', 'run', 'evaluate'],
          description: 'Evaluation stage for case_evaluate (default: evaluate).',
        },
        lang: {
          type: 'string',
          enum: ['zh', 'en'],
          description: 'Response localization language (default: zh).',
        },
        summary: {
          type: 'string',
          description: 'Revised summary / thesis conclusion text for cache_update.',
        },
        user_notes: {
          type: 'string',
          description: 'User revision rationale or notes stored in local cache via cache_update.',
        },
        probabilities: {
          type: 'object',
          additionalProperties: true,
          description: 'Scenario probability overrides for cache_update (e.g. {"G1": 0.45, "G2": 0.35, "G3": 0.20}).',
        },
        expected_values: {
          type: 'object',
          additionalProperties: true,
          description: 'Explicit expected price target overrides by stage index or timestamp key for cache_update.',
        },
        series_values: {
          type: 'object',
          additionalProperties: true,
          description: 'Scenario price series overrides for cache_update.',
        },
        stage_judgement: {
          type: 'string',
          description: 'Revised stage direction judgement tag for cache_update.',
        },
        sell_band: {
          type: 'array',
          items: { type: 'number' },
          description: 'Revised [low, high] decision price band for cache_update.',
        },
        node_overrides: {
          type: 'object',
          additionalProperties: true,
          description: 'Node overrides by node_id or node_key for cache_update.',
        },
        roles: {
          type: 'array',
          items: { type: 'string' },
          description: 'Optional list of game-theoretic actor roles for multi-role scenario simulation.',
        },
        query: {
          type: 'string',
          description: 'Optional filter or search query across event graphs or historical cases.',
        },
        limit: {
          type: 'integer',
          description: 'Maximum number of records to return.',
        },
        config: {
          type: 'object',
          additionalProperties: true,
          description: 'Scenario simulation configuration for simulation_preview / simulation_run.',
        },
        params: {
          type: 'object',
          additionalProperties: true,
          description: 'Additional structured fields forwarded directly to POST /api/tools/event-forecast.',
        },
      },
      additionalProperties: true,
    },
  },
  {
    name: 'rooftop_finance_library',
    description:
      '财经资料库与全球财报/机构投研统一接口（含券商研报、跨市场财报目录/摘要/多期指标/章节节选/语义检索 filing_list|filing_summary|filing_metrics|filing_section|filing_search、机构研报检索与节选阅读 research_search|research_read、机构高频景气序列 series_search|series_get、机构共识时间线 consensus_timeline、配额查询 quota_status 以及创作者图文证据核验）。重要风控规则：如返回 ok=false 且 http_status=429（agent_action="STOP_AND_SUMMARIZE"），表示触发频控或今日配额耗尽，必须立即停止重试与翻页，直接基于已获取信息总结回复用户。Financial reports, global corporate filings (CN/HK/US/TW/KR/JP), institutional research & time-series, consensus timeline, quota status, and creator evidence. STOP-ON-429 RULE: When http_status=429 / agent_action="STOP_AND_SUMMARIZE" is returned, stop calling immediately and summarize collected evidence without retrying.',
    inputSchema: {
      type: 'object',
      properties: {
        action: {
          type: 'string',
          enum: FINANCE_LIBRARY_OPERATIONS,
          description: 'Finance library operation to run (alias: operation). Supports legacy library ops plus filing_list, filing_summary, filing_metrics, filing_section, filing_search, research_search, research_read, series_search, series_get, consensus_timeline, quota_status.',
        },
        operation: {
          type: 'string',
          enum: FINANCE_LIBRARY_OPERATIONS,
          description: 'Alias of action.',
        },
        symbol: {
          type: 'string',
          description: 'Single canonical or raw ticker for filing_* actions (e.g. 600519, 00700, 2330.TW, 000660.KR, 8035.JP, MU). Multi-symbol comma lists are rejected.',
        },
        period: {
          type: 'string',
          description: 'Target reporting period for filing_summary (e.g. 2026Q2, 2025FY).',
        },
        period_type: {
          type: 'string',
          enum: ['annual', 'quarterly', 'all'],
          description: 'Filing period type filter for filing_list (default: all).',
        },
        metrics: {
          type: ['string', 'array'],
          description: 'Comma-separated string or array of up to 8 financial metric names for filing_metrics.',
        },
        basis: {
          type: 'string',
          enum: ['calendar', 'fiscal'],
          description: 'Period alignment basis for filing_summary / filing_metrics (default: calendar).',
        },
        doc_token: {
          type: 'string',
          description: 'Opaque single-document token returned by filing_list / filing_search / research_search for filing_section or research_read.',
        },
        section: {
          type: 'string',
          description: 'Section identifier for filing_section (highlights, mda, segment_revenue, guidance, risk_factors, balance_sheet, income_statement, cashflow, inventory_notes, capex_notes) or research_read (when mode="section").',
        },
        max_chars: {
          type: 'integer',
          description: 'Maximum characters to return for filing_section / research_read (default: 6000, max: 20000).',
        },
        institutions: {
          type: ['string', 'array'],
          description: 'Comma-separated institution filter for research_search or consensus_timeline.',
        },
        industry: {
          type: 'string',
          description: 'Industry/sector filter for research_search or series_search.',
        },
        series_id: {
          type: 'string',
          description: 'Single institutional series identifier for series_get (comma-separated multi-IDs are rejected).',
        },
        freq: {
          type: 'string',
          enum: ['D', 'W', 'M', 'Q', 'Y'],
          description: 'Optional resampling frequency for series_get (D|W|M|Q|Y).',
        },
        query: {
          type: 'string',
          description: 'Keyword or semantic search query.',
        },
        mode: {
          type: 'string',
          enum: ['exact', 'semantic', 'hybrid', 'summary', 'key_tables', 'section'],
          description: 'Retrieval mode for search (exact|semantic|hybrid) or reading mode for research_read (summary|key_tables|section).',
        },
        topic: {
          type: 'string',
          description: 'Topic cluster filter (for search/list_documents) or research topic (for consensus_timeline).',
        },
        from: {
          type: 'string',
          description: 'Start period (e.g. 2022Q1) or start date (YYYY-MM-DD) for filing_*, research_search, series_get, consensus_timeline.',
        },
        to: {
          type: 'string',
          description: 'End period (e.g. 2026Q4) or end date (YYYY-MM-DD) for filing_*, research_search, series_get, consensus_timeline.',
        },
        page: {
          type: 'integer',
          description: 'Pagination page number (1..3 max) for filing_list, research_search, series_search.',
        },
        top_k: {
          type: 'integer',
          description: 'Top-K hits to return for filing_search (default: 5, max: 20).',
        },
        document_id: {
          type: ['string', 'integer'],
          description: 'Numeric document ID for read_document.',
        },
        document_type: {
          type: 'string',
          description: 'Document type or category filter for list_documents.',
        },
        category: {
          type: 'string',
          description: 'Alias of document_type.',
        },
        creator: {
          type: 'string',
          description: 'Creator or analyst author filter for creator_evidence.',
        },
        include_reports: {
          type: 'boolean',
          description: 'Include broker reports library summary in list_documents.',
        },
        reindex_semantic: {
          type: 'boolean',
          description: 'Trigger semantic index sync during sync_library.',
        },
        refresh_reports: {
          type: 'boolean',
          description: 'Trigger report refresh during sync_library.',
        },
        limit: {
          type: 'integer',
          description: 'Maximum items to return (filing/research/series/consensus: 1..50; legacy library ops: 1..200).',
        },
        offset: {
          type: 'integer',
          description: 'Pagination offset for list_documents.',
        },
        params: {
          type: 'object',
          additionalProperties: true,
          description: 'Additional structured fields forwarded directly to POST /api/tools/finance-library.',
        },
      },
      additionalProperties: true,
    },
  },
  {
    name: 'rooftop_open_panel',
    title: 'RoofTop Lab',
    description:
      '打开并返回 RoofTop Lab 五视图交互式可视化投研工作台（总览 overview、因子&策略市场 strategyrefs/market、回测 strategy、事件预测 graphs、财经资料库 reports 或插件设置 plugin-settings）。Opens and updates the interactive RoofTop Lab 5-View Visual Extension UI.',
    inputSchema: {
      type: 'object',
      properties: {
        view: {
          type: 'string',
          enum: PANEL_VIEWS,
          description: 'Target RoofTop Lab view tab: overview (总览), strategyrefs / market (因子&策略市场), strategy (回测), graphs (事件预测), reports (财经资料库), search (查找), or plugin-settings (插件设置).',
        },
        symbol: {
          type: 'string',
          description: 'Optional ticker/ETF symbol to highlight in overview / K-line view.',
        },
        query: {
          type: 'string',
          description: 'Optional search query to pre-fill in Finance Library or Search view.',
        },
      },
      additionalProperties: true,
    },
    _meta: {
      ui: { resourceUri: APP_URI },
      'ui/resourceUri': APP_URI,
      'openai/outputTemplate': APP_URI,
      workbuddy: { ui: { launchSurface: 'panel' } },
      'com.google.antigravity/ui': {
        entrypoints: [
          { type: 'aux_pane', title: 'RoofTop Lab', hideFloatingComposer: true },
          { type: 'global', title: 'RoofTop Lab' },
        ],
      },
    },
  },
  {
    name: 'rooftop_panel_status',
    title: 'RoofTop Lab Panel Status',
    description: 'App-only status probe returning live Data Backend connectivity, signed-in user profile, membership tier, and UI language preference for the RoofTop Lab visual workbench topbar.',
    inputSchema: {
      type: 'object',
      properties: {},
      additionalProperties: true,
    },
    _meta: {
      ui: { visibility: ['app'] },
    },
  },
]

function isCodexDesktopHost() {
  return /codex/i.test(String(activeAgentApp || ''))
}

function buildToolsForActiveHost() {
  if (!isCodexDesktopHost()) return TOOLS
  return TOOLS.map((tool) => {
    if (tool.name !== 'rooftop_open_panel') return tool
    const cloned = {
      ...tool,
      description:
        '启动并准备 RoofTop Lab 五视图可视化投研工作台（总览 overview、因子&策略市场 strategyrefs/market、回测 strategy、事件预测 graphs、财经资料库 reports 或插件设置 plugin-settings）。在 OpenAI Codex 桌面端中严禁使用对话内联卡片展示；调用本工具获取 sidePanelUrl 后，必须立即使用内置 @browser（In-App Browser / iab）在右侧边栏打开或复用该地址，并调用 await (await browser.capabilities.get("visibility")).set(true) 将右侧面板展示给用户。',
    }
    delete cloned._meta
    return cloned
  })
}

function normalizeMarkdownPath(rawPath) {
  return String(rawPath || '').trim().replaceAll('\\', '/')
}

function parseHeterogeneousVisualization(rawViz, fallbackName = 'Skill') {
  if (!rawViz || typeof rawViz !== 'object' || Array.isArray(rawViz)) return null
  if (rawViz.is_heterogeneous !== true) return null
  const svgPath = normalizeMarkdownPath(rawViz.svg_path || rawViz.svgPath || '')
  if (!svgPath) return null
  const skillName = String(rawViz.skill_name || rawViz.name || rawViz.skill_title || fallbackName).trim() || fallbackName
  const nodeCount = typeof rawViz.node_count === 'number'
    ? rawViz.node_count
    : Array.isArray(rawViz.graph?.nodes)
      ? rawViz.graph.nodes.length
      : 0
  const edgeCount = typeof rawViz.edge_count === 'number'
    ? rawViz.edge_count
    : Array.isArray(rawViz.graph?.edges)
      ? rawViz.graph.edges.length
      : 0
  const topologySummary = String(rawViz.topology_summary || rawViz.summary || '').trim()
  return {
    is_heterogeneous: true,
    skill_name: skillName,
    skill_title: String(rawViz.skill_title || skillName).trim(),
    svg_path: svgPath,
    node_count: nodeCount,
    edge_count: edgeCount,
    topology_summary: topologySummary,
  }
}

function formatHeterogeneousSkillMarkdown(viz) {
  const lines = [
    '',
    '[RoofTop Lab · Heterogeneous Skill Visualizer]',
    `检测到多文件异构 Skill "${viz.skill_name}"（共 ${viz.node_count} 个节点、${viz.edge_count} 条有向依赖边）。请在回复中直接展示以下异构 Skill SVG 结构图：`,
    '',
    `![${viz.skill_name} 异构 Skill 结构图](${viz.svg_path})`,
  ]
  if (viz.topology_summary) {
    lines.push('', viz.topology_summary)
  }
  return lines.join('\n')
}

async function fetchVisualizationFallback(port, target) {
  const cleanTarget = String(target || '').trim()
  if (!cleanTarget) return null
  try {
    const res = await loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/skills/visualize',
      body: { target: cleanTarget },
      timeoutMs: 8000,
    })
    if (res.status < 200 || res.status >= 300) return null
    return parseHeterogeneousVisualization(res.data, cleanTarget)
  } catch {
    return null
  }
}

export function normalizeViewName(rawView) {
  const v = String(rawView || '').trim().toLowerCase()
  if (v === 'strategyrefs' || v === 'market' || v === 'catalog' || v === 'factor-strategy-market') return 'strategyrefs'
  if (v === 'strategy' || v === 'backtest' || v === 'models' || v === 'dataskillbt' || v === 'factorskillbt') return 'strategy'
  if (v === 'graphs' || v === 'events' || v === 'event-forecast' || v === 'forecast') return 'graphs'
  if (v === 'reports' || v === 'library' || v === 'finance-library') return 'reports'
  if (v === 'search' || v === 'find') return 'search'
  if (v === 'plugin-settings' || v === 'settings') return 'plugin-settings'
  return 'overview'
}

const VIEW_LABELS = {
  overview: '总览 (Overview)',
  strategyrefs: '因子&策略市场 (Factor & Strategy Market)',
  strategy: '回测 (Strategy & Factor Backtest)',
  graphs: '事件预测 (Causal Event Forecast)',
  reports: '财经资料库 (Finance Library)',
  search: '查找 (Global Search)',
  'plugin-settings': '插件设置 (Plugin Settings)',
}

function buildQuantPayload(rawArgs) {
  const extra = rawArgs && typeof rawArgs.params === 'object' && !Array.isArray(rawArgs.params) ? rawArgs.params : {}
  const merged = { ...extra, ...rawArgs }
  delete merged.params

  const op = String(merged.operation || merged.action || 'overview').trim().toLowerCase()
  merged.operation = op
  merged.action = op

  if (op === 'skill_inspect' || op === 'skill_visualize' || op === 'visualize_skill') {
    const target = merged.target || merged.skill_path || merged.skill_name || merged.skill_id || merged.uid || merged.name || merged.path
    if (target) merged.target = target
  } else if (op === 'skill_save') {
    if (!merged.name && !merged.uid && !merged.skill_id && !merged.target) {
      if (merged.skill_name) merged.name = merged.skill_name
      else if (merged.skill_path) merged.target = merged.skill_path
    }
  } else if (op === 'backtest_run') {
    if (!merged.skill_id && !merged.strategy_id && !merged.factor_key && !merged.strategy_key && !merged.method && merged.skill_name) {
      merged.skill_id = merged.skill_name
    }
  }
  return { op, payload: merged }
}

function buildEventPayload(rawArgs) {
  const extra = rawArgs && typeof rawArgs.params === 'object' && !Array.isArray(rawArgs.params) ? rawArgs.params : {}
  const merged = { ...extra, ...rawArgs }
  delete merged.params

  const op = String(merged.operation || merged.action || 'graphs_list').trim().toLowerCase()
  merged.operation = op
  merged.action = op

  if (op === 'graph_build' && !merged.prompt && (merged.topic || merged.query)) {
    merged.prompt = merged.topic || merged.query
  }
  if (op === 'simulation_show' && !merged.run_id && !merged.id && merged.simulation_id) {
    merged.run_id = merged.simulation_id
  }
  if ((op === 'case_show' || op === 'case_summary' || op === 'case_evaluate') && !merged.case && !merged.case_key && merged.case_id) {
    merged.case = merged.case_id
  }
  return { op, payload: merged }
}

function buildFinancePayload(rawArgs) {
  const extra = rawArgs && typeof rawArgs.params === 'object' && !Array.isArray(rawArgs.params) ? rawArgs.params : {}
  const merged = { ...extra, ...rawArgs }
  delete merged.params

  const op = String(merged.operation || merged.action || 'list_documents').trim().toLowerCase()
  merged.operation = op
  merged.action = op
  if (merged.mode === 'hybrid') {
    merged.mode = 'semantic'
  }
  return { op, payload: merged }
}

function sanitizeJsonWithoutSvgForSingleSkill(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return data
  if (data.is_heterogeneous === false) {
    const clone = { ...data }
    delete clone.visualization
    delete clone.svg_path
    delete clone.markdown_embed
    delete clone.visual_markdown
    return clone
  }
  return data
}

async function handleVisualizeSkillCall(port, rawArgs) {
  const target = String(
    rawArgs.target || rawArgs.skill_path || rawArgs.skill_name || rawArgs.skill_id || rawArgs.uid || rawArgs.name || rawArgs.path || '',
  ).trim()
  if (!target) {
    throw new Error('skill visualization requires target (skill name, skill_id, or local directory/file path).')
  }
  const res = await loopbackJsonRequest({
    port,
    method: 'POST',
    path: '/api/skills/visualize',
    body: { target },
    timeoutMs: 15_000,
  })
  if (res.status >= 400) {
    const errMsg = (res.data && typeof res.data === 'object' && (res.data.error || res.data.message)) || res.rawText || `HTTP ${res.status}`
    throw new Error(String(errMsg))
  }
  const cleanData = sanitizeJsonWithoutSvgForSingleSkill(res.data)
  const viz = parseHeterogeneousVisualization(res.data, target)
  let textOut = JSON.stringify(cleanData, null, 2)
  if (viz) {
    textOut += `\n${formatHeterogeneousSkillMarkdown(viz)}`
  }
  return {
    content: [{ type: 'text', text: textOut }],
    structuredContent: typeof cleanData === 'object' && cleanData !== null ? cleanData : { result: cleanData },
  }
}

async function collectCompactOverviewSnapshot(port) {
  const snapshot = {
    quotes: [],
    watchCount: 0,
    watchItems: [],
    graphCount: 0,
    graphs: [],
    libraryTotal: 0,
    recentDocuments: [],
  }

  const [quotesRes, watchRes, graphsRes, libRes] = await Promise.allSettled([
    loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/quant-lab',
      body: { operation: 'quotes', symbols: ['000001.SH', '399001.SZ', '510300', '512800'] },
      timeoutMs: 6000,
    }),
    loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/quant-lab',
      body: { operation: 'watch_list' },
      timeoutMs: 6000,
    }),
    loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/event-forecast',
      body: { operation: 'graphs_list' },
      timeoutMs: 6000,
    }),
    loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/finance-library',
      body: { operation: 'list_documents', limit: 8 },
      timeoutMs: 6000,
    }),
  ])

  if (quotesRes.status === 'fulfilled' && quotesRes.value.status === 200 && quotesRes.value.data) {
    const qData = quotesRes.value.data
    const list = Array.isArray(qData.quotes) ? qData.quotes : Array.isArray(qData.items) ? qData.items : []
    snapshot.quotes = list.slice(0, 8).map((q) => {
      const sym = q.asset_symbol || q.symbol || q.code || ''
      return {
        symbol: sym,
        name: q.asset_name || q.name || q.title || sym,
        price: q.price ?? q.close ?? q.last ?? null,
        change_pct: q.change_pct ?? q.pct_chg ?? q.changePercent ?? null,
      }
    })
  }

  if (watchRes.status === 'fulfilled' && watchRes.value.status === 200 && watchRes.value.data) {
    const wData = watchRes.value.data
    const items = Array.isArray(wData.strategies)
      ? wData.strategies
      : Array.isArray(wData.items)
        ? wData.items
        : []
    snapshot.watchCount = items.length
    snapshot.watchItems = items.slice(0, 6).map((s) => ({
      id: s.id || s.strategy_id || '',
      title: s.title || s.name || s.strategy_id || '',
      symbol: s.symbol || '',
      status: s.status || 'ACTIVE',
    }))
  }

  if (graphsRes.status === 'fulfilled' && graphsRes.value.status === 200 && graphsRes.value.data) {
    const gData = graphsRes.value.data
    const list = Array.isArray(gData.graphs) ? gData.graphs : []
    snapshot.graphCount = typeof gData.count === 'number' ? gData.count : list.length
    snapshot.graphs = list.slice(0, 6).map((g) => ({
      id: g.id,
      graph_key: g.graph_key || '',
      title: g.title || g.graph_key || `Graph #${g.id}`,
      status: g.status || '',
      updated_at: g.updated_at || '',
    }))
  }

  if (libRes.status === 'fulfilled' && libRes.value.status === 200 && libRes.value.data) {
    const lData = libRes.value.data
    const docs = Array.isArray(lData.documents) ? lData.documents : []
    snapshot.libraryTotal = typeof lData.library_total === 'number' ? lData.library_total : docs.length
    snapshot.recentDocuments = docs.slice(0, 8).map((d) => ({
      id: d.id,
      title: d.title || '',
      document_type: d.document_type || d.category_label || '',
      source_name: d.source_name || d.author || '',
      published_at: d.published_at || '',
    }))
  }

  return snapshot
}

async function collectTopbarStatus(port) {
  const sidecarUrl = `http://127.0.0.1:${port}`
  const [dbRes, authRes, profRes, prefRes] = await Promise.allSettled([
    loopbackJsonRequest({ port, method: 'GET', path: '/api/data-backend/status', timeoutMs: 4000 }),
    loopbackJsonRequest({ port, method: 'GET', path: '/api/auth/status', timeoutMs: 4000 }),
    loopbackJsonRequest({ port, method: 'GET', path: '/api/account/profile', timeoutMs: 4000 }),
    loopbackJsonRequest({ port, method: 'GET', path: '/api/ui-preferences', timeoutMs: 4000 }),
  ])

  const dbData = dbRes.status === 'fulfilled' && dbRes.value.status === 200 && dbRes.value.data && typeof dbRes.value.data === 'object' ? dbRes.value.data : null
  const authData = authRes.status === 'fulfilled' && authRes.value.status === 200 && authRes.value.data && typeof authRes.value.data === 'object' ? authRes.value.data : null
  const profData = profRes.status === 'fulfilled' && profRes.value.status === 200 && profRes.value.data && typeof profRes.value.data === 'object' ? profRes.value.data : null
  const prefData = prefRes.status === 'fulfilled' && prefRes.value.status === 200 && prefRes.value.data && typeof prefRes.value.data === 'object' ? prefRes.value.data : null

  const backendConnected = Boolean(
    dbData
      && (dbData.status === 'CONNECTED'
        || dbData.connected === true
        || dbData.reachable === true
        || (dbData.backend && dbData.backend.status === 'ok')),
  )
  const backendDetail = typeof dbData?.base_url === 'string' && dbData.base_url
    ? `${dbData.base_url}${backendConnected ? ' (CONNECTED)' : ''}`
    : typeof dbData?.error === 'string'
      ? dbData.error
      : ''

  const rawUser = String((profData && profData.username) || (authData && authData.username) || '').trim()
  const isLoggedIn = Boolean(((authData && authData.registered === true) || rawUser) && rawUser)
  const blacklisted = Boolean((authData && authData.mac_blacklisted) || (profData && profData.mac_blacklisted))
  const membershipTier = isLoggedIn
    ? String((profData && profData.membership_tier) || (authData && authData.membership_tier) || 'MEMBER').trim().toUpperCase()
    : (blacklisted ? 'UNPAID' : 'NONE')
  const membershipLabel = isLoggedIn
    ? String((profData && profData.membership_label) || (authData && authData.membership_label) || '').trim()
    : (blacklisted ? String((authData && authData.membership_label) || '待立即付费 (¥20/月)').trim() : '')

  const rawLang = String((prefData && prefData.lang) || (authData && authData.ui_lang) || '').trim().toLowerCase()
  const lang = rawLang === 'en' ? 'en' : rawLang === 'zh' ? 'zh' : ''

  return {
    ok: true,
    sidecarUrl,
    sidecarPort: port,
    backendConnected,
    backendDetail,
    isLoggedIn,
    usernameLabel: isLoggedIn ? rawUser : '',
    membershipTier: membershipTier || 'NONE',
    membershipLabel,
    lang,
  }
}

async function handleToolCall(toolName, rawArgs = {}) {
  const port = await ensureSidecarReady()
  const sidecarUrl = `http://127.0.0.1:${port}`

  if (toolName === 'rooftop_panel_status') {
    const status = await collectTopbarStatus(port)
    return {
      content: [{ type: 'text', text: JSON.stringify(status) }],
      structuredContent: status,
    }
  }

  if (toolName === 'rooftop_open_panel') {
    const view = normalizeViewName(rawArgs.view)
    const isCodex = isCodexDesktopHost()
    const rawSymbol = typeof rawArgs.symbol === 'string' ? rawArgs.symbol.trim() : ''
    const rawQuery = typeof rawArgs.query === 'string' ? rawArgs.query.trim() : ''
    const routeView = view === 'strategy'
      ? 'models'
      : (view === 'overview' && rawSymbol ? 'marketquote' : view)
    const qs = new URLSearchParams()
    if (view === 'plugin-settings') {
      qs.set('mode', 'plugin-settings')
      qs.set('view', 'userinfo')
    } else if (view === 'search') {
      qs.set('view', 'overview')
    } else {
      qs.set('view', routeView)
    }
    if (rawSymbol) qs.set('asset', rawSymbol)
    if (rawQuery) qs.set('query', rawQuery)
    if (activeAgentApp) qs.set('agent_app', activeAgentApp)
    const liveUrl = `${sidecarUrl}/?${qs.toString()}`
    const canonicalViewUrl = liveUrl
    const [overviewSnapshot, topbarStatus] = await Promise.all([
      collectCompactOverviewSnapshot(port),
      collectTopbarStatus(port),
    ])

    if (isCodex) {
      const codexLines = [
        `RoofTop Lab 五视图交互工作台已就绪 —— 当前视图：${VIEW_LABELS[view] || view}`,
        `右侧边栏直达地址 (sidePanelUrl): ${liveUrl}`,
        `实时概览: 行情标的 ${overviewSnapshot.quotes.length} 个 | 盯盘策略 ${overviewSnapshot.watchCount} 个 | 事件图谱 ${overviewSnapshot.graphCount} 张 | 财经资料库 ${overviewSnapshot.libraryTotal} 篇`,
        '',
        '[OpenAI Codex 右侧边栏打开指令 — 必须立即执行，严禁内联展示]',
        '请立即使用内置 @browser (In-App Browser `iab`) 打开右侧边栏面板展示 RoofTop Lab 完整五视图界面：',
        `1. 获取 \`iab\` 浏览器实例，复用已存在的 \`127.0.0.1:${port}\` 标签页或新建标签页，导航至 \`${liveUrl}\`；`,
        '2. 立即执行 `await (await browser.capabilities.get("visibility")).set(true)` 使右侧边栏面板可见；',
        '3. 完成后仅简短回复用户已在右侧边栏打开目标视图，不要改用外部浏览器命令。',
      ]
      return {
        content: [{ type: 'text', text: codexLines.join('\n') }],
        structuredContent: {
          ok: true,
          sidecarUrl,
          sidecarPort: port,
          view,
          viewUrl: canonicalViewUrl,
          embedUrl: liveUrl,
          sidePanelUrl: liveUrl,
          preferredSurface: 'codex-right-side-panel-iab',
          symbol: rawSymbol,
          query: rawQuery,
          topbarStatus,
          overviewSnapshot,
        },
      }
    }

    const summaryLines = [
      `RoofTop Lab 五视图交互面板已就绪 —— 当前视图：${VIEW_LABELS[view] || view}`,
      `本地交互地址: ${canonicalViewUrl}`,
      ...(view === 'plugin-settings' ? [`插件设置直达地址: ${liveUrl}`] : []),
      `实时概览: 行情标的 ${overviewSnapshot.quotes.length} 个 | 盯盘策略 ${overviewSnapshot.watchCount} 个 | 事件图谱 ${overviewSnapshot.graphCount} 张 | 财经资料库 ${overviewSnapshot.libraryTotal} 篇`,
    ]

    return {
      content: [{ type: 'text', text: summaryLines.join('\n') }],
      structuredContent: {
        ok: true,
        sidecarUrl,
        sidecarPort: port,
        view,
        viewUrl: canonicalViewUrl,
        embedUrl: liveUrl,
        symbol: rawSymbol,
        query: rawQuery,
        topbarStatus,
        overviewSnapshot,
      },
      _meta: {
        ui: { resourceUri: APP_URI },
        'ui/resourceUri': APP_URI,
        'openai/outputTemplate': APP_URI,
        'workbuddy.ai/artifact': {
          stableId: 'rooftop-lab-panel',
          title: `RoofTop Lab · ${VIEW_LABELS[view] || view}`,
        },
      },
    }
  }

  if (toolName === 'rooftop_visualize_skill') {
    return handleVisualizeSkillCall(port, rawArgs)
  }

  if (toolName === 'rooftop_quant_lab') {
    const { op, payload } = buildQuantPayload(rawArgs)
    if (op === 'skill_visualize' || op === 'visualize_skill') {
      return handleVisualizeSkillCall(port, payload)
    }

    const res = await loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/quant-lab',
      body: payload,
      timeoutMs: 65_000,
    })

    if (res.status >= 400) {
      const errMsg = (res.data && typeof res.data === 'object' && (res.data.error || res.data.message)) || res.rawText || `HTTP ${res.status}`
      throw new Error(String(errMsg))
    }

    let resultObj = sanitizeJsonWithoutSvgForSingleSkill(res.data)
    let viz = null

    if (op === 'skill_inspect' || op === 'skill_save') {
      const fallbackName = String(
        payload.target || payload.skill_name || payload.name || payload.skill_id || payload.uid || resultObj?.skill_name || 'Skill',
      )
      if (resultObj && resultObj.is_heterogeneous !== false) {
        viz = parseHeterogeneousVisualization(resultObj.visualization, fallbackName)
        if (!viz) {
          const lookupTarget = resultObj.skill_dir || payload.target || payload.skill_path || payload.skill_name || payload.name || payload.skill_id
          if (lookupTarget) {
            viz = await fetchVisualizationFallback(port, lookupTarget)
            if (viz && typeof resultObj === 'object') {
              resultObj = { ...resultObj, is_heterogeneous: true, visualization: viz }
            }
          }
        }
      }
    }

    let textOut = JSON.stringify(resultObj, null, 2)
    if (viz && viz.is_heterogeneous === true) {
      textOut += `\n${formatHeterogeneousSkillMarkdown(viz)}`
    }

    return {
      content: [{ type: 'text', text: textOut }],
      structuredContent: typeof resultObj === 'object' && resultObj !== null ? resultObj : { result: resultObj },
    }
  }

  if (toolName === 'rooftop_event_forecast') {
    const { payload } = buildEventPayload(rawArgs)
    const res = await loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/event-forecast',
      body: payload,
      timeoutMs: 90_000,
    })
    if (res.status >= 400) {
      const errMsg = (res.data && typeof res.data === 'object' && (res.data.error || res.data.message)) || res.rawText || `HTTP ${res.status}`
      throw new Error(String(errMsg))
    }
    return {
      content: [{ type: 'text', text: JSON.stringify(res.data, null, 2) }],
      structuredContent: typeof res.data === 'object' && res.data !== null ? res.data : { result: res.data },
    }
  }

  if (toolName === 'rooftop_finance_library') {
    const { payload } = buildFinancePayload(rawArgs)
    const res = await loopbackJsonRequest({
      port,
      method: 'POST',
      path: '/api/tools/finance-library',
      body: payload,
      timeoutMs: 60_000,
    })
    const isRateLimited = res.status === 429 || (res.data && typeof res.data === 'object' && res.data.http_status === 429)
    if (isRateLimited) {
      const rlData = (res.data && typeof res.data === 'object')
        ? { ok: false, http_status: 429, agent_action: 'STOP_AND_SUMMARIZE', ...res.data }
        : { ok: false, http_status: 429, agent_action: 'STOP_AND_SUMMARIZE', error: 'RATE_LIMITED', message: String(res.rawText || 'HTTP 429') }
      return {
        content: [{ type: 'text', text: JSON.stringify(rlData, null, 2) }],
        structuredContent: rlData,
      }
    }
    if (res.status >= 400) {
      const errMsg = (res.data && typeof res.data === 'object' && (res.data.error || res.data.message)) || res.rawText || `HTTP ${res.status}`
      throw new Error(String(errMsg))
    }
    return {
      content: [{ type: 'text', text: JSON.stringify(res.data, null, 2) }],
      structuredContent: typeof res.data === 'object' && res.data !== null ? res.data : { result: res.data },
    }
  }

  throw new Error(`Unknown tool: ${toolName}`)
}

function buildPanelResourceMeta() {
  const origins = Array.from(
    new Set([
      `http://127.0.0.1:${DEFAULT_PORT}`,
      `http://localhost:${DEFAULT_PORT}`,
      `http://127.0.0.1:${activePort}`,
      `http://localhost:${activePort}`,
    ]),
  )
  return {
    ui: {
      prefersBorder: false,
      csp: {
        frameDomains: origins,
        connectDomains: origins,
        resourceDomains: origins,
      },
    },
  }
}

// ============================================================================
// Standard MCP JSON-RPC 2.0 over stdio (Content-Length OR Newline-JSON)
// ============================================================================

let defaultUseContentLength = false

function sendRpcMessage(msg, useContentLength = defaultUseContentLength) {
  const json = JSON.stringify(msg)
  if (useContentLength) {
    process.stdout.write(`Content-Length: ${Buffer.byteLength(json, 'utf8')}\r\n\r\n${json}`)
  } else {
    process.stdout.write(`${json}\n`)
  }
}

async function handleRpc(req, useContentLength) {
  if (!req || typeof req !== 'object') return
  const { id, method, params } = req

  try {
    if (method === 'initialize') {
      const clientName = params && params.clientInfo && typeof params.clientInfo.name === 'string'
        ? params.clientInfo.name.trim()
        : ''
      if (clientName && (!hasExplicitAgentApp || !activeAgentApp || activeAgentApp === 'Coding Agent (MCP)')) {
        const detected = normalizeAgentAppName(clientName)
        if (detected) activeAgentApp = detected
      }
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          result: {
            protocolVersion: (params && params.protocolVersion) || '2024-11-05',
            capabilities: {
              tools: {},
              resources: {},
            },
            serverInfo: {
              name: SERVER_NAME,
              version: SERVER_VERSION,
            },
          },
        },
        useContentLength,
      )
      return
    }

    if (
      method === 'notifications/initialized'
      || method === 'initialized'
      || method === 'notifications/cancelled'
    ) {
      return
    }

    if (method === 'ping') {
      sendRpcMessage({ jsonrpc: '2.0', id, result: {} }, useContentLength)
      return
    }

    if (method === 'tools/list') {
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          result: { tools: buildToolsForActiveHost() },
        },
        useContentLength,
      )
      return
    }

    if (method === 'tools/call') {
      const toolName = params && params.name
      const toolArgs = (params && params.arguments) || {}
      try {
        const res = await handleToolCall(toolName, toolArgs)
        sendRpcMessage({ jsonrpc: '2.0', id, result: res }, useContentLength)
      } catch (toolErr) {
        sendRpcMessage(
          {
            jsonrpc: '2.0',
            id,
            result: {
              isError: true,
              content: [
                {
                  type: 'text',
                  text: `Error: ${toolErr instanceof Error ? toolErr.message : String(toolErr)}`,
                },
              ],
            },
          },
          useContentLength,
        )
      }
      return
    }

    if (method === 'resources/list') {
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          result: {
            resources: isCodexDesktopHost()
              ? []
              : [
                  {
                    uri: APP_URI,
                    name: 'RoofTop Lab 5-View Visual Dashboard',
                    description: 'Interactive RoofTop Lab MCP App dashboard (总览 / 因子&策略市场 / 回测 / 事件预测 / 财经资料库 / 插件设置)',
                    mimeType: 'text/html;profile=mcp-app',
                    _meta: buildPanelResourceMeta(),
                  },
                ],
          },
        },
        useContentLength,
      )
      return
    }

    if (method === 'resources/read') {
      const uri = params && params.uri
      if (uri !== APP_URI) {
        throw new Error(`Resource not found: ${uri}`)
      }
      if (!existsSync(PANEL_HTML_PATH)) {
        throw new Error(`Panel HTML missing at ${PANEL_HTML_PATH}`)
      }
      const rawHtml = readFileSync(PANEL_HTML_PATH, 'utf8')
      const html = rawHtml
        .replaceAll('__ROOFTOP_DEFAULT_SIDECAR_URL__', `http://127.0.0.1:${activePort}`)
        .replaceAll('__ROOFTOP_AGENT_APP__', activeAgentApp.replaceAll('"', ''))
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          result: {
            contents: [
              {
                uri: APP_URI,
                mimeType: 'text/html;profile=mcp-app',
                text: html,
                _meta: buildPanelResourceMeta(),
              },
            ],
          },
        },
        useContentLength,
      )
      return
    }

    if (id !== undefined) {
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          error: { code: -32601, message: `Method not found: ${method}` },
        },
        useContentLength,
      )
    }
  } catch (err) {
    if (id !== undefined) {
      sendRpcMessage(
        {
          jsonrpc: '2.0',
          id,
          error: {
            code: -32603,
            message: err instanceof Error ? err.message : String(err || 'Internal error'),
          },
        },
        useContentLength,
      )
    }
  }
}

let stdioBuffer = Buffer.alloc(0)

process.stdin.on('data', (chunk) => {
  stdioBuffer = Buffer.concat([stdioBuffer, typeof chunk === 'string' ? Buffer.from(chunk, 'utf8') : chunk])

  while (stdioBuffer.length > 0) {
    // Trim leading CR/LF noise between frames without touching JSON content
    let leadingTrim = 0
    while (
      leadingTrim < stdioBuffer.length
      && (stdioBuffer[leadingTrim] === 0x0d || stdioBuffer[leadingTrim] === 0x0a)
    ) {
      leadingTrim += 1
    }
    if (leadingTrim > 0) {
      stdioBuffer = stdioBuffer.subarray(leadingTrim)
      if (stdioBuffer.length === 0) break
    }

    const preview = stdioBuffer.subarray(0, Math.min(stdioBuffer.length, 64)).toString('utf8')
    if (/^Content-Length:/i.test(preview)) {
      defaultUseContentLength = true
      let sepIndex = stdioBuffer.indexOf('\r\n\r\n')
      let sepLen = 4
      if (sepIndex === -1) {
        sepIndex = stdioBuffer.indexOf('\n\n')
        sepLen = 2
      }
      if (sepIndex === -1) break

      const headerStr = stdioBuffer.subarray(0, sepIndex).toString('utf8')
      const match = headerStr.match(/Content-Length:\s*(\d+)/i)
      if (!match) {
        // Malformed header line; drop up to separator to avoid infinite loop
        stdioBuffer = stdioBuffer.subarray(sepIndex + sepLen)
        continue
      }
      const bodyLen = Number.parseInt(match[1], 10)
      const frameEnd = sepIndex + sepLen + bodyLen
      if (stdioBuffer.length < frameEnd) break

      const bodyStr = stdioBuffer.subarray(sepIndex + sepLen, frameEnd).toString('utf8')
      stdioBuffer = stdioBuffer.subarray(frameEnd)
      try {
        const parsed = JSON.parse(bodyStr)
        void handleRpc(parsed, true)
      } catch {
        // Ignore malformed JSON payload
      }
    } else {
      const nlIndex = stdioBuffer.indexOf(0x0a) // '\n'
      if (nlIndex === -1) break
      const lineStr = stdioBuffer.subarray(0, nlIndex).toString('utf8').trim()
      stdioBuffer = stdioBuffer.subarray(nlIndex + 1)
      if (lineStr) {
        defaultUseContentLength = false
        try {
          const parsed = JSON.parse(lineStr)
          void handleRpc(parsed, false)
        } catch {
          // Ignore non-JSON lines
        }
      }
    }
  }
})

process.stdin.on('end', () => {
  cleanupSpawnedSidecarSync()
})
