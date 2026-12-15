param(
  [string]$WorkBuddyHome = (Join-Path $HOME ".workbuddy")
)
$ErrorActionPreference = "Stop"

$AdapterDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $AdapterDir "..\..")).Path
if (Test-Path (Join-Path $RepoRoot "runtime\app\server.py")) {
  $RepoRoot = Join-Path $RepoRoot "runtime"
}
$PluginsRoot = Join-Path $WorkBuddyHome "plugins"
$LocalMktRoot = Join-Path $PluginsRoot "marketplaces\workbuddy-plugins-local"
$TargetPluginDir = Join-Path $LocalMktRoot "rooftop-lab"
$MktMetaDir = Join-Path $LocalMktRoot ".codebuddy-plugin"
$MktJsonPath = Join-Path $MktMetaDir "marketplace.json"
$SeenPath = Join-Path $PluginsRoot ".local-plugins-seen.json"
$KnownMktPath = Join-Path $PluginsRoot "known_marketplaces.json"
$InstalledPluginsPath = Join-Path $PluginsRoot "installed_plugins.json"
$SettingsJsonPath = Join-Path $WorkBuddyHome "settings.json"
$GlobalSkillsDir = Join-Path $WorkBuddyHome "skills"

New-Item -ItemType Directory -Force -Path $PluginsRoot, $LocalMktRoot, $MktMetaDir, $GlobalSkillsDir | Out-Null

# 1. Seed .local-plugins-seen.json cleanly before marketplace update
$seenList = @()
if (Test-Path $SeenPath) {
  try {
    $parsed = Get-Content -Raw -Encoding UTF8 $SeenPath | ConvertFrom-Json
    if ($parsed -is [System.Collections.IEnumerable]) {
      $seenList = @($parsed | Where-Object { $_ -ne "rooftop-lab" })
    }
  } catch {
    $seenList = @()
  }
}
$seenJson = if ($seenList.Count -eq 0) { "[]" } else { ConvertTo-Json -InputObject $seenList -Compress }
[System.IO.File]::WriteAllText($SeenPath, $seenJson, [System.Text.UTF8Encoding]::new($false))

# 2. Populate workbuddy-plugins-local/rooftop-lab
if (Test-Path $TargetPluginDir) {
  Remove-Item -Recurse -Force $TargetPluginDir
}
New-Item -ItemType Directory -Force -Path $TargetPluginDir | Out-Null

Copy-Item -Recurse -Force (Join-Path $AdapterDir ".codebuddy-plugin") $TargetPluginDir
Copy-Item -Recurse -Force (Join-Path $AdapterDir "ai.workbuddy") $TargetPluginDir
Copy-Item -Force (Join-Path $AdapterDir "mcp.json") $TargetPluginDir
Copy-Item -Force (Join-Path $AdapterDir "README.md") $TargetPluginDir
Copy-Item -Recurse -Force (Join-Path $AdapterDir "mcp") $TargetPluginDir
Copy-Item -Recurse -Force (Join-Path $AdapterDir "skills") $TargetPluginDir

# Detect preferred Python interpreter for bundle-origin.json & mcp.json
$PyPath = ""
foreach ($pyCand in @(
  (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
  (Join-Path $RepoRoot "venv\Scripts\python.exe"),
  (Join-Path $HOME ".rooftop-lab\venv\Scripts\python.exe")
)) {
  if (Test-Path $pyCand) {
    $PyPath = $pyCand
    break
  }
}

$pyExe = "python"
if ($PyPath) {
  $pyExe = $PyPath
} else {
  $pyCmd = Get-Command python -ErrorAction SilentlyContinue
  if ($pyCmd) { $pyExe = $pyCmd.Source }
}

# 3. Sync 7 skills to ~/.workbuddy/skills for immediate active-session discovery
Get-ChildItem -Directory (Join-Path $AdapterDir "skills") | ForEach-Object {
  $dstSkill = Join-Path $GlobalSkillsDir $_.Name
  if (Test-Path $dstSkill) { Remove-Item -Recurse -Force $dstSkill }
  Copy-Item -Recurse -Force $_.FullName $dstSkill
}

# 4. Patch bundle-origin.json, mcp.json, plugin.json (no connectors), populate versioned cache,
#    and update marketplace.json, known_marketplaces.json, installed_plugins.json, settings.json atomically
$pyHelper = @"
from datetime import datetime, timezone
import json, pathlib, shutil, sys

target_dir, repo_root, py_path, plugins_root, local_mkt_root, mkt_json, known_mkt, installed_json, settings_json, seen_json = sys.argv[1:11]
tdir = pathlib.Path(target_dir)
rroot = pathlib.Path(repo_root)
if (rroot / 'runtime' / 'app' / 'server.py').is_file():
    rroot = rroot / 'runtime'

origin_payload = {'repoRoot': str(rroot), 'sourceRoot': str(rroot)}
if py_path:
    origin_payload['pythonPath'] = py_path
(tdir / 'bundle-origin.json').write_text(json.dumps(origin_payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

# Ensure plugin.json omits extensions['ai.workbuddy'].connectors so PluginMcpDeclarationLoader loads local MCP
plugin_json_path = tdir / '.codebuddy-plugin' / 'plugin.json'
pmeta = json.loads(plugin_json_path.read_text(encoding='utf-8'))
wb_ext = (pmeta.get('extensions') or {}).get('ai.workbuddy')
if isinstance(wb_ext, dict) and 'connectors' in wb_ext:
    wb_ext.pop('connectors', None)
    plugin_json_path.write_text(json.dumps(pmeta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

# Patch mcp.json with --repo-root= and --python= while keeping command="node"
mcp_path = tdir / 'mcp.json'
if mcp_path.is_file():
    try:
        mcp_obj = json.loads(mcp_path.read_text(encoding='utf-8'))
        srv = (mcp_obj.get('mcpServers') or {}).get('rooftop-lab')
        if isinstance(srv, dict):
            # WorkBuddy PluginConnector strictly requires a single executable token ("node"), no path separators
            srv['command'] = 'node'
            args = [
                a for a in (srv.get('args') or [])
                if not str(a).startswith('--repo-root=') and not str(a).startswith('--python=')
            ]
            args.append(f'--repo-root={rroot}')
            if py_path:
                args.append(f'--python={py_path}')
                srv.setdefault('env', {})['ROOFTOP_LAB_PYTHON'] = py_path
            srv['args'] = args
            mcp_path.write_text(json.dumps(mcp_obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except Exception:
        pass

ver = str(pmeta.get('version') or '0.6.1')
desc = str(pmeta.get('description') or 'RoofTop Lab')
now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'

# Populate versioned daemon cache: plugins/cache/workbuddy-plugins-local/rooftop-lab/<version>
cache_parent = pathlib.Path(plugins_root) / 'cache' / 'workbuddy-plugins-local' / 'rooftop-lab'
if cache_parent.exists():
    shutil.rmtree(cache_parent)
cache_ver_dir = cache_parent / ver
cache_parent.mkdir(parents=True, exist_ok=True)
shutil.copytree(tdir, cache_ver_dir)

def read_obj(p, default):
    pp = pathlib.Path(p)
    if pp.is_file():
        try:
            return json.loads(pp.read_text(encoding='utf-8'))
        except Exception:
            pass
    return default

def write_atomic(p, obj):
    pp = pathlib.Path(p)
    tmp = pp.with_suffix(pp.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(pp)

# marketplace.json
mkt = read_obj(mkt_json, {})
plugins = [x for x in (mkt.get('plugins') or []) if isinstance(x, dict) and x.get('name') != 'rooftop-lab']
plugins.append({'name': 'rooftop-lab', 'source': './rooftop-lab', 'description': desc, 'version': ver})
write_atomic(mkt_json, {
    'name': 'workbuddy-plugins-local',
    'description': 'workbuddy-plugins-local marketplace (auto-generated)',
    'plugins': plugins,
})

# known_marketplaces.json
km = read_obj(known_mkt, {})
km['workbuddy-plugins-local'] = {
    'manifestName': 'workbuddy-plugins-local',
    'type': 'directory',
    'source': {'source': 'directory', 'path': local_mkt_root},
    'installLocation': local_mkt_root,
    'description': f'Marketplace from {local_mkt_root}',
    'lastUpdated': now_iso,
    'autoUpdate': False,
}
write_atomic(known_mkt, km)

# installed_plugins.json
inst = read_obj(installed_json, {'version': 2, 'plugins': {}})
if not isinstance(inst.get('plugins'), dict):
    inst = {'version': 2, 'plugins': {}}
inst['version'] = inst.get('version') or 2
inst['plugins']['rooftop-lab@workbuddy-plugins-local'] = [{
    'scope': 'user',
    'installPath': str(cache_ver_dir),
    'version': ver,
    'installedAt': now_iso,
    'lastUpdated': now_iso,
}]
write_atomic(installed_json, inst)

# settings.json -> enabledPlugins
st = read_obj(settings_json, {})
ep = st.get('enabledPlugins')
if not isinstance(ep, dict):
    ep = {}
ep['rooftop-lab@workbuddy-plugins-local'] = True
st['enabledPlugins'] = ep
write_atomic(settings_json, st)

# .local-plugins-seen.json
seen = read_obj(seen_json, [])
if not isinstance(seen, list):
    seen = []
if 'rooftop-lab' not in seen:
    seen.append('rooftop-lab')
pathlib.Path(seen_json).write_text(json.dumps(seen, ensure_ascii=False), encoding='utf-8')
print(f'Installed & enabled RoofTop Lab ({ver}) in WorkBuddy: {cache_ver_dir}')
"@

$tmpPy = Join-Path $env:TEMP ("rooftop_wb_install_" + [guid]::NewGuid().ToString("N") + ".py")
[System.IO.File]::WriteAllText($tmpPy, $pyHelper, [System.Text.UTF8Encoding]::new($false))
try {
  & $pyExe $tmpPy $TargetPluginDir $RepoRoot $PyPath $PluginsRoot $LocalMktRoot $MktJsonPath $KnownMktPath $InstalledPluginsPath $SettingsJsonPath $SeenPath
  if ($LASTEXITCODE -ne 0) { throw "WorkBuddy JSON registration failed with exit code $LASTEXITCODE" }
} finally {
  Remove-Item -Force $tmpPy -ErrorAction SilentlyContinue
}
