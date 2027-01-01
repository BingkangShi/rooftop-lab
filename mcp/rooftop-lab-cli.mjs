#!/usr/bin/env node
/**
 * RoofTop Lab Unified Zero-Dependency CLI & Stdio MCP Entrypoint (v0.6.10)
 *
 * Uses ONLY Node.js built-ins (zero npm dependencies):
 *   - Default (no subcommand or MCP flags): seamlessly runs `./rooftop-lab-mcp.mjs`
 *     in the same process so `npx -y rooftop-lab` stays 100% stdio-MCP compatible.
 *   - `rooftop-lab install [--only=dsh,antigravity,codex,workbuddy,hermes] [--all] [--skip-python]`
 *     (alias `setup`): zero-VPN China 1-command installer across all 5 Agent Apps
 *     with Tsinghua -> Aliyun -> PyPI fallback chain and stable `~/.rooftop-lab/runtime` staging.
 *   - `rooftop-lab update [--only=...] [--all] [--no-restart] [--dry-run] [--json]`
 *     (alias `upgrade`): zero-VPN lossless 1-line updater for already-configured Agent Apps,
 *     preserving user skills/config/data_lake with fast `.req_hash` pip skip & graceful sidecar restart.
 *   - `rooftop-lab doctor`: read-only health check across Python, `:18765` sidecar, and all 5 Agent Apps.
 *   - `rooftop-lab --help` / `--version`: bilingual Chinese + English CLI help.
 */

import { spawnSync } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import {
  chmodSync,
  copyFileSync,
  cpSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs'
import { request as httpRequest } from 'node:http'
import { homedir, platform as osPlatform } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = dirname(__filename)
const PKG_ROOT = resolve(__dirname, '..')
const PLATFORM = osPlatform()
const IS_WIN = PLATFORM === 'win32'
const IS_MAC = PLATFORM === 'darwin'
const HOME = homedir()

const DEFAULT_VERSION = '0.6.10'
const DEFAULT_SIDECAR_PORT = 18765

const CANONICAL_SKILLS = [
  'da-bond-target-analysis',
  'da-etf-target-analysis',
  'da-stock-target-analysis',
  'rooftop-data-skill-tester',
  'rooftop-kline-board',
  'rooftop-lab-tutorial',
  'rooftop-skill-visualizer',
]

const PYPI_MIRRORS = [
  {
    name: 'Tsinghua (清华源)',
    url: 'https://pypi.tuna.tsinghua.edu.cn/simple',
    host: 'pypi.tuna.tsinghua.edu.cn',
  },
  {
    name: 'Aliyun (阿里云镜像)',
    url: 'https://mirrors.aliyun.com/pypi/simple',
    host: 'mirrors.aliyun.com',
  },
  {
    name: 'Official PyPI',
    url: 'https://pypi.org/simple',
    host: 'pypi.org',
  },
]

const CORE_PY_REQUIREMENTS = [
  'requests>=2.31',
  'numpy>=1.26',
  'pandas>=2.1',
  'pyyaml>=6.0',
]

const OPTIONAL_PY_REQUIREMENTS = [
  'akshare>=1.14',
  'baostock>=0.8.9',
]

const LIGHTWEIGHT_PY_REQUIREMENTS = [
  ...CORE_PY_REQUIREMENTS,
  ...OPTIONAL_PY_REQUIREMENTS,
]

const AGENT_APP_ORDER = ['dsh', 'antigravity', 'codex', 'workbuddy', 'hermes']

const AGENT_APP_META = {
  dsh: { id: 'dsh', name: 'DeepSeek Harness (DSH)', zh: 'DeepSeek Harness (DSH)' },
  antigravity: { id: 'antigravity', name: 'Google Antigravity', zh: 'Google Antigravity' },
  codex: { id: 'codex', name: 'OpenAI Codex', zh: 'OpenAI Codex' },
  workbuddy: { id: 'workbuddy', name: 'Tencent WorkBuddy', zh: '腾讯 WorkBuddy' },
  hermes: { id: 'hermes', name: 'Hermes Agent', zh: 'Hermes Agent' },
}

const HOST_RESTART_NOTES = {
  dsh: 'DSH: 重载插件或重启 DSH 使新版前端生效 (Reload plugin or restart DSH)',
  workbuddy: 'WorkBuddy: 已触发 500ms 热重载，重新打开面板即可 (500ms hot-reload triggered; reopen panel)',
  antigravity: 'Antigravity: 如工具 Schema 有变更，请重新连接 MCP (Reconnect MCP if tool schema changed)',
  codex: 'Codex: 如工具 Schema 有变更，请重启会话以重连 MCP (Restart session if MCP schema changed)',
  hermes: 'Hermes: 如工具 Schema 有变更，请重启 Hermes 以重连 MCP (Restart Hermes if MCP schema changed)',
}

function readPackageVersion() {
  for (const candidate of [
    join(PKG_ROOT, 'package.json'),
    join(PKG_ROOT, 'dsh-plugin', 'package.json'),
    join(HOME, '.rooftop-lab', 'runtime', 'version.json'),
  ]) {
    try {
      if (isFile(candidate)) {
        const parsed = JSON.parse(readFileSync(candidate, 'utf8'))
        if (parsed && typeof parsed.version === 'string' && parsed.version.trim()) {
          return parsed.version.trim()
        }
      }
    } catch {
      // Fallback to next candidate
    }
  }
  return DEFAULT_VERSION
}

function readInstalledRuntimeVersion() {
  const versionFile = join(HOME, '.rooftop-lab', 'runtime', 'version.json')
  const parsed = readJsonSafe(versionFile, null)
  if (parsed && typeof parsed.version === 'string' && parsed.version.trim()) {
    return parsed.version.trim()
  }
  return ''
}

function writeRuntimeVersionFile(runtimeRoot, installedHosts = []) {
  if (!runtimeRoot) return null
  const versionPath = join(runtimeRoot, 'version.json')
  const prev = readJsonSafe(versionPath, {})
  const mergedHosts = Array.from(
    new Set([
      ...(Array.isArray(prev?.installed_hosts) ? prev.installed_hosts : []),
      ...(Array.isArray(installedHosts) ? installedHosts : []),
    ].filter((h) => AGENT_APP_ORDER.includes(h))),
  )
  const payload = {
    version: CLI_VERSION,
    package_name: 'rooftop-lab',
    updated_at: new Date().toISOString(),
    installed_hosts: mergedHosts,
  }
  writeJsonAtomic(versionPath, payload)
  return payload
}

function computeCoreReqHash() {
  return createHash('sha256').update(CORE_PY_REQUIREMENTS.join('\n')).digest('hex')
}

const CLI_VERSION = readPackageVersion()

function isFile(p) {
  if (!p) return false
  try {
    return statSync(p).isFile()
  } catch {
    return false
  }
}

function isDir(p) {
  if (!p) return false
  try {
    return statSync(p).isDirectory()
  } catch {
    return false
  }
}

function toPosix(p) {
  return String(p || '').replaceAll('\\', '/')
}

function ensureDir(dirPath) {
  mkdirSync(dirPath, { recursive: true })
}

function safeChmodExec(filePath) {
  if (!isFile(filePath) || IS_WIN) return
  try {
    chmodSync(filePath, 0o755)
  } catch {
    // Ignore on filesystems that disallow chmod
  }
}

function readJsonSafe(filePath, fallback) {
  if (!isFile(filePath)) return fallback
  try {
    const raw = readFileSync(filePath, 'utf8').replace(/^\uFEFF/, '')
    return JSON.parse(raw)
  } catch {
    return fallback
  }
}

function writeJsonAtomic(filePath, obj, { compact = false } = {}) {
  ensureDir(dirname(filePath))
  const text = compact ? JSON.stringify(obj) : `${JSON.stringify(obj, null, 2)}\n`
  const tmpPath = `${filePath}.${process.pid}.${randomBytes(4).toString('hex')}.tmp`
  writeFileSync(tmpPath, text, 'utf8')
  try {
    renameSync(tmpPath, filePath)
  } catch {
    writeFileSync(filePath, text, 'utf8')
    try {
      rmSync(tmpPath, { force: true })
    } catch {
      // Ignore cleanup error
    }
  }
}

function writeTextAtomic(filePath, text) {
  ensureDir(dirname(filePath))
  const tmpPath = `${filePath}.${process.pid}.${randomBytes(4).toString('hex')}.tmp`
  writeFileSync(tmpPath, text, 'utf8')
  try {
    renameSync(tmpPath, filePath)
  } catch {
    writeFileSync(filePath, text, 'utf8')
    try {
      rmSync(tmpPath, { force: true })
    } catch {
      // Ignore cleanup error
    }
  }
}

const SKIP_COPY_NAMES = new Set([
  '__pycache__',
  '.pytest_cache',
  '.mypy_cache',
  '.ruff_cache',
  '.git',
  '.DS_Store',
  'Thumbs.db',
  '.skill_domain.json',
  '.skill_origin.json',
])

const PRESERVE_USER_CONFIG_NAMES = new Set([
  'api_config.json',
  'rooftop_data_client.json',
  'user_registration.json',
  'dsh_llm_provider.json',
  '.env',
])

function copyCleanTree(
  srcDir,
  dstDir,
  {
    preserveExistingConfig = false,
    preserveAllExistingFiles = false,
    skipChildDirNames = null,
  } = {},
) {
  if (!isDir(srcDir)) return 0
  ensureDir(dstDir)
  let count = 0
  const entries = readdirSync(srcDir, { withFileTypes: true })
  for (const entry of entries) {
    if (SKIP_COPY_NAMES.has(entry.name)) continue
    if (entry.name.endsWith('.pyc') || entry.name.endsWith('.pyo')) continue
    const srcPath = join(srcDir, entry.name)
    const dstPath = join(dstDir, entry.name)
    if (entry.isDirectory()) {
      if (preserveExistingConfig && entry.name === 'data_lake') continue
      if (skipChildDirNames && skipChildDirNames.has(entry.name)) continue
      count += copyCleanTree(srcPath, dstPath, {
        preserveExistingConfig,
        preserveAllExistingFiles,
        skipChildDirNames: null,
      })
    } else if (entry.isFile()) {
      if (preserveAllExistingFiles && isFile(dstPath)) {
        continue
      }
      if (preserveExistingConfig && PRESERVE_USER_CONFIG_NAMES.has(entry.name) && isFile(dstPath)) {
        continue
      }
      ensureDir(dirname(dstPath))
      copyFileSync(srcPath, dstPath)
      count += 1
    }
  }
  return count
}

function safeRmDir(dir) {
  if (!existsSync(dir)) return
  try {
    rmSync(dir, { recursive: true, force: true, maxRetries: 2, retryDelay: 100 })
  } catch (err) {
    const code = err && typeof err === 'object' ? String(err.code || '') : ''
    if (code === 'EPERM' || code === 'EBUSY' || code === 'ENOTEMPTY' || code === 'EACCES') {
      // Running Agent App on Windows may hold a handle/watcher on the directory; fall back to in-place overwrite.
      return
    }
    throw err
  }
}

function replaceDirClean(srcDir, dstDir) {
  if (!isDir(srcDir)) return 0
  safeRmDir(dstDir)
  return copyCleanTree(srcDir, dstDir)
}

/**
 * Resolve source directories whether invoked from:
 *   1. Packed npm / `npx` / tarball / public GitHub repo (`<root>/runtime/app/server.py`, `<root>/lib/index.js`)
 *   2. Monorepo git checkout (`<root>/app/server.py`, `<root>/dsh-plugin/lib/index.js`)
 */
function resolveSourceLayout() {
  const packagedRuntime = join(PKG_ROOT, 'runtime')
  const isPackagedLayout = isFile(join(packagedRuntime, 'app', 'server.py'))
  const isCheckoutLayout = !isPackagedLayout && isFile(join(PKG_ROOT, 'app', 'server.py'))

  const runtimeSourceRoot = isPackagedLayout ? packagedRuntime : PKG_ROOT
  const dshBundleSource = isFile(join(PKG_ROOT, 'lib', 'index.js'))
    ? PKG_ROOT
    : isFile(join(PKG_ROOT, 'dsh-plugin', 'lib', 'index.js'))
      ? join(PKG_ROOT, 'dsh-plugin')
      : null

  const mcpDir = join(PKG_ROOT, 'mcp')
  const adaptersDir = join(PKG_ROOT, 'adapters')
  const iconSvg = [
    join(PKG_ROOT, 'icon.svg'),
    join(PKG_ROOT, 'dsh-plugin', 'icon.svg'),
    join(adaptersDir, 'antigravity', 'assets', 'logo.svg'),
    join(adaptersDir, 'workbuddy', 'ai.workbuddy', 'assets', 'icon.svg'),
  ].find((p) => isFile(p)) || null

  const pkgRootNorm = toPosix(PKG_ROOT).toLowerCase()
  const isEphemeralCache =
    pkgRootNorm.includes('/_npx/')
    || pkgRootNorm.includes('/npm-cache/')
    || pkgRootNorm.includes('/_cacache/')
    || pkgRootNorm.includes('/pnpm-dlx/')
    || pkgRootNorm.includes('/appdata/local/temp/')
    || pkgRootNorm.startsWith('/tmp/')
    || pkgRootNorm.startsWith('/var/folders/')
    || (isPackagedLayout && pkgRootNorm.includes('/node_modules/'))

  const shouldStageRuntime = isEphemeralCache || isPackagedLayout

  return {
    pkgRoot: PKG_ROOT,
    mode: isPackagedLayout ? 'packaged' : isCheckoutLayout ? 'checkout' : 'unknown',
    isEphemeralCache,
    shouldStageRuntime,
    runtimeSourceRoot,
    dshBundleSource,
    mcpDir,
    adaptersDir,
    iconSvg,
  }
}

function findCanonicalSkillSource(layout, skillName, preferredAdapter = '') {
  const candidates = []
  if (preferredAdapter) {
    candidates.push(join(layout.adaptersDir, preferredAdapter, 'skills', skillName))
    if (preferredAdapter === 'codex') {
      candidates.push(join(layout.adaptersDir, 'codex', 'plugins', 'rooftop-lab', 'skills', skillName))
    }
  }
  candidates.push(
    join(layout.adaptersDir, 'workbuddy', 'skills', skillName),
    join(layout.adaptersDir, 'antigravity', 'skills', skillName),
    join(layout.adaptersDir, 'codex', 'plugins', 'rooftop-lab', 'skills', skillName),
    join(layout.adaptersDir, 'hermes', 'skills', skillName),
    join(layout.runtimeSourceRoot, 'skills', 'infra', skillName),
    join(layout.runtimeSourceRoot, 'skills', 'infra', `${skillName}-infra`),
    join(layout.runtimeSourceRoot, 'CLI', 'skills', 'data_analysis', skillName),
  )
  return candidates.find((dir) => isDir(dir) && isFile(join(dir, 'SKILL.md'))) || null
}

function stageStableRuntime(layout, { forceStage = false, dryRun = false } = {}) {
  const stableRoot = join(HOME, '.rooftop-lab', 'runtime')
  const shouldStage = layout.shouldStageRuntime || forceStage || isDir(stableRoot)

  if (!shouldStage) {
    return {
      staged: false,
      runtimeRoot: layout.runtimeSourceRoot,
      mcpScript: join(layout.mcpDir, 'rooftop-lab-mcp.mjs'),
      panelHtml: join(layout.mcpDir, 'panel.html'),
    }
  }

  const stableMcpDir = join(stableRoot, 'mcp')
  if (dryRun) {
    return {
      staged: true,
      dryRun: true,
      runtimeRoot: stableRoot,
      mcpScript: join(stableMcpDir, 'rooftop-lab-mcp.mjs'),
      panelHtml: join(stableMcpDir, 'panel.html'),
    }
  }

  ensureDir(stableRoot)

  // Lossless sync: NEVER overwrite ~/.rooftop-lab/runtime/skills/user/, config/* existing files, or data_lake/
  for (const sub of ['app', 'plugins', 'skills', 'CLI', 'dependencies', 'config']) {
    const srcSub = join(layout.runtimeSourceRoot, sub)
    if (isDir(srcSub)) {
      copyCleanTree(srcSub, join(stableRoot, sub), {
        preserveExistingConfig: true,
        preserveAllExistingFiles: sub === 'config',
        skipChildDirNames: sub === 'skills' ? new Set(['user']) : null,
      })
    }
  }

  ensureDir(stableMcpDir)
  for (const fn of ['rooftop-lab-mcp.mjs', 'rooftop-lab-cli.mjs', 'panel.html']) {
    const srcFile = join(layout.mcpDir, fn)
    if (isFile(srcFile)) {
      const dstFile = join(stableMcpDir, fn)
      copyFileSync(srcFile, dstFile)
      if (fn.endsWith('.mjs')) safeChmodExec(dstFile)
    }
  }
  safeChmodExec(join(stableRoot, 'CLI', 'rooftop-lab'))

  return {
    staged: true,
    runtimeRoot: stableRoot,
    mcpScript: join(stableMcpDir, 'rooftop-lab-mcp.mjs'),
    panelHtml: join(stableMcpDir, 'panel.html'),
  }
}

// ============================================================================
// Python 3.10+ Discovery & China Zero-VPN Pip Setup
// ============================================================================

function probePythonCandidate(command, prefixArgs = []) {
  try {
    const res = spawnSync(
      command,
      [
        ...prefixArgs,
        '-c',
        'import json, sys; print(json.dumps({"exe": sys.executable, "ver": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}", "ok": sys.version_info >= (3, 10)}))',
      ],
      { encoding: 'utf8', timeout: 8000, windowsHide: true },
    )
    if (res.status !== 0 || !res.stdout) return null
    const line = res.stdout.trim().split(/\r?\n/).pop()
    const parsed = JSON.parse(line)
    if (!parsed || !parsed.ok) return null
    return {
      command,
      prefixArgs,
      executable: parsed.exe || command,
      version: parsed.ver || '3.x',
    }
  } catch {
    return null
  }
}

function checkPythonModules(pyExe, modules) {
  try {
    const code = `import importlib.util, json; mods=${JSON.stringify(modules)}; print(json.dumps([m for m in mods if importlib.util.find_spec(m) is None]))`
    const res = spawnSync(pyExe, ['-c', code], { encoding: 'utf8', timeout: 10000, windowsHide: true })
    if (res.status !== 0 || !res.stdout) return modules
    return JSON.parse(res.stdout.trim().split(/\r?\n/).pop())
  } catch {
    return modules
  }
}

function getVenvPythonPath(venvDir) {
  return IS_WIN ? join(venvDir, 'Scripts', 'python.exe') : join(venvDir, 'bin', 'python3')
}

function findDshBundledPythons() {
  if (IS_WIN) {
    const localAppData = process.env.LOCALAPPDATA || ''
    const programFiles = process.env.ProgramFiles || 'C:\\Program Files'
    const roots = [
      localAppData ? join(localAppData, 'Programs', 'DeepSeek Harness') : '',
      join(programFiles, 'DeepSeek Harness'),
      'D:\\DSH',
    ].filter(Boolean)
    return roots.flatMap((r) => [
      join(r, 'resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'python.exe'),
      join(r, 'resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'bin', 'python.exe'),
    ])
  }
  if (IS_MAC) {
    return [
      '/Applications/DeepSeek Harness.app/Contents/Resources/runtime/primary-runtime/dependencies/python/bin/python3',
      join(HOME, 'Applications', 'DeepSeek Harness.app', 'Contents', 'Resources', 'runtime', 'primary-runtime', 'dependencies', 'python', 'bin', 'python3'),
    ]
  }
  return []
}

function resolveStableNodeCommand() {
  if (IS_WIN) return 'node'
  const execPath = process.execPath || ''
  const execNorm = toPosix(execPath)
  const execLow = execNorm.toLowerCase()
  // Prefer unversioned Homebrew symlinks over versioned Cellar paths so `brew upgrade node` never breaks MCP configs
  if (IS_MAC) {
    if (execNorm.startsWith('/opt/homebrew/Cellar/node/') && isFile('/opt/homebrew/bin/node')) {
      return '/opt/homebrew/bin/node'
    }
    if (execNorm.startsWith('/usr/local/Cellar/node/') && isFile('/usr/local/bin/node')) {
      return '/usr/local/bin/node'
    }
  }
  const isVolatile =
    execLow.includes('/_npx/')
    || execLow.includes('/npm-cache/')
    || execLow.includes('/_cacache/')
    || execLow.startsWith('/tmp/')
    || execLow.startsWith('/var/folders/')
  if (execPath && isFile(execPath) && !isVolatile) {
    return execPath
  }
  const candidates = IS_MAC
    ? [
        '/opt/homebrew/bin/node',
        '/usr/local/bin/node',
        '/Applications/DeepSeek Harness.app/Contents/Resources/runtime/primary-runtime/dependencies/node/bin/node',
        join(HOME, 'Applications', 'DeepSeek Harness.app', 'Contents', 'Resources', 'runtime', 'primary-runtime', 'dependencies', 'node', 'bin', 'node'),
      ]
    : ['/usr/local/bin/node', '/usr/bin/node']
  for (const cand of candidates) {
    if (isFile(cand)) return cand
  }
  return 'node'
}

const RESOLVED_NODE_CMD = resolveStableNodeCommand()

function discoverPython(runtimeRoot, explicitPython = '') {
  const candidates = []
  const addFile = (p) => {
    if (p && isFile(p)) candidates.push({ command: p, prefixArgs: [] })
  }

  if (explicitPython) {
    candidates.push({ command: explicitPython, prefixArgs: [] })
  }
  if (process.env.ROOFTOP_LAB_PYTHON) {
    candidates.push({ command: process.env.ROOFTOP_LAB_PYTHON.trim(), prefixArgs: [] })
  }

  // Prefer existing project/runtime venv or shared ~/.rooftop-lab/venv
  addFile(getVenvPythonPath(join(runtimeRoot, '.venv')))
  addFile(getVenvPythonPath(join(runtimeRoot, 'venv')))
  addFile(getVenvPythonPath(join(HOME, '.rooftop-lab', 'venv')))

  // DSH bundled Python (ships stable Python 3.12 on Windows & macOS)
  for (const p of findDshBundledPythons()) addFile(p)

  // Standard OS locations
  if (IS_WIN) {
    const localAppData = process.env.LOCALAPPDATA || ''
    if (localAppData) {
      for (const ver of ['Python313', 'Python312', 'Python311', 'Python310']) {
        addFile(join(localAppData, 'Programs', 'Python', ver, 'python.exe'))
      }
    }
    for (const tag of ['-3.13', '-3.12', '-3.11', '-3.10', '-3']) {
      candidates.push({ command: 'py', prefixArgs: [tag] })
    }
    candidates.push({ command: 'python3', prefixArgs: [] })
    candidates.push({ command: 'python', prefixArgs: [] })
  } else {
    // On macOS, prefer stable 3.12/3.13/3.11/3.10 with prebuilt wheels before unversioned python3 (which may be 3.14+)
    const macVersioned = IS_MAC
      ? [
          '/opt/homebrew/bin/python3.12',
          '/opt/homebrew/bin/python3.13',
          '/opt/homebrew/bin/python3.11',
          '/opt/homebrew/bin/python3.10',
          '/usr/local/bin/python3.12',
          '/usr/local/bin/python3.13',
          '/usr/local/bin/python3.11',
          '/usr/local/bin/python3.10',
          '/Library/Frameworks/Python.framework/Versions/3.12/bin/python3',
          '/Library/Frameworks/Python.framework/Versions/3.13/bin/python3',
          '/Library/Frameworks/Python.framework/Versions/3.11/bin/python3',
        ]
      : []
    for (const p of [...macVersioned, '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']) {
      addFile(p)
    }
    candidates.push({ command: 'python3', prefixArgs: [] })
    candidates.push({ command: 'python', prefixArgs: [] })
  }

  const seen = new Set()
  for (const cand of candidates) {
    const key = `${cand.command}::${cand.prefixArgs.join(' ')}`
    if (seen.has(key)) continue
    seen.add(key)
    const probed = probePythonCandidate(cand.command, cand.prefixArgs)
    if (probed) return probed
  }
  return null
}

function canImportCorePythonModules(pyExe) {
  try {
    const res = spawnSync(pyExe, ['-c', 'import requests, yaml, numpy, pandas'], {
      encoding: 'utf8',
      timeout: 10000,
      windowsHide: true,
    })
    return res.status === 0
  } catch {
    return false
  }
}

function setupChinaPythonEnv(runtimeRoot, { skipPython = false, explicitPython = '', quiet = false } = {}) {
  const log = (msg) => {
    if (!quiet) console.log(msg)
  }
  const existingRepoVenvPy = getVenvPythonPath(join(runtimeRoot, '.venv'))
  const userVenvDir = join(HOME, '.rooftop-lab', 'venv')
  const userVenvPy = getVenvPythonPath(userVenvDir)
  const reqHash = computeCoreReqHash()
  const userReqHashPath = join(userVenvDir, '.req_hash')

  // Fast Pip Skip (<3s updates): if ~/.rooftop-lab/venv Python exists, imports succeed, and .req_hash matches
  if (!skipPython && !explicitPython && isFile(userVenvPy) && isFile(userReqHashPath)) {
    try {
      const savedHash = readFileSync(userReqHashPath, 'utf8').trim()
      if (savedHash === reqHash && canImportCorePythonModules(userVenvPy)) {
        const probedFast = probePythonCandidate(userVenvPy)
        return {
          ok: true,
          pythonPath: probedFast?.executable || userVenvPy,
          version: probedFast?.version || '3.x',
          mirrorUsed: 'fast-skip-req-hash',
          skippedPip: true,
          message: `Python ${probedFast?.version || '3.x'} 依赖哈希命中，已极速跳过 pip 安装 (${userVenvPy})`,
        }
      }
    } catch {
      // Fall through to normal setup
    }
  }

  const found = discoverPython(runtimeRoot, explicitPython)
  if (!found) {
    return {
      ok: false,
      pythonPath: '',
      version: '',
      mirrorUsed: '',
      skippedPip: false,
      message: '未检测到 Python 3.10+ (Python 3.10+ not found). 请先安装 Python 3.11/3.12 后重试。',
    }
  }

  if (skipPython) {
    return {
      ok: true,
      pythonPath: found.executable,
      version: found.version,
      mirrorUsed: 'skipped',
      skippedPip: true,
      message: `跳过 pip 安装 (--skip-python)，复用 Python ${found.version}`,
    }
  }

  // Decide target venv python: reuse repo .venv if present and healthy, otherwise ~/.rooftop-lab/venv
  let targetPy = ''
  let targetVenvDir = ''
  const repoVenvProbed = isFile(existingRepoVenvPy) ? probePythonCandidate(existingRepoVenvPy) : null
  if (repoVenvProbed) {
    targetPy = repoVenvProbed.executable
    targetVenvDir = join(runtimeRoot, '.venv')
  } else {
    const userVenvProbed = isFile(userVenvPy) ? probePythonCandidate(userVenvPy) : null
    if (userVenvProbed) {
      targetPy = userVenvProbed.executable
      targetVenvDir = userVenvDir
    } else {
      log(`  [Python] 正在创建独立虚拟环境 ~/.rooftop-lab/venv (Python ${found.version})...`)
      ensureDir(dirname(userVenvDir))
      const mk = spawnSync(found.executable, ['-m', 'venv', userVenvDir], {
        encoding: 'utf8',
        stdio: 'pipe',
        timeout: 120000,
        windowsHide: true,
      })
      if (mk.status === 0 && isFile(userVenvPy)) {
        targetPy = userVenvPy
        targetVenvDir = userVenvDir
      } else {
        // Fallback to found interpreter if venv module is unavailable
        targetPy = found.executable
      }
    }
  }

  const writeReqHashBestEffort = () => {
    const hashTarget = targetVenvDir || (isDir(userVenvDir) ? userVenvDir : '')
    if (!hashTarget) return
    try {
      writeTextAtomic(join(hashTarget, '.req_hash'), `${reqHash}\n`)
    } catch {
      // Ignore write error
    }
  }

  if (canImportCorePythonModules(targetPy)) {
    writeReqHashBestEffort()
    return {
      ok: true,
      pythonPath: targetPy,
      version: found.version,
      mirrorUsed: 'already-installed',
      skippedPip: true,
      message: `Python ${found.version} 核心依赖已就绪 (${targetPy})`,
    }
  }

  const missingCore = checkPythonModules(targetPy, ['requests', 'numpy', 'pandas', 'yaml'])
  log(`  [Python] 缺少依赖 [${missingCore.join(', ')}]，启用国内免翻墙镜像链安装 (清华 -> 阿里云 -> PyPI)...`)
  const runPipWithMirror = (mirror, pkgs) => spawnSync(
    targetPy,
    [
      '-m',
      'pip',
      'install',
      '--disable-pip-version-check',
      '-i',
      mirror.url,
      '--trusted-host',
      mirror.host,
      ...pkgs,
    ],
    {
      encoding: 'utf8',
      stdio: 'pipe',
      timeout: 300000,
      windowsHide: true,
    },
  )

  for (const mirror of PYPI_MIRRORS) {
    log(`  [Python] 尝试镜像: ${mirror.name} (${mirror.url})`)
    const res = runPipWithMirror(mirror, LIGHTWEIGHT_PY_REQUIREMENTS)
    if (res.status === 0) {
      writeReqHashBestEffort()
      return {
        ok: true,
        pythonPath: targetPy,
        version: found.version,
        mirrorUsed: mirror.name,
        skippedPip: false,
        message: `已通过 ${mirror.name} 安装依赖 (${targetPy})`,
      }
    }
    // Fallback: install core sidecar requirements first, then optional market-data packages best-effort
    const coreRes = runPipWithMirror(mirror, CORE_PY_REQUIREMENTS)
    if (coreRes.status === 0) {
      writeReqHashBestEffort()
      const optOk = []
      for (const optPkg of OPTIONAL_PY_REQUIREMENTS) {
        if (runPipWithMirror(mirror, [optPkg]).status === 0) optOk.push(optPkg.split('>=')[0])
      }
      return {
        ok: true,
        pythonPath: targetPy,
        version: found.version,
        mirrorUsed: mirror.name,
        skippedPip: false,
        message: `已通过 ${mirror.name} 安装核心依赖${optOk.length ? ` (+${optOk.join(', ')})` : ''} (${targetPy})`,
      }
    }
  }

  return {
    ok: false,
    pythonPath: targetPy,
    version: found.version,
    mirrorUsed: 'failed',
    skippedPip: false,
    message: `Python ${found.version} 镜像安装失败，请检查网络后执行: "${targetPy}" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple requests numpy pandas pyyaml akshare baostock`,
  }
}

// ============================================================================
// Agent App Path & Detection Helpers (All 5 Agent Apps)
// ============================================================================

function resolveHermesHome() {
  if (process.env.HERMES_HOME && process.env.HERMES_HOME.trim()) {
    return process.env.HERMES_HOME.trim()
  }
  if (IS_WIN) {
    const localAppData = process.env.LOCALAPPDATA || ''
    if (localAppData && isDir(join(localAppData, 'hermes'))) {
      return join(localAppData, 'hermes')
    }
    return join(HOME, '.hermes')
  }
  // On macOS/Linux, Hermes Agent & Hermes Desktop always store config.yaml, skills/, and desktop-plugins/ under ~/.hermes
  // (~/Library/Application Support/Hermes is Electron userData cache only — never write Hermes plugins there).
  return join(HOME, '.hermes')
}

function hasMacAppBundle(appNames) {
  if (!IS_MAC) return false
  return appNames.some((name) => isDir(join('/Applications', name)) || isDir(join(HOME, 'Applications', name)))
}

function resolveAgentPaths() {
  const dshHome = process.env.DSH_HOME?.trim() || join(HOME, '.dsh')
  const agPluginsDir = join(HOME, '.gemini', 'config', 'plugins')
  const codexHome = process.env.CODEX_HOME?.trim() || join(HOME, '.codex')
  const workbuddyHome = process.env.WORKBUDDY_HOME?.trim() || process.env.WORKBUDDY_CONFIG_DIR?.trim() || join(HOME, '.workbuddy')
  const hermesHome = resolveHermesHome()

  const dshAppDetected = IS_WIN
    ? [
        process.env.LOCALAPPDATA ? join(process.env.LOCALAPPDATA, 'Programs', 'DeepSeek Harness') : '',
        join(process.env.ProgramFiles || 'C:\\Program Files', 'DeepSeek Harness'),
        'D:\\DSH',
      ].some((p) => p && isDir(p))
    : hasMacAppBundle(['DeepSeek Harness.app'])

  const agAppDetected = hasMacAppBundle(['Antigravity.app', 'Antigravity IDE.app'])
  const codexAppDetected = hasMacAppBundle(['Codex.app'])
  const workbuddyAppDetected = hasMacAppBundle(['WorkBuddy.app'])
  const hermesAppDetected = hasMacAppBundle(['Hermes Agent.app', 'Hermes.app'])

  return {
    dsh: {
      detected: isDir(dshHome) || dshAppDetected,
      home: dshHome,
      stagedDir: join(dshHome, 'rooftop-lab'),
      profileDir: join(dshHome, 'profiles', 'desktop'),
    },
    antigravity: {
      detected: isDir(join(HOME, '.gemini', 'antigravity')) || isDir(join(HOME, '.gemini', 'config')) || isDir(join(HOME, '.gemini')) || agAppDetected,
      pluginsDir: agPluginsDir,
      targetDir: join(agPluginsDir, 'rooftop-lab'),
    },
    codex: {
      detected: isDir(codexHome) || codexAppDetected,
      home: codexHome,
      marketDir: join(codexHome, 'rooftop-lab-marketplace'),
      cacheDir: join(codexHome, 'plugins', 'cache', 'rooftop-lab', 'rooftop-lab', CLI_VERSION),
      skillsDir: join(codexHome, 'skills'),
      configPath: join(codexHome, 'config.toml'),
    },
    workbuddy: {
      detected: isDir(workbuddyHome) || workbuddyAppDetected,
      home: workbuddyHome,
      pluginsRoot: join(workbuddyHome, 'plugins'),
      localMktRoot: join(workbuddyHome, 'plugins', 'marketplaces', 'workbuddy-plugins-local'),
      targetDir: join(workbuddyHome, 'plugins', 'marketplaces', 'workbuddy-plugins-local', 'rooftop-lab'),
      cacheParent: join(workbuddyHome, 'plugins', 'cache', 'workbuddy-plugins-local', 'rooftop-lab'),
      skillsDir: join(workbuddyHome, 'skills'),
      settingsPath: join(workbuddyHome, 'settings.json'),
    },
    hermes: {
      detected: isDir(hermesHome) || hermesAppDetected,
      home: hermesHome,
      desktopPluginDir: join(hermesHome, 'desktop-plugins', 'rooftop-lab'),
      financeSkillsDir: join(hermesHome, 'skills', 'finance'),
      configPath: join(hermesHome, 'config.yaml'),
    },
  }
}

function fileContainsPattern(filePath, patterns) {
  if (!isFile(filePath)) return false
  try {
    const txt = readFileSync(filePath, 'utf8')
    return patterns.some((p) => (typeof p === 'string' ? txt.includes(p) : p.test(txt)))
  } catch {
    return false
  }
}

function detectConfiguredHosts(paths) {
  const configured = []
  // DSH: ~/.dsh/plugins/rooftop-lab or ~/.dsh/rooftop-lab or ~/.dsh/package.json (or profile package.json) mentioning rooftop-lab
  if (
    isDir(join(paths.dsh.home, 'plugins', 'rooftop-lab'))
    || isDir(paths.dsh.stagedDir)
    || fileContainsPattern(join(paths.dsh.home, 'package.json'), ['rooftop-lab'])
    || fileContainsPattern(join(paths.dsh.profileDir, 'package.json'), ['rooftop-lab'])
  ) {
    configured.push('dsh')
  }
  // Antigravity: ~/.gemini/config/plugins/rooftop-lab
  if (isDir(paths.antigravity.targetDir)) {
    configured.push('antigravity')
  }
  // Codex: ~/.codex/rooftop-lab-marketplace or ~/.codex/plugins/cache/.../rooftop-lab or config.toml mentioning rooftop-lab
  if (
    isDir(paths.codex.marketDir)
    || isDir(join(paths.codex.home, 'plugins', 'cache', 'rooftop-lab', 'rooftop-lab'))
    || fileContainsPattern(paths.codex.configPath, ['rooftop-lab', 'rooftop_lab'])
  ) {
    configured.push('codex')
  }
  // WorkBuddy: ~/.workbuddy/plugins/installed_plugins.json mentioning rooftop-lab or workbuddy-plugins-local/rooftop-lab
  if (
    fileContainsPattern(join(paths.workbuddy.pluginsRoot, 'installed_plugins.json'), ['rooftop-lab'])
    || isDir(paths.workbuddy.targetDir)
  ) {
    configured.push('workbuddy')
  }
  // Hermes: $HERMES_HOME/desktop-plugins/rooftop-lab or config.yaml mentioning rooftop-lab
  if (
    isDir(paths.hermes.desktopPluginDir)
    || fileContainsPattern(paths.hermes.configPath, ['rooftop-lab', 'rooftop_lab'])
  ) {
    configured.push('hermes')
  }
  return configured
}

// ============================================================================
// Pure-JS Config Upserters (TOML for Codex, YAML for Hermes)
// ============================================================================

function escapeRegex(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function upsertTomlTable(rawText, header, bodyLines) {
  const block = `${header}\n${bodyLines.join('\n')}\n`
  const re = new RegExp(`^${escapeRegex(header)}\\s*\\r?\\n(?:(?!\\[)[^\\r\\n]*\\r?\\n?)*`, 'm')
  if (re.test(rawText)) {
    return rawText.replace(re, `${block}\n`)
  }
  const sep = !rawText || rawText.endsWith('\n\n') ? '' : rawText.endsWith('\n') ? '\n' : '\n\n'
  return `${rawText}${sep}${block}`
}

function upsertHermesYamlMcp(rawText, mcpScriptPosix, runtimeRootPosix, pythonPath, nodeCmd = RESOLVED_NODE_CMD) {
  const lines = rawText ? rawText.split(/\r?\n/) : []
  const argsList = [mcpScriptPosix, `--repo-root=${runtimeRootPosix}`, '--agent-app=Hermes Agent']
  if (pythonPath) argsList.push(`--python=${toPosix(pythonPath)}`)
  const argsJson = JSON.stringify(argsList)
  const entryLines = [
    '  rooftop_lab:',
    `    command: ${JSON.stringify(nodeCmd)}`,
    `    args: ${argsJson}`,
    '    timeout: 180',
    '    connect_timeout: 60',
  ]

  let mcpIdx = -1
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    const trimmed = line.trim()
    if (!line.startsWith(' ') && !line.startsWith('\t') && (trimmed === 'mcp_servers:' || trimmed.startsWith('mcp_servers: #'))) {
      mcpIdx = i
      break
    }
  }

  if (mcpIdx === -1) {
    let replacedEmpty = false
    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i]
      if (!line.startsWith(' ') && line.trim().startsWith('mcp_servers:') && line.includes('{}')) {
        lines.splice(i, 1, 'mcp_servers:', ...entryLines)
        replacedEmpty = true
        break
      }
    }
    if (!replacedEmpty) {
      if (lines.length > 0 && lines[lines.length - 1].trim() !== '') {
        lines.push('')
      }
      lines.push('mcp_servers:', ...entryLines)
    }
  } else {
    let secEnd = lines.length
    for (let j = mcpIdx + 1; j < lines.length; j += 1) {
      const lj = lines[j]
      const sj = lj.trim()
      if (sj && !sj.startsWith('#') && !lj.startsWith(' ') && !lj.startsWith('\t')) {
        secEnd = j
        break
      }
    }

    let subStart = -1
    let subEnd = secEnd
    for (let j = mcpIdx + 1; j < secEnd; j += 1) {
      const lj = lines[j]
      if (lj.startsWith('  ') && !lj.startsWith('   ')) {
        const keyPart = lj.trim()
        if (keyPart === 'rooftop_lab:' || keyPart.startsWith('rooftop_lab: ')) {
          subStart = j
          for (let k = j + 1; k < secEnd; k += 1) {
            const lk = lines[k]
            const sk = lk.trim()
            if (sk && !sk.startsWith('#') && lk.startsWith('  ') && !lk.startsWith('   ')) {
              subEnd = k
              break
            }
          }
          break
        }
      }
    }

    if (subStart !== -1) {
      lines.splice(subStart, subEnd - subStart, ...entryLines)
    } else {
      lines.splice(mcpIdx + 1, 0, ...entryLines)
    }
  }

  return `${lines.join('\n').replace(/\s+$/, '')}\n`
}

// ============================================================================
// Installers for Each of the 5 Agent Apps
// ============================================================================

function findDshBundledNodePnpm() {
  const roots = IS_WIN
    ? [
        'D:\\DSH',
        process.env.LOCALAPPDATA ? join(process.env.LOCALAPPDATA, 'Programs', 'DeepSeek Harness') : '',
        join(process.env.ProgramFiles || 'C:\\Program Files', 'DeepSeek Harness'),
      ]
    : IS_MAC
      ? ['/Applications/DeepSeek Harness.app', join(HOME, 'Applications', 'DeepSeek Harness.app')]
      : []

  for (const root of roots.filter(Boolean)) {
    const base = IS_MAC ? join(root, 'Contents', 'Resources', 'runtime', 'primary-runtime', 'dependencies') : join(root, 'resources', 'runtime', 'primary-runtime', 'dependencies')
    const nodeCandidates = IS_WIN
      ? [join(base, 'node', 'bin', 'node.exe'), join(base, 'node', 'node.exe')]
      : [join(base, 'node', 'bin', 'node')]
    const pnpmPath = join(base, 'pnpm', 'bin', 'pnpm.cjs')
    const nodePath = nodeCandidates.find((p) => isFile(p))
    if (nodePath && isFile(pnpmPath)) {
      return { nodePath, pnpmPath }
    }
  }
  return null
}

function installForDsh(layout, paths, stable, pythonPath) {
  if (!layout.dshBundleSource || !isFile(join(layout.dshBundleSource, 'lib', 'index.js'))) {
    throw new Error('Prebuilt DSH bundle (lib/index.js) not found in package.')
  }

  const stagedDir = paths.dsh.stagedDir
  safeRmDir(stagedDir)
  ensureDir(join(stagedDir, 'lib'))
  ensureDir(join(stagedDir, 'locale'))

  copyCleanTree(join(layout.dshBundleSource, 'lib'), join(stagedDir, 'lib'))
  copyCleanTree(join(layout.dshBundleSource, 'locale'), join(stagedDir, 'locale'))
  if (isFile(join(layout.dshBundleSource, 'cordis.patch.yml'))) {
    copyFileSync(join(layout.dshBundleSource, 'cordis.patch.yml'), join(stagedDir, 'cordis.patch.yml'))
  }
  if (layout.iconSvg) {
    copyFileSync(layout.iconSvg, join(stagedDir, 'icon.svg'))
  }

  const rawPkg = readJsonSafe(join(layout.dshBundleSource, 'package.json'), { name: 'rooftop-lab', version: CLI_VERSION })
  const prodPkg = { ...rawPkg, version: CLI_VERSION }
  delete prodPkg.devDependencies
  delete prodPkg.scripts
  writeJsonAtomic(join(stagedDir, 'package.json'), prodPkg)
  writeJsonAtomic(join(stagedDir, 'bundle-origin.json'), {
    repoRoot: toPosix(stable.runtimeRoot),
    ...(pythonPath ? { pythonPath: toPosix(pythonPath) } : {}),
  })

  // Register in ~/.dsh/profiles/desktop if present
  const profilePkgPath = join(paths.dsh.profileDir, 'package.json')
  let profileLinked = false
  if (isFile(profilePkgPath)) {
    const profileData = readJsonSafe(profilePkgPath, {})
    profileData.dependencies = profileData.dependencies || {}
    profileData.dependencies['rooftop-lab'] = `link:${toPosix(stagedDir)}`
    profileData.dsh = profileData.dsh || {}
    profileData.dsh.profile = profileData.dsh.profile || {}
    profileData.dsh.profile.bundles = Array.isArray(profileData.dsh.profile.bundles) ? profileData.dsh.profile.bundles : []
    if (!profileData.dsh.profile.bundles.includes('rooftop-lab')) {
      profileData.dsh.profile.bundles.push('rooftop-lab')
    }
    writeJsonAtomic(profilePkgPath, profileData)

    const patchPath = join(paths.dsh.profileDir, 'cordis.patch.yml')
    if (isFile(patchPath)) {
      const originalPatch = readFileSync(patchPath, 'utf8')
      const useCrlf = originalPatch.includes('\r\n')
      let rawPatch = originalPatch.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
      rawPatch = rawPatch.replace(/(-\s+id:\s+rooftop-lab\b[\s\S]*?)\n[ \t]+disabled:\s*true\b/g, '$1')
      rawPatch = rawPatch.replace(/(-\s+id:\s+rooftop-lab\b(?:(?!\n-\s+id:)[\s\S])*?)\n[ \t]+dataBackendUrl:\s*http:\/\/127\.0\.0\.1:8770\/?[ \t]*(?=\n|$)/g, '$1')
      // Strip stale or broken `repoRoot:` overrides inside `- id: rooftop-lab` so DSH always uses the freshly updated bundle-origin.json (~/.rooftop-lab/runtime)
      rawPatch = rawPatch.replace(
        /(-\s+id:\s+rooftop-lab\b(?:(?!\n-\s+id:)[\s\S])*?)\n[ \t]+repoRoot:[ \t]*([^\n]+)(?=\n|$)/g,
        (match, prefix, rawPathVal) => {
          const cleaned = String(rawPathVal || '').trim().replace(/^["']|["']$/g, '')
          if (!cleaned) return prefix
          const normalizedCleaned = toPosix(cleaned)
          const expectedRuntime = toPosix(stable.runtimeRoot)
          if (normalizedCleaned === expectedRuntime) return match
          // If the old repoRoot path is missing/moved (e.g. K:/rooftop-investment-harness) or points away from the updated runtime, drop it so bundle-origin.json takes effect cleanly.
          return prefix
        },
      )
      writeTextAtomic(patchPath, useCrlf ? rawPatch.replace(/\n/g, '\r\n') : rawPatch)
    }

    const bundled = findDshBundledNodePnpm()
    const profileNm = join(paths.dsh.profileDir, 'node_modules')
    if (bundled) {
      const modulesYaml = join(profileNm, '.modules.yaml')
      if (isFile(modulesYaml) && /"packageManager"\s*:\s*"pnpm@12\./.test(readFileSync(modulesYaml, 'utf8'))) {
        rmSync(profileNm, { recursive: true, force: true })
      }
      let res = spawnSync(bundled.nodePath, [bundled.pnpmPath, 'install', '--offline', '--ignore-scripts'], {
        cwd: paths.dsh.profileDir,
        encoding: 'utf8',
        windowsHide: true,
        timeout: 60000,
      })
      if (res.status !== 0) {
        res = spawnSync(bundled.nodePath, [bundled.pnpmPath, 'install', '--ignore-scripts'], {
          cwd: paths.dsh.profileDir,
          encoding: 'utf8',
          windowsHide: true,
          timeout: 60000,
        })
      }
      profileLinked = res.status === 0
    }
    if (!profileLinked) {
      ensureDir(profileNm)
      const linkTarget = join(profileNm, 'rooftop-lab')
      if (existsSync(linkTarget)) {
        rmSync(linkTarget, { recursive: true, force: true })
      }
      symlinkSync(stagedDir, linkTarget, IS_WIN ? 'junction' : 'dir')
      profileLinked = true
    }
  }

  return {
    target: stagedDir,
    detail: profileLinked ? 'prebuilt bundle + profile linked' : 'prebuilt bundle staged (~/.dsh/rooftop-lab)',
  }
}

function installForAntigravity(layout, paths, stable, pythonPath) {
  const agAdapter = join(layout.adaptersDir, 'antigravity')
  const target = paths.antigravity.targetDir
  safeRmDir(target)
  ensureDir(join(target, 'assets'))
  ensureDir(join(target, 'mcp'))
  ensureDir(join(target, 'rules'))
  ensureDir(join(target, 'skills'))

  // plugin.json (bump to current CLI_VERSION)
  const pluginMeta = readJsonSafe(join(agAdapter, 'plugin.json'), {
    name: 'rooftop-lab',
    displayName: 'RoofTop Lab',
    version: CLI_VERSION,
    author: 'RoofTop Lab Team',
    description: '量化因子与策略挖掘回测、因果事件图谱情景推演、财经资料库证据核验与五视图可视化投研工作台。',
    logo: 'assets/logo.svg',
  })
  pluginMeta.version = CLI_VERSION
  writeJsonAtomic(join(target, 'plugin.json'), pluginMeta)

  for (const [src, dst] of [
    [join(agAdapter, 'README.md'), join(target, 'README.md')],
    [join(agAdapter, 'rules', 'AGENTS.md'), join(target, 'rules', 'AGENTS.md')],
    [layout.iconSvg, join(target, 'assets', 'logo.svg')],
    [join(layout.mcpDir, 'rooftop-lab-mcp.mjs'), join(target, 'mcp', 'rooftop-lab-mcp.mjs')],
    [join(layout.mcpDir, 'panel.html'), join(target, 'mcp', 'panel.html')],
  ]) {
    if (src && isFile(src)) {
      ensureDir(dirname(dst))
      copyFileSync(src, dst)
    }
  }
  safeChmodExec(join(target, 'mcp', 'rooftop-lab-mcp.mjs'))

  let skillCount = 0
  for (const sk of CANONICAL_SKILLS) {
    const srcSk = findCanonicalSkillSource(layout, sk, 'antigravity')
    if (srcSk) {
      replaceDirClean(srcSk, join(target, 'skills', sk))
      skillCount += 1
    }
  }

  const runtimePosix = toPosix(stable.runtimeRoot)
  const args = ['${PLUGIN_ROOT}/mcp/rooftop-lab-mcp.mjs', `--repo-root=${runtimePosix}`, '--agent-app=Google Antigravity']
  if (pythonPath) args.push(`--python=${toPosix(pythonPath)}`)

  writeJsonAtomic(join(target, 'mcp_config.json'), {
    mcpServers: {
      'rooftop-lab': {
        command: RESOLVED_NODE_CMD,
        args,
      },
    },
  })
  writeJsonAtomic(join(target, 'bundle-origin.json'), {
    repoRoot: runtimePosix,
    ...(pythonPath ? { pythonPath: toPosix(pythonPath) } : {}),
  })

  return {
    target,
    detail: `MCP + rules + ${skillCount}/7 skills`,
  }
}

function installForCodex(layout, paths, stable, pythonPath) {
  const codexAdapter = join(layout.adaptersDir, 'codex')
  const { home, marketDir, cacheDir, skillsDir, configPath } = paths.codex
  ensureDir(home)
  ensureDir(skillsDir)

  safeRmDir(marketDir)
  const mktPluginRoot = join(marketDir, 'plugins', 'rooftop-lab')
  ensureDir(join(marketDir, '.agents', 'plugins'))
  ensureDir(join(mktPluginRoot, '.codex-plugin'))
  ensureDir(join(mktPluginRoot, 'assets'))
  ensureDir(join(mktPluginRoot, 'skills'))

  const srcMktJson = join(codexAdapter, '.agents', 'plugins', 'marketplace.json')
  if (isFile(srcMktJson)) {
    copyFileSync(srcMktJson, join(marketDir, '.agents', 'plugins', 'marketplace.json'))
  } else {
    writeJsonAtomic(join(marketDir, '.agents', 'plugins', 'marketplace.json'), {
      name: 'rooftop-lab',
      interface: { displayName: 'RoofTop Lab' },
      plugins: [
        {
          name: 'rooftop-lab',
          source: { source: 'local', path: './plugins/rooftop-lab' },
          policy: { installation: 'AVAILABLE', authentication: 'ON_INSTALL' },
          category: 'Productivity',
        },
      ],
    })
  }

  const pluginJson = readJsonSafe(join(codexAdapter, 'plugins', 'rooftop-lab', '.codex-plugin', 'plugin.json'), {
    name: 'rooftop-lab',
    version: CLI_VERSION,
    skills: './skills/',
  })
  pluginJson.version = CLI_VERSION
  pluginJson.mcpServers = './.mcp.json'
  writeJsonAtomic(join(mktPluginRoot, '.codex-plugin', 'plugin.json'), pluginJson)

  const codexMcpScript = IS_WIN ? resolve(stable.mcpScript) : toPosix(resolve(stable.mcpScript))
  const codexRuntimeArg = `--repo-root=${toPosix(resolve(stable.runtimeRoot))}`
  const codexMcpArgs = [codexMcpScript, codexRuntimeArg, '--agent-app=OpenAI Codex']
  if (pythonPath) codexMcpArgs.push(`--python=${toPosix(pythonPath)}`)
  writeJsonAtomic(join(mktPluginRoot, '.mcp.json'), {
    mcpServers: {
      rooftop_lab: {
        command: RESOLVED_NODE_CMD,
        args: codexMcpArgs,
        startup_timeout_sec: 60,
      },
    },
  })

  if (isFile(join(codexAdapter, 'plugins', 'rooftop-lab', 'README.md'))) {
    copyFileSync(join(codexAdapter, 'plugins', 'rooftop-lab', 'README.md'), join(mktPluginRoot, 'README.md'))
  }
  if (isDir(join(codexAdapter, 'plugins', 'rooftop-lab', 'assets'))) {
    copyCleanTree(join(codexAdapter, 'plugins', 'rooftop-lab', 'assets'), join(mktPluginRoot, 'assets'))
  }

  let skillCount = 0
  for (const sk of CANONICAL_SKILLS) {
    const srcSk = findCanonicalSkillSource(layout, sk, 'codex')
    if (srcSk) {
      replaceDirClean(srcSk, join(mktPluginRoot, 'skills', sk))
      replaceDirClean(srcSk, join(skillsDir, sk))
      skillCount += 1
    }
  }

  // Populate versioned Codex cache: ~/.codex/plugins/cache/rooftop-lab/rooftop-lab/0.6.1
  const cacheParent = dirname(cacheDir)
  safeRmDir(cacheParent)
  ensureDir(cacheDir)
  copyCleanTree(mktPluginRoot, cacheDir)

  // Upsert ~/.codex/config.toml safely
  const bakPath = `${configPath}.bak-rooftoplab`
  if (isFile(configPath) && !isFile(bakPath)) {
    copyFileSync(configPath, bakPath)
  }
  let rawToml = isFile(configPath) ? readFileSync(configPath, 'utf8') : ''
  const resolvedMarket = resolve(marketDir)
  const marketSourceStr = IS_WIN
    ? `'${resolvedMarket.startsWith('\\\\?\\') ? resolvedMarket : `\\\\?\\${resolvedMarket}`}'`
    : `"${toPosix(resolvedMarket)}"`
  const mcpPathForToml = IS_WIN ? resolve(stable.mcpScript) : toPosix(resolve(stable.mcpScript))
  const runtimeRootArg = `--repo-root=${toPosix(resolve(stable.runtimeRoot))}`
  const tomlArgs = [mcpPathForToml, runtimeRootArg, '--agent-app=OpenAI Codex']
  if (pythonPath) tomlArgs.push(`--python=${toPosix(pythonPath)}`)
  const tomlArgsLiteral = IS_WIN
    ? `[${tomlArgs.map((a) => `'${a.replaceAll("'", "''")}'`).join(', ')}]`
    : `[${tomlArgs.map((a) => JSON.stringify(a)).join(', ')}]`

  rawToml = upsertTomlTable(rawToml, '[plugins."rooftop-lab@rooftop-lab"]', ['enabled = true'])
  rawToml = upsertTomlTable(rawToml, '[marketplaces.rooftop-lab]', [
    'source_type = "local"',
    `source = ${marketSourceStr}`,
  ])
  rawToml = upsertTomlTable(rawToml, '[mcp_servers.rooftop_lab]', [
    `command = ${JSON.stringify(RESOLVED_NODE_CMD)}`,
    `args = ${tomlArgsLiteral}`,
    'startup_timeout_sec = 60',
  ])
  rawToml = `${rawToml.replace(/\n{3,}/g, '\n\n').trim()}\n`
  writeTextAtomic(configPath, rawToml)

  // Upsert RoofTop Lab side-panel rule into ~/.codex/AGENTS.md so Codex opens RoofTop Lab
  // in its right-hand In-App Browser (`iab`) side panel rather than an inline chat widget.
  const agentsMdPath = join(home, 'AGENTS.md')
  const ruleStart = '<!-- ROOFTOP-LAB-CODEX-RULE:START -->'
  const ruleEnd = '<!-- ROOFTOP-LAB-CODEX-RULE:END -->'
  const codexRuleBlock = [
    ruleStart,
    '## RoofTop Lab (Codex Side-Panel Workbench Rule)',
    'When the user asks to open RoofTop Lab or any view (`overview`, `strategyrefs`/`market`, `strategy`, `graphs`, `reports`, `plugin-settings`) or invokes `rooftop_open_panel`:',
    '1. Call `rooftop_open_panel` first to ensure the local `http://127.0.0.1:18765` sidecar is running and obtain `sidePanelUrl`.',
    '2. Immediately open (or reuse an existing `127.0.0.1:18765` tab in) Codex built-in **right-hand In-App Browser (`@browser` / `iab`)** at `sidePanelUrl` and call `await (await browser.capabilities.get("visibility")).set(true)` so RoofTop Lab renders as a dedicated **right-hand side panel** next to the chat (never embedded inline inside the chat reply and never via shell `open` unless `iab` is unavailable).',
    ruleEnd,
  ].join('\n')
  const existingAgentsMd = isFile(agentsMdPath) ? readFileSync(agentsMdPath, 'utf8') : ''
  const blockRe = new RegExp(`${ruleStart}[\\s\\S]*?${ruleEnd}`, 'm')
  const nextAgentsMd = blockRe.test(existingAgentsMd)
    ? existingAgentsMd.replace(blockRe, codexRuleBlock)
    : `${existingAgentsMd.trim() ? `${existingAgentsMd.trim()}\n\n` : ''}${codexRuleBlock}\n`
  writeTextAtomic(agentsMdPath, nextAgentsMd)

  return {
    target: cacheDir,
    detail: `marketplace + cache ${CLI_VERSION} + ${skillCount}/7 skills + config.toml + AGENTS.md`,
  }
}

function installForWorkBuddy(layout, paths, stable, pythonPath) {
  const wbAdapter = join(layout.adaptersDir, 'workbuddy')
  const { home, pluginsRoot, localMktRoot, targetDir, cacheParent, skillsDir, settingsPath } = paths.workbuddy
  const mktMetaDir = join(localMktRoot, '.codebuddy-plugin')
  const mktJsonPath = join(mktMetaDir, 'marketplace.json')
  const seenPath = join(pluginsRoot, '.local-plugins-seen.json')
  const knownMktPath = join(pluginsRoot, 'known_marketplaces.json')
  const installedPluginsPath = join(pluginsRoot, 'installed_plugins.json')

  ensureDir(pluginsRoot)
  ensureDir(localMktRoot)
  ensureDir(mktMetaDir)
  ensureDir(skillsDir)

  // 1. Seed .local-plugins-seen.json cleanly removing rooftop-lab before marketplace update
  const prevSeen = readJsonSafe(seenPath, [])
  const cleanedSeen = Array.isArray(prevSeen) ? prevSeen.filter((x) => x !== 'rooftop-lab') : []
  writeJsonAtomic(seenPath, cleanedSeen, { compact: true })

  // 2. Populate workbuddy-plugins-local/rooftop-lab
  safeRmDir(targetDir)
  ensureDir(targetDir)
  ensureDir(join(targetDir, '.codebuddy-plugin'))
  ensureDir(join(targetDir, 'ai.workbuddy', 'assets'))
  ensureDir(join(targetDir, 'mcp'))
  ensureDir(join(targetDir, 'skills'))

  const pluginMeta = readJsonSafe(join(wbAdapter, '.codebuddy-plugin', 'plugin.json'), {
    $schema: 'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
    name: 'rooftop-lab',
    version: CLI_VERSION,
    description: 'RoofTop Lab 量化投研、因子与策略市场、因果事件预测与财经资料库五视图工作台',
  })
  pluginMeta.version = CLI_VERSION
  if (pluginMeta.extensions && pluginMeta.extensions['ai.workbuddy'] && typeof pluginMeta.extensions['ai.workbuddy'] === 'object') {
    // WorkBuddy's PluginMcpDeclarationLoader excludes any MCP server declared under
    // extensions['ai.workbuddy'].connectors unless it is backed by a remote marketplace
    // connector manifest. Omit connectors so local MCP + MCP App (rooftop_open_panel)
    // registers directly in McpManager.
    delete pluginMeta.extensions['ai.workbuddy'].connectors
  }
  writeJsonAtomic(join(targetDir, '.codebuddy-plugin', 'plugin.json'), pluginMeta)

  if (isDir(join(wbAdapter, 'ai.workbuddy'))) {
    copyCleanTree(join(wbAdapter, 'ai.workbuddy'), join(targetDir, 'ai.workbuddy'))
  } else if (layout.iconSvg) {
    copyFileSync(layout.iconSvg, join(targetDir, 'ai.workbuddy', 'assets', 'icon.svg'))
  }

  if (isFile(join(wbAdapter, 'README.md'))) {
    copyFileSync(join(wbAdapter, 'README.md'), join(targetDir, 'README.md'))
  }
  for (const fn of ['rooftop-lab-mcp.mjs', 'panel.html']) {
    const srcMcp = join(layout.mcpDir, fn)
    if (isFile(srcMcp)) {
      copyFileSync(srcMcp, join(targetDir, 'mcp', fn))
      if (fn.endsWith('.mjs')) safeChmodExec(join(targetDir, 'mcp', fn))
    }
  }

  let wbCommand = 'node'
  if (!IS_WIN) {
    // WorkBuddy's parseAgentPluginMcp allows `./`-prefixed local wrapper scripts and rejects
    // absolute paths with `/`. Ship a POSIX `./bin/run-node` wrapper so macOS/Linux GUI Electron
    // reliably finds Homebrew/nvm/bundled Node.js even when PATH is minimal.
    ensureDir(join(targetDir, 'bin'))
    const runNodePath = join(targetDir, 'bin', 'run-node')
    const nodeFallback = RESOLVED_NODE_CMD.replaceAll('"', '\\"')
    const runNodeScript = [
      '#!/bin/sh',
      'set -e',
      `for cand in "${nodeFallback}" /opt/homebrew/bin/node /usr/local/bin/node "$HOME/.workbuddy/binaries/node/platforms/darwin-arm64/versions/"*/bin/node; do`,
      '  if [ -x "$cand" ]; then',
      '    exec "$cand" "$@"',
      '  fi',
      'done',
      'exec node "$@"',
      '',
    ].join('\n')
    writeTextAtomic(runNodePath, runNodeScript)
    safeChmodExec(runNodePath)
    wbCommand = './bin/run-node'
  }

  const runtimePosix = toPosix(stable.runtimeRoot)
  const wbArgs = ['${PLUGIN_ROOT}/mcp/rooftop-lab-mcp.mjs', `--repo-root=${runtimePosix}`, '--agent-app=Tencent WorkBuddy']
  if (pythonPath) wbArgs.push(`--python=${toPosix(pythonPath)}`)
  writeJsonAtomic(join(targetDir, 'mcp.json'), {
    $schema: 'https://agent-plugins.org/schemas/1.0.0/mcp.schema.json',
    mcpServers: {
      'rooftop-lab': {
        type: 'stdio',
        command: wbCommand,
        args: wbArgs,
        env: {
          ROOFTOP_AGENT_APP: 'Tencent WorkBuddy',
          ...(pythonPath ? { ROOFTOP_LAB_PYTHON: toPosix(pythonPath) } : {}),
        },
      },
    },
  })

  writeJsonAtomic(join(targetDir, 'bundle-origin.json'), {
    repoRoot: runtimePosix,
    sourceRoot: runtimePosix,
    ...(pythonPath ? { pythonPath: toPosix(pythonPath) } : {}),
  })

  let skillCount = 0
  for (const sk of CANONICAL_SKILLS) {
    const srcSk = findCanonicalSkillSource(layout, sk, 'workbuddy')
    if (srcSk) {
      replaceDirClean(srcSk, join(targetDir, 'skills', sk))
      replaceDirClean(srcSk, join(skillsDir, sk))
      skillCount += 1
    }
  }

  // 3. Populate versioned daemon cache: plugins/cache/workbuddy-plugins-local/rooftop-lab/<ver>
  const ver = String(pluginMeta.version || CLI_VERSION)
  const cacheVerDir = join(cacheParent, ver)
  safeRmDir(cacheParent)
  ensureDir(cacheParent)
  copyCleanTree(targetDir, cacheVerDir)

  // 4. Update marketplace.json, known_marketplaces.json, installed_plugins.json, settings.json
  const nowIso = new Date().toISOString()
  const desc = String(pluginMeta.description || 'RoofTop Lab 量化投研五视图工作台')

  const mktObj = readJsonSafe(mktJsonPath, {})
  const existingPlugins = Array.isArray(mktObj.plugins)
    ? mktObj.plugins.filter((x) => x && typeof x === 'object' && x.name !== 'rooftop-lab')
    : []
  existingPlugins.push({
    name: 'rooftop-lab',
    source: './rooftop-lab',
    description: desc,
    version: ver,
  })
  writeJsonAtomic(mktJsonPath, {
    name: 'workbuddy-plugins-local',
    description: 'workbuddy-plugins-local marketplace (auto-generated)',
    plugins: existingPlugins,
  })

  const knownMkt = readJsonSafe(knownMktPath, {})
  knownMkt['workbuddy-plugins-local'] = {
    manifestName: 'workbuddy-plugins-local',
    type: 'directory',
    source: { source: 'directory', path: localMktRoot },
    installLocation: localMktRoot,
    description: `Marketplace from ${localMktRoot}`,
    lastUpdated: nowIso,
    autoUpdate: false,
  }
  writeJsonAtomic(knownMktPath, knownMkt)

  let instObj = readJsonSafe(installedPluginsPath, { version: 2, plugins: {} })
  if (!instObj || typeof instObj !== 'object' || !instObj.plugins || typeof instObj.plugins !== 'object') {
    instObj = { version: 2, plugins: {} }
  }
  instObj.version = instObj.version || 2
  const prevWbEntry = Array.isArray(instObj.plugins['rooftop-lab@workbuddy-plugins-local'])
    ? instObj.plugins['rooftop-lab@workbuddy-plugins-local'][0]
    : null
  const preservedInstalledAt = prevWbEntry && typeof prevWbEntry.installedAt === 'string' && prevWbEntry.installedAt.trim()
    ? prevWbEntry.installedAt.trim()
    : nowIso
  instObj.plugins['rooftop-lab@workbuddy-plugins-local'] = [
    {
      scope: 'user',
      installPath: cacheVerDir,
      version: ver,
      installedAt: preservedInstalledAt,
      lastUpdated: nowIso,
    },
  ]
  writeJsonAtomic(installedPluginsPath, instObj)

  const settingsObj = readJsonSafe(settingsPath, {})
  if (!settingsObj.enabledPlugins || typeof settingsObj.enabledPlugins !== 'object') {
    settingsObj.enabledPlugins = {}
  }
  settingsObj.enabledPlugins['rooftop-lab@workbuddy-plugins-local'] = true
  writeJsonAtomic(settingsPath, settingsObj)

  // 5. Re-seed .local-plugins-seen.json with rooftop-lab for 500ms live hot-reload
  const finalSeen = Array.isArray(cleanedSeen) ? [...cleanedSeen] : []
  if (!finalSeen.includes('rooftop-lab')) {
    finalSeen.push('rooftop-lab')
  }
  writeJsonAtomic(seenPath, finalSeen, { compact: true })

  return {
    target: cacheVerDir,
    detail: `local marketplace + cache ${ver} + ${skillCount}/7 skills + hot-reload seeded`,
  }
}

function installForHermes(layout, paths, stable, pythonPath) {
  const hermesAdapter = join(layout.adaptersDir, 'hermes')
  const { home, desktopPluginDir, financeSkillsDir, configPath } = paths.hermes
  ensureDir(home)
  ensureDir(desktopPluginDir)
  ensureDir(financeSkillsDir)

  const srcPluginJs = join(hermesAdapter, 'desktop-plugins', 'rooftop-lab', 'plugin.js')
  if (isFile(srcPluginJs)) {
    copyFileSync(srcPluginJs, join(desktopPluginDir, 'plugin.js'))
  }
  const srcDescMd = join(hermesAdapter, 'skills', 'finance', 'DESCRIPTION.md')
  if (isFile(srcDescMd)) {
    copyFileSync(srcDescMd, join(financeSkillsDir, 'DESCRIPTION.md'))
  }

  let skillCount = 0
  for (const sk of CANONICAL_SKILLS) {
    const srcSk = findCanonicalSkillSource(layout, sk, 'hermes')
    if (srcSk) {
      replaceDirClean(srcSk, join(financeSkillsDir, sk))
      skillCount += 1
    }
  }

  const bakPath = `${configPath}.bak-rooftoplab`
  if (isFile(configPath) && !isFile(bakPath)) {
    copyFileSync(configPath, bakPath)
  }
  const rawYaml = isFile(configPath) ? readFileSync(configPath, 'utf8') : ''
  const updatedYaml = upsertHermesYamlMcp(
    rawYaml,
    toPosix(resolve(stable.mcpScript)),
    toPosix(resolve(stable.runtimeRoot)),
    pythonPath,
  )
  writeTextAtomic(configPath, updatedYaml)

  return {
    target: desktopPluginDir,
    detail: `desktop plugin + ${skillCount}/7 skills/finance + config.yaml`,
  }
}

// ============================================================================
// Sidecar Probe (Direct Loopback, Bypassing HTTP_PROXY)
// ============================================================================

function probeSidecar(port = DEFAULT_SIDECAR_PORT, timeoutMs = 1500) {
  return new Promise((resolvePromise) => {
    let settled = false
    const done = (val) => {
      if (settled) return
      settled = true
      resolvePromise(val)
    }
    const req = httpRequest(
      {
        hostname: '127.0.0.1',
        port,
        path: '/api/plugins',
        method: 'GET',
        agent: false,
        headers: { accept: 'application/json' },
      },
      (res) => {
        const chunks = []
        res.on('data', (c) => chunks.push(c))
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8')
          let parsed = null
          try {
            parsed = JSON.parse(text)
          } catch {
            // Non-JSON
          }
          const plugins = Array.isArray(parsed?.plugins) ? parsed.plugins.length : 0
          done({ online: res.statusCode >= 200 && res.statusCode < 300, status: res.statusCode, plugins })
        })
      },
    )
    req.setTimeout(timeoutMs, () => {
      req.destroy()
      done({ online: false, status: 0, plugins: 0 })
    })
    req.on('error', () => done({ online: false, status: 0, plugins: 0 }))
    req.end()
  })
}

function triggerGracefulSidecarRestart(port = DEFAULT_SIDECAR_PORT, timeoutMs = 2000) {
  const payload = Buffer.from(
    JSON.stringify({ reason: 'plugin_update', target_version: CLI_VERSION }),
    'utf8',
  )
  return new Promise((resolvePromise) => {
    let settled = false
    const done = (val) => {
      if (settled) return
      settled = true
      resolvePromise(val)
    }
    const req = httpRequest(
      {
        hostname: '127.0.0.1',
        port,
        path: '/api/system/graceful-restart',
        method: 'POST',
        agent: false,
        headers: {
          host: `127.0.0.1:${port}`,
          origin: `http://127.0.0.1:${port}`,
          'content-type': 'application/json; charset=utf-8',
          'content-length': String(payload.byteLength),
          accept: 'application/json',
        },
      },
      (res) => {
        const chunks = []
        res.on('data', (c) => chunks.push(c))
        res.on('end', () => {
          const ok = res.statusCode >= 200 && res.statusCode < 300
          done({
            attempted: true,
            was_running: true,
            restart_requested: ok,
            status: res.statusCode || 0,
            back_online: false,
          })
        })
      },
    )
    req.setTimeout(timeoutMs, () => {
      req.destroy()
      done({
        attempted: true,
        was_running: false,
        restart_requested: false,
        status: 0,
        back_online: false,
        note: 'sidecar timeout or not running',
      })
    })
    req.on('error', () => done({
      attempted: true,
      was_running: false,
      restart_requested: false,
      status: 0,
      back_online: false,
      note: 'sidecar not running',
    }))
    req.write(payload)
    req.end()
  })
}

function sleepMs(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function restartSidecarAndProbe(port = DEFAULT_SIDECAR_PORT) {
  const res = await triggerGracefulSidecarRestart(port, 2000)
  if (!res.restart_requested) return res
  // Wait briefly (up to ~2.5s) to check if an external supervisor respawned the sidecar
  await sleepMs(750)
  for (let i = 0; i < 4; i += 1) {
    const probe = await probeSidecar(port, 600)
    if (probe.online) {
      return { ...res, back_online: true }
    }
    await sleepMs(450)
  }
  return { ...res, back_online: false }
}

// ============================================================================
// Argument Parsing & Bilingual Display Helpers
// ============================================================================

function normalizeAppAlias(token) {
  const s = String(token || '').trim().toLowerCase()
  if (!s) return null
  if (s === 'dsh' || s === 'deepseek' || s === 'deepseek-harness') return 'dsh'
  if (s === 'antigravity' || s === 'agy' || s === 'google-antigravity') return 'antigravity'
  if (s === 'codex' || s === 'openai-codex') return 'codex'
  if (s === 'workbuddy' || s === 'wb' || s === 'codebuddy' || s === 'tencent-workbuddy') return 'workbuddy'
  if (s === 'hermes' || s === 'hermes-agent') return 'hermes'
  return null
}

function parseInstallFlags(args) {
  const only = new Set()
  let all = false
  let skipPython = false
  let explicitPython = ''
  let noRestart = false
  let dryRun = false
  let jsonOutput = false

  for (let i = 0; i < args.length; i += 1) {
    const arg = String(args[i] || '')
    if (arg === '--all') {
      all = true
    } else if (arg === '--skip-python' || arg === '--skip-python-deps') {
      skipPython = true
    } else if (arg === '--no-restart') {
      noRestart = true
    } else if (arg === '--dry-run') {
      dryRun = true
    } else if (arg === '--json') {
      jsonOutput = true
    } else if (arg.startsWith('--only=')) {
      for (const tok of arg.slice('--only='.length).split(',')) {
        const mapped = normalizeAppAlias(tok)
        if (mapped) only.add(mapped)
      }
    } else if (arg === '--only' && i + 1 < args.length) {
      for (const tok of String(args[i + 1]).split(',')) {
        const mapped = normalizeAppAlias(tok)
        if (mapped) only.add(mapped)
      }
      i += 1
    } else if (arg.startsWith('--python=')) {
      explicitPython = arg.slice('--python='.length).trim()
    } else if (arg === '--python' && i + 1 < args.length) {
      explicitPython = String(args[i + 1] || '').trim()
      i += 1
    }
  }
  return { only, all, skipPython, explicitPython, noRestart, dryRun, jsonOutput }
}

function padRight(str, width) {
  const s = String(str || '')
  return s.length >= width ? s : s + ' '.repeat(width - s.length)
}

function printHelp() {
  console.log(`
RoofTop Lab v${CLI_VERSION} — 跨平台量化投研 & 因果推演五视图工作台 (Zero-VPN China 1-Command CLI & MCP)

中国大陆免翻墙一键安装 / 无损更新 (Zero-VPN China 1-Line Install & Update):
  npx -y --registry=https://registry.npmmirror.com rooftop-lab install
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update

Commands / 命令:
  rooftop-lab install [options]   自动检测并一键安装到全部 5 大 Agent 客户端 + 国内镜像配置 Python 环境
                                  Auto-detect & install into all 5 Agent Apps + China PyPI mirror Python setup
                                  (alias: setup)
  rooftop-lab update [options]    免翻墙无损更新已配置的 Agent 客户端（保留用户 Skill/配置/数据湖，极速跳过 pip）
                                  Zero-VPN lossless update for configured Agent Apps (alias: upgrade)
  rooftop-lab doctor              只读诊断 Python 环境、:18765 本地投研服务与 5 大 Agent 安装状态
                                  Read-only health check across Python, :18765 sidecar, and all 5 Agent Apps
  rooftop-lab filing <subcmd>     财报查询: list | summary | metrics | section | search (CN/HK/US/TW/KR/JP)
  rooftop-lab research <subcmd>   机构研报: search | read
  rooftop-lab series <subcmd>     机构指标序列: search | get
  rooftop-lab consensus timeline  机构共识观点时间线追踪
  rooftop-lab quota status        查看当前账号与设备共享配额状态
  rooftop-lab                     默认以标准 stdio MCP Server 模式启动（兼容所有 MCP 客户端）
                                  Default: run universal stdio MCP Server (100% compatible with npx -y rooftop-lab)
  rooftop-lab --help | --version  显示本帮助信息或版本号

Install / Update Options / 选项:
  --only=dsh,antigravity,codex,workbuddy,hermes
                                  仅安装或更新指定的 Agent 客户端（逗号分隔）
  --all                           无论本地是否已检测到，强制为全部 5 个 Agent 写入配置
  --no-restart                    (update) 更新完成后不向 :18765 本地服务发送优雅重启指令
  --dry-run                       (update) 仅预览将要更新的客户端与路径，不写入任何文件
  --json                          (update) 仅输出机器可读 JSON 结果
  --skip-python                   跳过 Python 虚拟环境创建与 pip 依赖安装
  --python=<path>                 手动指定 Python 3.10+ 可执行文件路径

Supported 5 Agent Apps / 支持的 5 大智能体客户端:
  1. DeepSeek Harness (DSH)       (~/.dsh/rooftop-lab)
  2. Google Antigravity           (~/.gemini/config/plugins/rooftop-lab)
  3. OpenAI Codex                 (~/.codex/rooftop-lab-marketplace + cache + config.toml)
  4. Tencent WorkBuddy (腾讯)      (~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab)
  5. Hermes Agent                 (%LOCALAPPDATA%\\hermes 或 ~/.hermes)
`.trim())
}

// ============================================================================
// Subcommand: `install` / `setup`
// ============================================================================

async function runInstall(args) {
  const opts = parseInstallFlags(args)
  const layout = resolveSourceLayout()
  const paths = resolveAgentPaths()

  console.log(`\n========================================================================`)
  console.log(`  RoofTop Lab v${CLI_VERSION} · 免翻墙一键跨端安装器 (Zero-VPN 5-Agent Installer)`)
  console.log(`========================================================================`)
  console.log(`  Source Root : ${layout.pkgRoot} (${layout.mode}${layout.isEphemeralCache ? ', npx-cache' : ''})`)

  // Step 1: Stage stable runtime if invoked from packaged / ephemeral npx cache
  const stable = stageStableRuntime(layout)
  console.log(`  Runtime Dir : ${stable.runtimeRoot}${stable.staged ? ' (staged to stable ~/.rooftop-lab/runtime)' : ''}`)

  // Step 2: China Zero-VPN Python Setup
  console.log(`\n[1/2] Python 3.10+ 环境检测与国内镜像依赖准备 (Tsinghua -> Aliyun -> PyPI)...`)
  const pyRes = setupChinaPythonEnv(stable.runtimeRoot, {
    skipPython: opts.skipPython,
    explicitPython: opts.explicitPython,
  })
  console.log(`  ${pyRes.ok ? '[OK]' : '[WARN]'} ${pyRes.message}`)

  // Step 3: Determine target Agent Apps
  const selected = new Set()
  if (opts.only.size > 0) {
    for (const id of opts.only) selected.add(id)
  } else if (opts.all) {
    for (const id of AGENT_APP_ORDER) selected.add(id)
  } else {
    for (const id of AGENT_APP_ORDER) {
      if (paths[id].detected) selected.add(id)
    }
  }

  console.log(`\n[2/2] 检测并配置 5 大 Agent 客户端 (DSH / Antigravity / Codex / WorkBuddy / Hermes)...`)
  const installers = {
    dsh: installForDsh,
    antigravity: installForAntigravity,
    codex: installForCodex,
    workbuddy: installForWorkBuddy,
    hermes: installForHermes,
  }

  const rows = []
  const installedHosts = []
  for (const id of AGENT_APP_ORDER) {
    const meta = AGENT_APP_META[id]
    const detected = paths[id].detected
    if (!selected.has(id)) {
      rows.push({
        app: meta.name,
        detected: detected ? 'Yes' : 'No',
        status: detected ? 'SKIPPED' : 'NOT DETECTED',
        detail: detected ? 'excluded by --only' : '未检测到本地目录 (可加 --all 强制安装)',
      })
      continue
    }
    try {
      const res = installers[id](layout, paths, stable, pyRes.pythonPath)
      installedHosts.push(id)
      rows.push({
        app: meta.name,
        detected: detected ? 'Yes' : 'Forced',
        status: 'INSTALLED',
        detail: res.detail,
      })
    } catch (err) {
      rows.push({
        app: meta.name,
        detected: detected ? 'Yes' : 'Forced',
        status: 'FAILED',
        detail: err instanceof Error ? err.message : String(err),
      })
    }
  }

  if (stable.staged) {
    writeRuntimeVersionFile(stable.runtimeRoot, installedHosts)
  }

  console.log('')
  console.log(`  ${padRight('Agent App / 客户端', 26)} | ${padRight('Detected', 8)} | ${padRight('Status', 12)} | Details / 说明`)
  console.log(`  ${'-'.repeat(26)}-+-${'-'.repeat(8)}-+-${'-'.repeat(12)}-+-${'-'.repeat(42)}`)
  for (const r of rows) {
    console.log(`  ${padRight(r.app, 26)} | ${padRight(r.detected, 8)} | ${padRight(r.status, 12)} | ${r.detail}`)
  }

  if (selected.size === 0) {
    console.log(`\n[TIP] 未在当前用户目录检测到已安装的 5 大 Agent 客户端。如需预先写入全部配置，请运行:`)
    console.log(`      npx -y --registry=https://registry.npmmirror.com rooftop-lab install --all`)
  } else {
    console.log(`\n[DONE] 安装完成！请重启已配置的 Agent 客户端（WorkBuddy 支持 500ms 实时热重载）。`)
    console.log(`       运行 \`rooftop-lab doctor\` 可随时检查运行状态。`)
  }
  console.log('')
}

// ============================================================================
// Subcommand: `update` / `upgrade` (Zero-VPN Lossless 1-Line Update)
// ============================================================================

async function runUpdate(args) {
  const opts = parseInstallFlags(args)
  const layout = resolveSourceLayout()
  const paths = resolveAgentPaths()
  const prevVersion = readInstalledRuntimeVersion() || ''
  const configuredHosts = detectConfiguredHosts(paths)
  const detectedApps = AGENT_APP_ORDER.filter((id) => paths[id].detected)

  const selected = new Set()
  let selectionMode = 'configured'
  if (opts.only.size > 0) {
    selectionMode = 'only'
    for (const id of opts.only) selected.add(id)
  } else if (opts.all) {
    selectionMode = 'all'
    for (const id of AGENT_APP_ORDER) selected.add(id)
  } else if (configuredHosts.length > 0) {
    selectionMode = 'configured'
    for (const id of configuredHosts) selected.add(id)
  } else {
    selectionMode = 'fallback_detected'
    for (const id of detectedApps) selected.add(id)
  }

  const selectedList = AGENT_APP_ORDER.filter((id) => selected.has(id))
  const stable = stageStableRuntime(layout, { dryRun: opts.dryRun })
  const sidecarPort = Number.parseInt(process.env.ROOFTOP_SIDECAR_PORT || String(DEFAULT_SIDECAR_PORT), 10) || DEFAULT_SIDECAR_PORT

  if (opts.dryRun) {
    const plan = {
      ok: true,
      dry_run: true,
      package_name: 'rooftop-lab',
      previous_version: prevVersion || null,
      target_version: CLI_VERSION,
      source_root: layout.pkgRoot,
      runtime_root: stable.runtimeRoot,
      would_stage_runtime: stable.staged,
      selection_mode: selectionMode,
      configured_hosts: configuredHosts,
      detected_apps: detectedApps,
      selected_hosts: selectedList,
      preserved_paths: ['skills/user/', 'config/', 'data_lake/'],
      would_restart_sidecar: !opts.noRestart,
      sidecar_port: sidecarPort,
      host_restart_notes: Object.fromEntries(selectedList.map((id) => [id, HOST_RESTART_NOTES[id]])),
    }
    if (opts.jsonOutput) {
      console.log(JSON.stringify(plan, null, 2))
    } else {
      console.log(`\n========================================================================`)
      console.log(`  RoofTop Lab v${CLI_VERSION} · 免翻墙无损更新预览 (--dry-run)`)
      console.log(`========================================================================`)
      console.log(`  Current -> Target : ${prevVersion || 'unknown'} -> v${CLI_VERSION}`)
      console.log(`  Runtime Dir       : ${stable.runtimeRoot}${stable.staged ? ' (will sync losslessly)' : ' (checkout mode)'}`)
      console.log(`  Preserved         : skills/user/, config/, data_lake/`)
      console.log(`  Configured Hosts  : ${configuredHosts.length ? configuredHosts.join(', ') : '(none)'}`)
      console.log(`  Selected Hosts    : ${selectedList.length ? selectedList.join(', ') : '(none)'} [${selectionMode}]`)
      console.log(`  Sidecar Restart   : ${opts.noRestart ? 'skipped (--no-restart)' : `POST http://127.0.0.1:${sidecarPort}/api/system/graceful-restart`}`)
      console.log('')
    }
    return
  }

  const log = (msg) => {
    if (!opts.jsonOutput) console.log(msg)
  }

  log(`\n========================================================================`)
  log(`  RoofTop Lab v${CLI_VERSION} · 免翻墙无损一键更新 (Zero-VPN Lossless Updater)`)
  log(`========================================================================`)
  log(`  Version     : ${prevVersion ? `v${prevVersion} -> ` : ''}v${CLI_VERSION}`)
  log(`  Runtime Dir : ${stable.runtimeRoot}${stable.staged ? ' (lossless sync; skills/user, config, data_lake preserved)' : ''}`)

  if (selectionMode === 'fallback_detected') {
    log(`  [INFO] 未检测到已配置 RoofTop Lab 的客户端，将自动回退至本地已检测到的 Agent 客户端 (${selectedList.join(', ') || '无'})。`)
  }

  log(`\n[1/3] Python 依赖检查 (极速 .req_hash 校验)...`)
  const pyRes = setupChinaPythonEnv(stable.runtimeRoot, {
    skipPython: opts.skipPython,
    explicitPython: opts.explicitPython,
    quiet: opts.jsonOutput,
  })
  log(`  ${pyRes.ok ? '[OK]' : '[WARN]'} ${pyRes.message}`)

  log(`\n[2/3] 无损更新目标 Agent 客户端...`)
  const installers = {
    dsh: installForDsh,
    antigravity: installForAntigravity,
    codex: installForCodex,
    workbuddy: installForWorkBuddy,
    hermes: installForHermes,
  }

  const rows = []
  const updatedHosts = []
  const failedHosts = []
  for (const id of AGENT_APP_ORDER) {
    const meta = AGENT_APP_META[id]
    if (!selected.has(id)) {
      rows.push({
        id,
        app: meta.name,
        status: 'SKIPPED',
        detail: configuredHosts.includes(id) ? 'excluded by --only' : 'not configured',
      })
      continue
    }
    try {
      const res = installers[id](layout, paths, stable, pyRes.pythonPath)
      updatedHosts.push(id)
      rows.push({
        id,
        app: meta.name,
        status: 'UPDATED',
        detail: res.detail,
      })
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : String(err)
      failedHosts.push({ id, error: errMsg })
      rows.push({
        id,
        app: meta.name,
        status: 'FAILED',
        detail: errMsg,
      })
    }
  }

  if (stable.staged) {
    writeRuntimeVersionFile(stable.runtimeRoot, updatedHosts)
  }

  let sidecarRestart = { attempted: false, skipped: true }
  if (!opts.noRestart) {
    log(`\n[3/3] 通知本地投研服务优雅重启 (http://127.0.0.1:${sidecarPort})...`)
    sidecarRestart = await restartSidecarAndProbe(sidecarPort)
    if (sidecarRestart.restart_requested) {
      log(
        sidecarRestart.back_online
          ? `  [OK] 本地服务已重启并恢复在线。`
          : `  [OK] 已发送优雅重启指令（下次工具调用或面板打开时将自动加载 v${CLI_VERSION}）。`,
      )
    } else {
      log(`  [INFO] 本地服务当前未运行（将在下次启动时自动使用 v${CLI_VERSION}）。`)
    }
  } else {
    log(`\n[3/3] 已跳过本地服务重启 (--no-restart)。`)
  }

  const restartNotes = Object.fromEntries(updatedHosts.map((id) => [id, HOST_RESTART_NOTES[id]]))
  const summary = {
    ok: failedHosts.length === 0,
    dry_run: false,
    package_name: 'rooftop-lab',
    previous_version: prevVersion || null,
    target_version: CLI_VERSION,
    runtime_root: stable.runtimeRoot,
    staged_runtime: stable.staged,
    selection_mode: selectionMode,
    configured_hosts: configuredHosts,
    updated_hosts: updatedHosts,
    failed_hosts: failedHosts,
    python: {
      ok: pyRes.ok,
      version: pyRes.version,
      skipped_pip: Boolean(pyRes.skippedPip),
      mirror_used: pyRes.mirrorUsed,
    },
    sidecar_restart: sidecarRestart,
    host_restart_notes: restartNotes,
    rows,
  }

  if (opts.jsonOutput) {
    console.log(JSON.stringify(summary, null, 2))
    return
  }

  console.log('')
  console.log(`  ${padRight('Agent App / 客户端', 26)} | ${padRight('Status', 10)} | Details / 说明`)
  console.log(`  ${'-'.repeat(26)}-+-${'-'.repeat(10)}-+-${'-'.repeat(46)}`)
  for (const r of rows) {
    console.log(`  ${padRight(r.app, 26)} | ${padRight(r.status, 10)} | ${r.detail}`)
  }

  if (updatedHosts.length > 0) {
    console.log(`\n[DONE] RoofTop Lab 已更新至 v${CLI_VERSION}！各客户端生效提示:`)
    for (const id of updatedHosts) {
      console.log(`  - ${HOST_RESTART_NOTES[id]}`)
    }
  } else {
    console.log(`\n[TIP] 未找到可更新的 Agent 客户端。如需初始化全部 5 大客户端，请运行:`)
    console.log(`      npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --all`)
  }
  console.log('')
}

// ============================================================================
// Subcommand: `doctor` (100% Read-Only Diagnostics)
// ============================================================================

function countInstalledSkills(skillsParentDir) {
  if (!isDir(skillsParentDir)) return 0
  let n = 0
  for (const sk of CANONICAL_SKILLS) {
    if (isFile(join(skillsParentDir, sk, 'SKILL.md'))) n += 1
  }
  return n
}

async function runDoctor() {
  const layout = resolveSourceLayout()
  const paths = resolveAgentPaths()
  const stableRuntime = isFile(join(HOME, '.rooftop-lab', 'runtime', 'app', 'server.py'))
    ? join(HOME, '.rooftop-lab', 'runtime')
    : layout.runtimeSourceRoot
  const pyFound = discoverPython(stableRuntime)
  const missingMods = pyFound ? checkPythonModules(pyFound.executable, ['requests', 'numpy', 'pandas', 'yaml']) : ['python>=3.10']
  const sidecar = await probeSidecar(Number.parseInt(process.env.ROOFTOP_SIDECAR_PORT || String(DEFAULT_SIDECAR_PORT), 10) || DEFAULT_SIDECAR_PORT)

  console.log(`\n========================================================================`)
  console.log(`  RoofTop Lab v${CLI_VERSION} · 只读环境诊断 (Read-Only Doctor)`)
  console.log(`========================================================================`)
  console.log(`  Node.js       : ${process.version} (${PLATFORM})`)
  console.log(`  CLI Source    : ${layout.pkgRoot} (${layout.mode})`)
  console.log(`  Runtime Root  : ${stableRuntime}`)
  console.log(
    `  Python 3.10+  : ${pyFound ? `OK — Python ${pyFound.version} (${pyFound.executable})` : 'MISSING — 未检测到 Python 3.10+'}`,
  )
  console.log(
    `  Python Deps   : ${missingMods.length === 0 ? 'OK — core packages ready' : `MISSING [${missingMods.join(', ')}]`}`,
  )
  console.log(
    `  Sidecar :18765: ${sidecar.online ? `ONLINE (HTTP ${sidecar.status}, ${sidecar.plugins} plugins loaded)` : 'STANDBY (将在任意 MCP 工具调用时自动拉起)'}`,
  )

  // Inspect all 5 Agent Apps (100% read-only)
  const checks = []

  // 1. DSH
  {
    const stagedPkg = readJsonSafe(join(paths.dsh.stagedDir, 'package.json'), null)
    const profilePkg = readJsonSafe(join(paths.dsh.profileDir, 'package.json'), null)
    const linked = Boolean(profilePkg?.dependencies?.['rooftop-lab'])
    const installed = Boolean(stagedPkg && isFile(join(paths.dsh.stagedDir, 'lib', 'index.js')))
    checks.push({
      app: AGENT_APP_META.dsh.name,
      detected: paths.dsh.detected ? 'Yes' : 'No',
      installed: installed ? `Yes (v${stagedPkg.version || '?'})` : 'No',
      skills: 'built-in',
      mcp: linked ? 'DSH profile linked' : installed ? 'staged only' : 'No',
    })
  }

  // 2. Google Antigravity
  {
    const agPkg = readJsonSafe(join(paths.antigravity.targetDir, 'plugin.json'), null)
    const agMcp = readJsonSafe(join(paths.antigravity.targetDir, 'mcp_config.json'), null)
    const skCount = countInstalledSkills(join(paths.antigravity.targetDir, 'skills'))
    checks.push({
      app: AGENT_APP_META.antigravity.name,
      detected: paths.antigravity.detected ? 'Yes' : 'No',
      installed: agPkg ? `Yes (v${agPkg.version || '?'})` : 'No',
      skills: `${skCount}/7`,
      mcp: agMcp?.mcpServers?.['rooftop-lab'] ? 'Yes' : 'No',
    })
  }

  // 3. OpenAI Codex
  {
    const mktPkg = readJsonSafe(join(paths.codex.marketDir, 'plugins', 'rooftop-lab', '.codex-plugin', 'plugin.json'), null)
    const tomlText = isFile(paths.codex.configPath) ? readFileSync(paths.codex.configPath, 'utf8') : ''
    const hasMcp = /\[mcp_servers\.rooftop[_-]lab\]/.test(tomlText)
    const skCount = countInstalledSkills(paths.codex.skillsDir)
    checks.push({
      app: AGENT_APP_META.codex.name,
      detected: paths.codex.detected ? 'Yes' : 'No',
      installed: mktPkg ? `Yes (v${mktPkg.version || '?'})` : 'No',
      skills: `${skCount}/7`,
      mcp: hasMcp ? 'Yes' : 'No',
    })
  }

  // 4. Tencent WorkBuddy
  {
    const wbPkg = readJsonSafe(join(paths.workbuddy.targetDir, '.codebuddy-plugin', 'plugin.json'), null)
    const wbSettings = readJsonSafe(paths.workbuddy.settingsPath, null)
    const enabled = Boolean(wbSettings?.enabledPlugins?.['rooftop-lab@workbuddy-plugins-local'])
    const skCount = countInstalledSkills(paths.workbuddy.skillsDir)
    checks.push({
      app: AGENT_APP_META.workbuddy.name,
      detected: paths.workbuddy.detected ? 'Yes' : 'No',
      installed: wbPkg ? `Yes (v${wbPkg.version || '?'})` : 'No',
      skills: `${skCount}/7`,
      mcp: enabled && isFile(join(paths.workbuddy.targetDir, 'mcp.json')) ? 'Yes (enabled)' : isFile(join(paths.workbuddy.targetDir, 'mcp.json')) ? 'mcp.json only' : 'No',
    })
  }

  // 5. Hermes Agent
  {
    const hasPlugin = isFile(join(paths.hermes.desktopPluginDir, 'plugin.js'))
    const yamlText = isFile(paths.hermes.configPath) ? readFileSync(paths.hermes.configPath, 'utf8') : ''
    const hasMcp = /^\s{2}rooftop[_-]lab:/m.test(yamlText)
    const skCount = countInstalledSkills(paths.hermes.financeSkillsDir)
    checks.push({
      app: AGENT_APP_META.hermes.name,
      detected: paths.hermes.detected ? 'Yes' : 'No',
      installed: hasPlugin ? 'Yes' : 'No',
      skills: `${skCount}/7`,
      mcp: hasMcp ? 'Yes' : 'No',
    })
  }

  console.log('')
  console.log(`  ${padRight('Agent App / 客户端', 26)} | ${padRight('Detected', 8)} | ${padRight('Installed', 14)} | ${padRight('Skills', 8)} | MCP / Config`)
  console.log(`  ${'-'.repeat(26)}-+-${'-'.repeat(8)}-+-${'-'.repeat(14)}-+-${'-'.repeat(8)}-+-${'-'.repeat(22)}`)
  for (const c of checks) {
    console.log(`  ${padRight(c.app, 26)} | ${padRight(c.detected, 8)} | ${padRight(c.installed, 14)} | ${padRight(c.skills, 8)} | ${c.mcp}`)
  }
  console.log('')
}

// ============================================================================
// Passthrough: Filings & Institutional Research Unified CLI v1.0
// ============================================================================

const FILINGS_RESEARCH_GROUPS = new Set(['filing', 'research', 'series', 'consensus', 'quota'])

function isFilingsResearchInvocation(argv) {
  let idx = 0
  while (idx < argv.length) {
    const tok = String(argv[idx] || '').trim()
    if (tok === '--json') {
      idx += 1
    } else if (tok === '--format' && idx + 1 < argv.length) {
      idx += 2
    } else if (tok.startsWith('--format=')) {
      idx += 1
    } else {
      break
    }
  }
  if (idx >= argv.length) return false
  return FILINGS_RESEARCH_GROUPS.has(String(argv[idx] || '').trim())
}

function runFilingsResearchPassthrough(argv) {
  const layout = resolveSourceLayout()
  const checkoutHasMod = isFile(join(layout.runtimeSourceRoot, 'app', 'filings_research_cli.py'))
  const stableRuntime = join(HOME, '.rooftop-lab', 'runtime')
  const runtimeRoot = checkoutHasMod
    ? layout.runtimeSourceRoot
    : isFile(join(stableRuntime, 'app', 'filings_research_cli.py'))
      ? stableRuntime
      : layout.runtimeSourceRoot

  const pyFound = discoverPython(runtimeRoot)
  if (!pyFound) {
    const errPayload = {
      ok: false,
      code: 'PYTHON_UNAVAILABLE',
      error: 'PYTHON_UNAVAILABLE',
      message: '未检测到 Python 3.10+ 运行环境，请先执行 `rooftop-lab install` 或配置 ROOFTOP_LAB_PYTHON。',
      exit_code: 50,
    }
    console.log(JSON.stringify(errPayload, null, 2))
    process.exitCode = 50
    return
  }

  // Strip `--json` prefix if provided before subcommand (JSON is already default format)
  const forwardArgs = []
  let leading = true
  for (const tok of argv) {
    if (leading && tok === '--json') {
      continue
    }
    leading = false
    forwardArgs.push(tok)
  }

  const pyDepsDir = join(HOME, '.rooftop-lab', 'pydeps')
  const existingPyPath = String(process.env.PYTHONPATH || '').trim()
  const mergedPyPath = [runtimeRoot, isDir(pyDepsDir) ? pyDepsDir : '', existingPyPath].filter(Boolean).join(delimiter)

  const res = spawnSync(
    pyFound.command,
    [...pyFound.prefixArgs, '-m', 'app.filings_research_cli', ...forwardArgs],
    {
      cwd: runtimeRoot,
      stdio: 'inherit',
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONUTF8: '1',
        PYTHONIOENCODING: 'utf-8',
        PYTHONPATH: mergedPyPath,
      },
    },
  )

  if (res.error) {
    const errPayload = {
      ok: false,
      code: 'BACKEND_UNAVAILABLE',
      error: 'BACKEND_UNAVAILABLE',
      message: `无法启动 Python CLI: ${res.error.message}`,
      exit_code: 50,
    }
    console.log(JSON.stringify(errPayload, null, 2))
    process.exitCode = 50
    return
  }
  process.exitCode = typeof res.status === 'number' ? res.status : 50
}

// ============================================================================
// Main Entrypoint Dispatch
// ============================================================================

async function main() {
  const argv = process.argv.slice(2)
  const first = String(argv[0] || '').trim()

  if (isFilingsResearchInvocation(argv)) {
    runFilingsResearchPassthrough(argv)
    return
  }

  if (first === '--help' || first === '-h' || first === 'help') {
    printHelp()
    return
  }
  if (first === '--version' || first === '-v' || first === 'version') {
    console.log(`rooftop-lab v${CLI_VERSION}`)
    return
  }
  if (first === 'install' || first === 'setup') {
    await runInstall(argv.slice(1))
    return
  }
  if (first === 'update' || first === 'upgrade') {
    await runUpdate(argv.slice(1))
    return
  }
  if (first === 'doctor' || first === 'status' || first === 'check') {
    await runDoctor(argv.slice(1))
    return
  }

  // Default: seamless in-process stdio MCP server (`npx -y rooftop-lab`)
  if (first === 'mcp' || first === 'serve') {
    process.argv.splice(2, 1)
  }
  await import('./rooftop-lab-mcp.mjs')
}

main().catch((err) => {
  console.error(`[rooftop-lab] Error: ${err instanceof Error ? err.message : String(err)}`)
  process.exitCode = 1
})
