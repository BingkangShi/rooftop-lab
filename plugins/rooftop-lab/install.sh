#!/usr/bin/env bash
set -euo pipefail

ADAPTER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${ADAPTER_DIR}/../.." && pwd)"
WB_HOME="${WORKBUDDY_HOME:-${HOME}/.workbuddy}"
PLUGINS_ROOT="${WB_HOME}/plugins"
LOCAL_MKT_ROOT="${PLUGINS_ROOT}/marketplaces/workbuddy-plugins-local"
TARGET_DIR="${LOCAL_MKT_ROOT}/rooftop-lab"
MKT_META_DIR="${LOCAL_MKT_ROOT}/.codebuddy-plugin"
MKT_JSON="${MKT_META_DIR}/marketplace.json"
SEEN_JSON="${PLUGINS_ROOT}/.local-plugins-seen.json"
KNOWN_MKT="${PLUGINS_ROOT}/known_marketplaces.json"
INSTALLED_JSON="${PLUGINS_ROOT}/installed_plugins.json"
SETTINGS_JSON="${WB_HOME}/settings.json"
GLOBAL_SKILLS="${WB_HOME}/skills"

mkdir -p "${PLUGINS_ROOT}" "${LOCAL_MKT_ROOT}" "${MKT_META_DIR}" "${GLOBAL_SKILLS}"

rm -rf "${TARGET_DIR}"
mkdir -p "${TARGET_DIR}"
cp -R "${ADAPTER_DIR}/.codebuddy-plugin" "${TARGET_DIR}/"
cp -R "${ADAPTER_DIR}/ai.workbuddy" "${TARGET_DIR}/"
cp "${ADAPTER_DIR}/mcp.json" "${TARGET_DIR}/"
cp "${ADAPTER_DIR}/README.md" "${TARGET_DIR}/"
cp -R "${ADAPTER_DIR}/mcp" "${TARGET_DIR}/"
cp -R "${ADAPTER_DIR}/skills" "${TARGET_DIR}/"

for sk in "${ADAPTER_DIR}/skills"/*; do
  [ -d "${sk}" ] || continue
  sk_name="$(basename "${sk}")"
  rm -rf "${GLOBAL_SKILLS}/${sk_name}"
  cp -R "${sk}" "${GLOBAL_SKILLS}/${sk_name}"
done

python3 - "${TARGET_DIR}" "${REPO_ROOT}" "${PLUGINS_ROOT}" "${LOCAL_MKT_ROOT}" "${MKT_JSON}" "${KNOWN_MKT}" "${INSTALLED_JSON}" "${SETTINGS_JSON}" "${SEEN_JSON}" <<'PY'
from datetime import datetime, timezone
import json, os, pathlib, shutil, sys

target_dir, repo_root, plugins_root, local_mkt_root, mkt_json, known_mkt, installed_json, settings_json, seen_json = sys.argv[1:10]
tdir = pathlib.Path(target_dir)
rroot = pathlib.Path(repo_root)
if (rroot / "runtime" / "app" / "server.py").is_file():
    rroot = rroot / "runtime"
node_cmd = shutil.which("node") or ("/opt/homebrew/bin/node" if pathlib.Path("/opt/homebrew/bin/node").is_file() else "/usr/local/bin/node" if pathlib.Path("/usr/local/bin/node").is_file() else "node")
venv_py = pathlib.Path.home() / ".rooftop-lab" / "venv" / "bin" / "python3"
py_path = str(venv_py) if venv_py.is_file() else ""
origin_payload = {"repoRoot": str(rroot), "sourceRoot": str(rroot)}
if py_path:
    origin_payload["pythonPath"] = py_path
(tdir / "bundle-origin.json").write_text(json.dumps(origin_payload, indent=2) + "\n", encoding="utf-8")
mcp_path = tdir / "mcp.json"
if mcp_path.is_file():
    try:
        mcp_obj = json.loads(mcp_path.read_text(encoding="utf-8"))
        srv = (mcp_obj.get("mcpServers") or {}).get("rooftop-lab")
        if isinstance(srv, dict):
            # WorkBuddy PluginConnector strictly requires a single executable token ("node"), no path separators
            srv["command"] = "node"
            args = [a for a in (srv.get("args") or []) if not str(a).startswith("--repo-root=") and not str(a).startswith("--python=")]
            args.append(f"--repo-root={rroot}")
            if py_path:
                args.append(f"--python={py_path}")
                srv.setdefault("env", {})["ROOFTOP_LAB_PYTHON"] = py_path
            srv["args"] = args
            mcp_path.write_text(json.dumps(mcp_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
pmeta = json.loads((tdir / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
ver = str(pmeta.get("version") or "0.6.1")
desc = str(pmeta.get("description") or "RoofTop Lab")
now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

cache_parent = pathlib.Path(plugins_root) / "cache" / "workbuddy-plugins-local" / "rooftop-lab"
if cache_parent.exists():
    shutil.rmtree(cache_parent)
cache_ver_dir = cache_parent / ver
cache_parent.mkdir(parents=True, exist_ok=True)
shutil.copytree(tdir, cache_ver_dir)

def read_obj(p, default):
    pp = pathlib.Path(p)
    if pp.is_file():
        try:
            return json.loads(pp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default

def write_atomic(p, obj):
    pp = pathlib.Path(p)
    tmp = pp.with_suffix(pp.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(pp)

mkt = read_obj(mkt_json, {})
plugins = [x for x in (mkt.get("plugins") or []) if isinstance(x, dict) and x.get("name") != "rooftop-lab"]
plugins.append({"name": "rooftop-lab", "source": "./rooftop-lab", "description": desc, "version": ver})
write_atomic(mkt_json, {
    "name": "workbuddy-plugins-local",
    "description": "workbuddy-plugins-local marketplace (auto-generated)",
    "plugins": plugins,
})

km = read_obj(known_mkt, {})
km["workbuddy-plugins-local"] = {
    "manifestName": "workbuddy-plugins-local",
    "type": "directory",
    "source": {"source": "directory", "path": local_mkt_root},
    "installLocation": local_mkt_root,
    "description": f"Marketplace from {local_mkt_root}",
    "lastUpdated": now_iso,
    "autoUpdate": False,
}
write_atomic(known_mkt, km)

inst = read_obj(installed_json, {"version": 2, "plugins": {}})
if not isinstance(inst.get("plugins"), dict):
    inst = {"version": 2, "plugins": {}}
inst["version"] = inst.get("version") or 2
inst["plugins"]["rooftop-lab@workbuddy-plugins-local"] = [{
    "scope": "user",
    "installPath": str(cache_ver_dir),
    "version": ver,
    "installedAt": now_iso,
    "lastUpdated": now_iso,
}]
write_atomic(installed_json, inst)

st = read_obj(settings_json, {})
ep = st.get("enabledPlugins")
if not isinstance(ep, dict):
    ep = {}
ep["rooftop-lab@workbuddy-plugins-local"] = True
st["enabledPlugins"] = ep
write_atomic(settings_json, st)

seen = read_obj(seen_json, [])
if not isinstance(seen, list):
    seen = []
if "rooftop-lab" not in seen:
    seen.append("rooftop-lab")
pathlib.Path(seen_json).write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
print(f"Installed & enabled RoofTop Lab ({ver}) in WorkBuddy: {cache_ver_dir}")
PY
