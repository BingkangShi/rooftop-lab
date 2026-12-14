param(
  [string]$WorkBuddyHome = (Join-Path $HOME ".workbuddy")
)
$ErrorActionPreference = "Stop"

$AdapterDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $AdapterDir "..\..")).Path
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

$originObj = @{ repoRoot = $RepoRoot; sourceRoot = $RepoRoot } | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $TargetPluginDir "bundle-origin.json"), $originObj, [System.Text.UTF8Encoding]::new($false))

$pluginMeta = Get-Content -Raw -Encoding UTF8 (Join-Path $TargetPluginDir ".codebuddy-plugin\plugin.json") | ConvertFrom-Json
$ver = [string]$pluginMeta.version
$nowIso = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.fffZ")

# 3. Populate versioned daemon cache: plugins/cache/workbuddy-plugins-local/rooftop-lab/<version>
$CachePluginParent = Join-Path $PluginsRoot "cache\workbuddy-plugins-local\rooftop-lab"
$CacheVerDir = Join-Path $CachePluginParent $ver
if (Test-Path $CachePluginParent) {
  Remove-Item -Recurse -Force $CachePluginParent
}
New-Item -ItemType Directory -Force -Path $CachePluginParent | Out-Null
Copy-Item -Recurse -Force $TargetPluginDir $CacheVerDir

# 4. Sync 7 skills to ~/.workbuddy/skills for immediate active-session discovery
Get-ChildItem -Directory (Join-Path $AdapterDir "skills") | ForEach-Object {
  $dstSkill = Join-Path $GlobalSkillsDir $_.Name
  if (Test-Path $dstSkill) { Remove-Item -Recurse -Force $dstSkill }
  Copy-Item -Recurse -Force $_.FullName $dstSkill
}

# 5. Update marketplace.json, known_marketplaces.json, installed_plugins.json, and settings.json atomically via Python/JSON
$pyHelper = @"
import json, pathlib, sys
mkt_json, known_mkt, installed_json, settings_json, local_mkt_root, cache_ver_dir, ver, desc, now_iso, seen_json = sys.argv[1:11]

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
    'installPath': cache_ver_dir,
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
"@

$pyExe = "python"
$venvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPy) { $pyExe = $venvPy }

$tmpPy = Join-Path $env:TEMP ("rooftop_wb_install_" + [guid]::NewGuid().ToString("N") + ".py")
[System.IO.File]::WriteAllText($tmpPy, $pyHelper, [System.Text.UTF8Encoding]::new($false))
try {
  & $pyExe $tmpPy $MktJsonPath $KnownMktPath $InstalledPluginsPath $SettingsJsonPath $LocalMktRoot $CacheVerDir $ver ([string]$pluginMeta.description) $nowIso $SeenPath
  if ($LASTEXITCODE -ne 0) { throw "WorkBuddy JSON registration failed with exit code $LASTEXITCODE" }
} finally {
  Remove-Item -Force $tmpPy -ErrorAction SilentlyContinue
}

Write-Host "Installed & enabled RoofTop Lab ($ver) in WorkBuddy: $CacheVerDir"
