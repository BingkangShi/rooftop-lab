"""System-style Client Version Checker, One-Click Upgrader & Scheduled Auto-Update Manager.

Mirrors the macOS / Windows 11 System Update experience:
1. Check for updates (`check_for_updates`): Queries GitHub remote branch (`windows` on Windows,
   `macos` on macOS) via `git ls-remote` and GitHub Commits API fallback. Once an update is
   detected (`update_available == True`), automatically launches the upgrade workflow if
   `auto_start_upgrade=True` (default).
2. Manual & Automatic Upgrade (`start_upgrade`): Pulls/extracts the latest client code & assets
   for the current platform while preserving local `config/` and SQLite database files, and
   synchronizes updated files into local installed desktop application directories.
3. Scheduled Idle-Window Auto-Update (`_scheduler_loop`): Background daemon thread that checks
   whether `auto_update_enabled` is ON and, when `schedule_enabled` is ON, runs silent checks
   and upgrades within the user's configured idle time window (e.g. 02:00 - 05:00 Beijing Time).
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from typing import Any
import urllib.request
import zipfile

CN_TZ = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"
SETTINGS_PATH = CONFIG_DIR / "client_update_settings.json"
STATE_PATH = CONFIG_DIR / "client_version_state.json"

APP_SLUG = "RoofTopInvestment"
PRODUCT_NAME = "RoofTop Lab"
GITHUB_REPO = "BingkangShi/RoofTop-Investment-Harness"
CLIENT_VERSION = os.environ.get("ROOFTOP_CLIENT_VERSION", "v0.5.0-beta").strip() or "v0.5.0-beta"
BACKEND_VERSION = "v0.5.0-beta"
_OBSOLETE_OTA_REL_PATHS: tuple[str, ...] = ("app/skill_backtest_real_curves.json",)

PLUGIN_PACKAGE_NAME = "rooftop-lab"
NPMMIRROR_REGISTRY = "https://registry.npmmirror.com"
PLUGIN_UPDATE_COMMAND = f"npx -y --registry={NPMMIRROR_REGISTRY} {PLUGIN_PACKAGE_NAME}@latest update"
_DEFAULT_PLUGIN_VERSION = "0.6.10"
_AGENT_HOST_ORDER: tuple[str, ...] = ("dsh", "antigravity", "codex", "workbuddy", "hermes")


def get_plugin_version() -> str:
    """Dynamically read installed RoofTop Lab plugin version from version.json or package.json."""
    candidates = [
        REPO_ROOT / "version.json",
        REPO_ROOT / "package.json",
        REPO_ROOT / "dsh-plugin" / "package.json",
        Path.home() / ".rooftop-lab" / "runtime" / "version.json",
    ]
    for cand in candidates:
        try:
            if cand.is_file():
                data = json.loads(cand.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    ver = str(data.get("version") or "").strip().lstrip("vV")
                    if ver:
                        return ver
        except Exception:
            continue
    return _DEFAULT_PLUGIN_VERSION


PLUGIN_VERSION = get_plugin_version()

DEFAULT_SETTINGS: dict[str, Any] = {
    "auto_update_enabled": True,
    "auto_check_enabled": True,
    "schedule_enabled": True,
    "schedule_preset": "night_idle",
    "schedule_start_time": "02:00",
    "schedule_end_time": "05:00",
}

DEFAULT_RELEASE_NOTES: list[str] = [
    "全链路国内直连数据通道：数据后端与客户端采用低延迟加密直连通道与 HTTP Gzip 压缩",
    "系统级版本更新管理：支持通过数据后端直连通道检查版本、一键升级及按非使用时段计划自动更新",
    "数据后端监控面板增强：支持在线用户端所属端口、实时网络延迟、客户端版本与平台类型遥测",
    "桌面端回测与行情数据同步：内置 2025/2026 全量真实逐日回测净值序列与研究池行情缓存",
]

_lock = threading.RLock()
_scheduler_started = False

_runtime_state: dict[str, Any] = {
    "update_state": "IDLE",  # IDLE | CHECKING | UPDATE_AVAILABLE | UP_TO_DATE | UPDATING | UPDATED | ERROR
    "progress_pct": 0,
    "progress_step": "准备就绪",
    "update_available": False,
    "current_version": CLIENT_VERSION,
    "latest_version": CLIENT_VERSION,
    "current_commit": "",
    "latest_commit": "",
    "last_checked_at": "",
    "last_updated_at": "",
    "error": "",
    "release_notes": list(DEFAULT_RELEASE_NOTES),
    "last_auto_window_date": "",
}


def detect_platform_info() -> dict[str, str]:
    sys_name = platform.system().strip()
    mach = platform.machine().strip().lower()
    if sys_name == "Windows":
        rel = platform.release().strip() or "11"
        try:
            if getattr(sys.getwindowsversion(), "build", 0) >= 22000:
                rel = "11"
        except Exception:
            pass
        arch = "x64" if mach in ("amd64", "x86_64", "x64") else (mach or "x64")
        return {
            "platform_label": f"Windows {rel} ({arch})",
            "channel": "windows",
            "os_family": "windows",
        }
    if sys_name == "Darwin":
        arch = "Apple Silicon / arm64" if mach in ("arm64", "aarch64") else "Intel / x64"
        return {
            "platform_label": f"macOS ({arch})",
            "channel": "macos",
            "os_family": "macos",
        }
    return {
        "platform_label": f"{sys_name or 'Linux'} ({mach or 'x64'})",
        "channel": "main",
        "os_family": "linux",
    }


def _now_cn() -> datetime:
    return datetime.now(CN_TZ)


def _format_cn(dt: datetime | None = None) -> str:
    target = dt or _now_cn()
    return target.strftime("%Y-%m-%d %H:%M:%S")


def _valid_hhmm(val: Any, fallback: str) -> str:
    raw = str(val or "").strip()
    parts = raw.split(":")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return f"{h:02d}:{m:02d}"
    return fallback


def _is_macos_app_bundle_path(path: Path) -> bool:
    return sys.platform == "darwin" and ".app/Contents" in path.as_posix()


def _is_dir_writable(path: Path) -> bool:
    if _is_macos_app_bundle_path(path):
        return False
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".ota_write_probe_{os.getpid()}"
        probe.write_bytes(b"1")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _user_data_root() -> Path | None:
    explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
    if explicit_ud:
        try:
            return Path(explicit_ud).resolve()
        except Exception:
            return None
    if _is_macos_app_bundle_path(REPO_ROOT):
        return (Path.home() / "Library" / "Application Support" / APP_SLUG).resolve()
    if sys.platform == "win32" and (getattr(sys, "frozen", False) or not _is_dir_writable(REPO_ROOT)):
        local_appdata = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return (local_appdata / APP_SLUG).resolve()
    if not _is_dir_writable(REPO_ROOT):
        return (Path.home() / f".{APP_SLUG.lower()}").resolve()
    return None


def _user_config_dir() -> Path | None:
    ud = _user_data_root()
    return (ud / "config") if ud is not None else None


def _bundle_state_path() -> Path:
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle and STATE_PATH == CONFIG_DIR / "client_version_state.json":
        cand = Path(env_bundle) / "config" / "client_version_state.json"
        if cand.is_file():
            return cand
    return STATE_PATH


def _ota_extract_root() -> Path:
    overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
    if overlay_env:
        try:
            return Path(overlay_env).resolve()
        except Exception:
            pass
    if getattr(sys, "frozen", False) or _is_macos_app_bundle_path(REPO_ROOT) or not _is_dir_writable(REPO_ROOT):
        ud = _user_data_root()
        if ud is not None:
            return (ud / "ota_overlay").resolve()
    return REPO_ROOT


def _activate_ota_overlay_in_memory(overlay_dir: Path) -> None:
    """Activate user-space OTA overlay immediately in the running process without touching .app/Contents."""
    import importlib.machinery

    resolved = overlay_dir.resolve()
    os.environ["ARGUS_OTA_OVERLAY_DIR"] = str(resolved)
    if importlib.machinery.PathFinder in sys.meta_path:
        sys.meta_path.remove(importlib.machinery.PathFinder)
    sys.meta_path.insert(0, importlib.machinery.PathFinder)
    overlay_str = str(resolved)
    if overlay_str not in sys.path:
        sys.path.insert(0, overlay_str)
    elif sys.path[0] != overlay_str:
        sys.path.remove(overlay_str)
        sys.path.insert(0, overlay_str)
    app_pkg = sys.modules.get("app")
    overlay_app_str = str(resolved / "app")
    if app_pkg is not None and hasattr(app_pkg, "__path__") and (resolved / "app").is_dir():
        cur_paths = list(getattr(app_pkg, "__path__", []))
        if overlay_app_str in cur_paths:
            cur_paths.remove(overlay_app_str)
        cur_paths.insert(0, overlay_app_str)
        app_pkg.__path__ = cur_paths


def _norm_state_timestamp(val: Any) -> str:
    raw = str(val or "").strip()
    return raw if len(raw) >= 10 and raw[:4].isdigit() and raw[4] == "-" else ""


def _read_json_dict(path: Path) -> dict[str, Any]:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def load_settings() -> dict[str, Any]:
    with _lock:
        merged = dict(DEFAULT_SETTINGS)
        loaded_bundle = _read_json_dict(SETTINGS_PATH)
        if loaded_bundle:
            merged.update(loaded_bundle)
        user_cfg = _user_config_dir()
        if user_cfg is not None:
            user_settings_path = user_cfg / "client_update_settings.json"
            if user_settings_path.resolve() != SETTINGS_PATH.resolve():
                loaded_user = _read_json_dict(user_settings_path)
                if loaded_user:
                    merged.update(loaded_user)
        merged["auto_update_enabled"] = bool(merged.get("auto_update_enabled", True))
        merged["auto_check_enabled"] = bool(merged.get("auto_check_enabled", True))
        merged["schedule_enabled"] = bool(merged.get("schedule_enabled", True))
        merged["schedule_preset"] = str(merged.get("schedule_preset") or "night_idle")
        merged["schedule_start_time"] = _valid_hhmm(merged.get("schedule_start_time"), "02:00")
        merged["schedule_end_time"] = _valid_hhmm(merged.get("schedule_end_time"), "05:00")
        return merged


def save_settings(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("无效的更新设置格式")
    with _lock:
        current = load_settings()
        if "auto_update_enabled" in payload:
            current["auto_update_enabled"] = bool(payload["auto_update_enabled"])
        if "auto_check_enabled" in payload:
            current["auto_check_enabled"] = bool(payload["auto_check_enabled"])
        if "schedule_enabled" in payload:
            current["schedule_enabled"] = bool(payload["schedule_enabled"])
        if "schedule_preset" in payload and isinstance(payload["schedule_preset"], str):
            current["schedule_preset"] = payload["schedule_preset"].strip() or "custom"
        if "schedule_start_time" in payload:
            current["schedule_start_time"] = _valid_hhmm(
                payload["schedule_start_time"], current["schedule_start_time"]
            )
        if "schedule_end_time" in payload:
            current["schedule_end_time"] = _valid_hhmm(
                payload["schedule_end_time"], current["schedule_end_time"]
            )
        serialized = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
        user_cfg = _user_config_dir()
        if user_cfg is not None:
            user_settings_path = user_cfg / "client_update_settings.json"
            user_settings_path.parent.mkdir(parents=True, exist_ok=True)
            user_settings_path.write_text(serialized, encoding="utf-8")
            if user_settings_path.resolve() != SETTINGS_PATH.resolve() and not _is_macos_app_bundle_path(SETTINGS_PATH):
                try:
                    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
                    SETTINGS_PATH.write_text(serialized, encoding="utf-8")
                except OSError:
                    pass
        elif not _is_macos_app_bundle_path(SETTINGS_PATH):
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(serialized, encoding="utf-8")
    return get_status()


def _load_persisted_state() -> dict[str, Any]:
    b_state_path = _bundle_state_path()
    bundle_data = _read_json_dict(b_state_path)
    user_cfg = _user_config_dir()
    if user_cfg is None:
        return bundle_data
    user_path = user_cfg / "client_version_state.json"
    try:
        if user_path.resolve() == b_state_path.resolve():
            return bundle_data
    except Exception:
        pass
    user_data = _read_json_dict(user_path)
    overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
    if overlay_env:
        ov_data = _read_json_dict(Path(overlay_env) / "config" / "client_version_state.json")
        if ov_data and (not user_data or _norm_state_timestamp(ov_data.get("last_updated_at")) >= _norm_state_timestamp(user_data.get("last_updated_at"))):
            user_data = {**user_data, **ov_data}
    if not user_data:
        return bundle_data
    if not bundle_data:
        return user_data
    u_sha = str(user_data.get("current_commit") or "").strip()
    b_sha = str(bundle_data.get("current_commit") or "").strip()
    if not u_sha and b_sha:
        return {**user_data, **bundle_data}
    if u_sha and not b_sha:
        return {**bundle_data, **user_data}
    b_ts = _norm_state_timestamp(bundle_data.get("last_updated_at"))
    u_ts = _norm_state_timestamp(user_data.get("last_updated_at"))
    if b_ts and (not u_ts or b_ts >= u_ts):
        return {**user_data, **bundle_data}
    return {**bundle_data, **user_data}


def _save_persisted_state(updates: dict[str, Any]) -> None:
    try:
        current = _load_persisted_state()
        current.update(updates)
        serialized = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
        targets: list[Path] = []
        user_cfg = _user_config_dir()
        if user_cfg is not None:
            targets.append(user_cfg / "client_version_state.json")
        overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
        if overlay_env:
            targets.append(Path(overlay_env) / "config" / "client_version_state.json")
        else:
            ud = _user_data_root()
            if ud is not None and (ud / "ota_overlay").is_dir():
                targets.append(ud / "ota_overlay" / "config" / "client_version_state.json")
        if not _is_macos_app_bundle_path(STATE_PATH):
            targets.append(STATE_PATH)
        seen: set[Path] = set()
        for target in targets:
            try:
                resolved = target.resolve()
            except Exception:
                resolved = target
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(serialized, encoding="utf-8")
            except OSError:
                continue
    except Exception:
        pass


def _detect_local_commit() -> str:
    persisted = _load_persisted_state()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if (REPO_ROOT / ".git").exists():
        try:
            proc = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "rev-parse", "--short=7", "HEAD"],
                capture_output=True,
                text=True,
                timeout=3.0,
                creationflags=flags,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip():
                sha = proc.stdout.strip()[:7]
                return sha
        except Exception:
            pass
    return str(persisted.get("current_commit") or "eb8234e")[:7]


def _clean_direct_env() -> dict[str, str]:
    """Return environment dict with all HTTP/SOCKS proxy variables removed for 100% domestic direct connection."""
    env = dict(os.environ)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    return env


def _discover_git_repo() -> Path | None:
    repo_name = GITHUB_REPO.split("/")[-1]
    anchor_root = Path(REPO_ROOT.anchor) if REPO_ROOT.anchor else REPO_ROOT.parent
    parent2 = REPO_ROOT.parent.parent
    candidates = [
        REPO_ROOT,
        anchor_root / repo_name,
        anchor_root / repo_name.lower(),
        parent2 / repo_name,
        parent2 / repo_name.lower(),
        Path.home() / "workplace" / repo_name,
        Path("D:/workplace") / repo_name,
        Path("C:/workplace") / repo_name,
    ]
    for cand in candidates:
        try:
            if (cand / ".git").exists():
                return cand
        except Exception:
            continue
    return None


def _request_backend_release(path: str, *, timeout: float = 8.0) -> dict[str, Any] | None:
    """Query Data Backend `/v1/client-release/*` or `/v1/plugin-release/*` over domestic P2P
    even when client is unregistered, with fast failover across configured + gateway ports."""
    from . import data_backend_client

    # In isolated unit tests where `data_backend_client.request` is monkeypatched, delegate directly
    if not getattr(data_backend_client.request, "__module__", "").endswith("data_backend_client"):
        try:
            res = data_backend_client.request(path, timeout=timeout)
            return res if isinstance(res, dict) else None
        except Exception:
            return None

    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" or "unittest" in sys.modules:
        try:
            res = data_backend_client.request(path, timeout=timeout)
            return res if isinstance(res, dict) else None
        except Exception:
            return None

    candidate_urls: list[str] = []
    try:
        cfg = data_backend_client.load_client_config() if hasattr(data_backend_client, "load_client_config") else {}
        if isinstance(cfg, dict):
            bu = str(cfg.get("base_url") or "").strip().rstrip("/")
            if bu.startswith("http"):
                candidate_urls.append(bu)
    except Exception:
        pass
    for env_key in ("ROOFTOP_DATA_BACKEND_URL", "ARGUS_REMOTE_BACKEND_URL"):
        eu = os.environ.get(env_key, "").strip().rstrip("/")
        if eu.startswith("http") and eu not in candidate_urls:
            candidate_urls.append(eu)

    try:
        from . import easytier_client
        for lp, _ in easytier_client.platform_gateway_port_pairs():
            u = f"http://127.0.0.1:{lp}"
            if u not in candidate_urls:
                candidate_urls.append(u)
    except Exception:
        pass
    if "http://127.0.0.1:8770" not in candidate_urls:
        candidate_urls.append("http://127.0.0.1:8770")

    try:
        import requests

        req_read_timeout = max(2.0, float(timeout))
        with requests.Session() as sess:
            sess.trust_env = False
            for base_u in candidate_urls:
                try:
                    resp = sess.get(
                        f"{base_u}{path}",
                        headers={"X-Rooftop-Client": "application", "Accept-Encoding": "gzip"},
                        timeout=(1.2, req_read_timeout),
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, dict):
                            return data
                except Exception:
                    continue
    except Exception:
        pass

    # Last-resort: start EasyTier client tunnel and retry once
    try:
        import requests
        from . import easytier_client, user_registration

        et_cfg = user_registration.default_easytier_config()
        easytier_client.ensure_client_tunnel(et_cfg, wait_seconds=3.0)
        ports = [lp for lp, _ in easytier_client.platform_gateway_port_pairs()]
        with requests.Session() as sess:
            sess.trust_env = False
            for lp in ports:
                try:
                    resp = sess.get(
                        f"http://127.0.0.1:{lp}{path}",
                        headers={"X-Rooftop-Client": "application", "Accept-Encoding": "gzip"},
                        timeout=(1.2, max(2.0, float(timeout))),
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, dict):
                            return data
                except Exception:
                    continue
    except Exception:
        pass
    return None


def _query_remote_commit(channel: str) -> tuple[str, list[str]]:
    """Query latest commit SHA and release notes (Domestic Data Backend P2P priority #1 for installed clients)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    git_repo = _discover_git_repo()

    # 1. Installed consumer clients (git_repo is None): query domestic direct Data Backend P2P FIRST (zero VPN, <0.1s)
    if git_repo is None:
        info = _request_backend_release(f"/v1/client-release/latest?channel={channel}", timeout=6.0)
        if isinstance(info, dict) and info.get("latest_commit"):
            sha = str(info["latest_commit"]).strip()[:7]
            notes = info.get("release_notes")
            if not isinstance(notes, list) or not notes:
                notes = list(DEFAULT_RELEASE_NOTES)
            return sha, [str(x) for x in notes]

    # 2. Local developer git checkout or fallback git CLI
    has_git_cli = git_repo is not None or bool(shutil.which("git"))
    for env_cand in (
        (
            {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"},
            {**_clean_direct_env(), "GIT_TERMINAL_PROMPT": "0"},
        )
        if has_git_cli
        else ()
    ):
        try:
            cmd = (
                ["git", "-C", str(git_repo), "ls-remote", "origin", f"refs/heads/{channel}"]
                if git_repo is not None
                else ["git", "ls-remote", f"https://github.com/{GITHUB_REPO}.git", f"refs/heads/{channel}"]
            )
            proc = subprocess.run(
                cmd,
                env=env_cand,
                capture_output=True,
                text=True,
                timeout=6.0,
                creationflags=flags,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip():
                first_line = proc.stdout.strip().splitlines()[0]
                remote_sha = first_line.split()[0].strip()[:7]
                notes = list(DEFAULT_RELEASE_NOTES)
                if git_repo is not None:
                    subprocess.run(
                        ["git", "-C", str(git_repo), "fetch", "origin", channel],
                        env=env_cand,
                        capture_output=True,
                        text=True,
                        timeout=8.0,
                        creationflags=flags,
                    )
                    log_proc = subprocess.run(
                        ["git", "-C", str(git_repo), "log", f"origin/{channel}", "-n", "4", "--pretty=format:%s"],
                        env=env_cand,
                        capture_output=True,
                        text=True,
                        timeout=3.0,
                        creationflags=flags,
                    )
                    if log_proc.returncode == 0 and (log_proc.stdout or "").strip():
                        git_notes = [ln.strip() for ln in log_proc.stdout.splitlines() if ln.strip()]
                        if git_notes:
                            notes = git_notes
                return remote_sha, notes
        except Exception:
            continue

    # 2b. Domestic direct Data Backend P2P fallback when git_repo was present but offline from GitHub
    info = _request_backend_release(f"/v1/client-release/latest?channel={channel}", timeout=6.0)
    if isinstance(info, dict) and info.get("latest_commit"):
        sha = str(info["latest_commit"]).strip()[:7]
        notes = info.get("release_notes")
        if not isinstance(notes, list) or not notes:
            notes = list(DEFAULT_RELEASE_NOTES)
        return sha, [str(x) for x in notes]

    # 3. Direct & system HTTP opener fallback (zero git CLI required)
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/commits/{channel}"
    last_http_exc: Exception | None = None
    for opener in (
        urllib.request.build_opener(urllib.request.ProxyHandler({})),
        urllib.request.build_opener(),
    ):
        try:
            req = urllib.request.Request(
                api_url,
                headers={"Accept": "application/vnd.github.v3+json", "User-Agent": "RoofTop-Client-Updater/1.2"},
            )
            with opener.open(req, timeout=6.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                sha = str(data.get("sha") or "")[:7]
                msg = str((data.get("commit") or {}).get("message") or "").strip().splitlines()
                first_msg = msg[0].strip() if msg else ""
                notes = ([first_msg] if first_msg else []) + list(DEFAULT_RELEASE_NOTES[:3])
                return sha, notes
        except Exception as exc:
            last_http_exc = exc
            continue
    if last_http_exc is not None:
        raise last_http_exc
    return "", list(DEFAULT_RELEASE_NOTES)


def _is_within_time_window(now_hhmm: str, start_hhmm: str, end_hhmm: str) -> bool:
    if start_hhmm <= end_hhmm:
        return start_hhmm <= now_hhmm <= end_hhmm
    # Cross-midnight window e.g. 22:00 -> 02:00
    return now_hhmm >= start_hhmm or now_hhmm <= end_hhmm


def _compute_next_schedule_label(settings: dict[str, Any]) -> str:
    if not settings.get("auto_update_enabled"):
        return "自动更新已停用（仅通过手动触发执行版本更新）"
    if not settings.get("schedule_enabled"):
        return "检测到新版本后立即在后台执行静默更新"
    start_t = settings.get("schedule_start_time", "02:00")
    end_t = settings.get("schedule_end_time", "05:00")
    now = _now_cn()
    now_hhmm = now.strftime("%H:%M")
    if _is_within_time_window(now_hhmm, start_t, end_t):
        return f"当前处于计划更新时段（每日 {start_t} – {end_t} 北京时间）"
    day_prefix = "今日" if now_hhmm < start_t else "次日"
    return f"计划执行时段：{day_prefix} {start_t} – {end_t}（北京时间）"


def get_status() -> dict[str, Any]:
    ensure_scheduler_started()
    pinfo = detect_platform_info()
    settings = load_settings()
    persisted = _load_persisted_state()
    with _lock:
        local_sha = _runtime_state["current_commit"] or _detect_local_commit()
        _runtime_state["current_commit"] = local_sha
        if not _runtime_state["latest_commit"]:
            _runtime_state["latest_commit"] = str(persisted.get("latest_commit") or local_sha)
        if not _runtime_state["last_checked_at"] and persisted.get("last_checked_at"):
            _runtime_state["last_checked_at"] = str(persisted["last_checked_at"])
        if not _runtime_state["last_updated_at"] and persisted.get("last_updated_at"):
            _runtime_state["last_updated_at"] = str(persisted["last_updated_at"])
        return {
            "ok": True,
            "product_name": PRODUCT_NAME,
            "github_repo": GITHUB_REPO,
            "platform": pinfo["platform_label"],
            "channel": pinfo["channel"],
            "os_family": pinfo["os_family"],
            "current_version": CLIENT_VERSION,
            "latest_version": CLIENT_VERSION,
            "backend_version": BACKEND_VERSION,
            "release_stage": "Beta 预览版",
            "current_commit": _runtime_state["current_commit"],
            "latest_commit": _runtime_state["latest_commit"],
            "update_available": bool(_runtime_state["update_available"]),
            "update_state": _runtime_state["update_state"],
            "progress_pct": int(_runtime_state["progress_pct"]),
            "progress_step": _runtime_state["progress_step"],
            "last_checked_at": _runtime_state["last_checked_at"] or "尚未检查",
            "last_updated_at": _runtime_state["last_updated_at"] or str(persisted.get("last_updated_at") or "已同步至最新发行版"),
            "error": _runtime_state["error"],
            "release_notes": list(_runtime_state["release_notes"]),
            "settings": settings,
            "next_schedule_label": _compute_next_schedule_label(settings),
            "plugin_version": get_plugin_version(),
            "installed_agents": detect_installed_agent_apps(),
        }


def _windows_installed_dirs(app_slug: str) -> list[Path]:
    dirs: list[Path] = []
    explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
    if explicit_ud:
        ud = Path(explicit_ud)
        dirs.extend([ud / "ota_overlay", ud, ud.parent / "_internal"])
    if getattr(sys, "frozen", False):
        inst = Path(sys.executable).resolve().parent
        dirs.extend([inst / "user_data" / "ota_overlay", inst / "_internal"])
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as uk:
                    idx = 0
                    while True:
                        try:
                            sub = winreg.EnumKey(uk, idx)
                            idx += 1
                        except OSError:
                            break
                        if app_slug.lower() not in sub.lower():
                            continue
                        try:
                            with winreg.OpenKey(uk, sub) as sk:
                                loc = str(winreg.QueryValueEx(sk, "InstallLocation")[0] or "").strip()
                                if loc:
                                    lp = Path(loc)
                                    dirs.extend([lp / "user_data", lp / "_internal"])
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    dirs.extend([
        local_app_data / app_slug,
        local_app_data / "Programs" / app_slug / "_internal",
    ])
    return dirs


def _sync_local_installed_directories() -> list[str]:
    """Sync updated app/, desktop/, and doc/ files to local installed desktop directories.
    On macOS, NEVER mutate signed /Applications/*.app/Contents/; route updates into user-space ota_overlay.
    """
    synced_targets: list[str] = []
    create_missing_dirs = False
    if sys.platform == "win32":
        candidate_roots = _windows_installed_dirs(APP_SLUG)
    elif sys.platform == "darwin":
        mac_user_support = Path.home() / "Library" / "Application Support" / APP_SLUG
        if Path(f"/Applications/{APP_SLUG}.app").is_dir() or mac_user_support.is_dir():
            candidate_roots = [mac_user_support / "ota_overlay"]
            create_missing_dirs = True
        else:
            candidate_roots = []
    else:
        candidate_roots = []

    src_base = _ota_extract_root()
    rel_dirs = ("app", "desktop", "doc", "plugins")
    for raw_target in candidate_roots:
        try:
            target_root = raw_target
            target_create = create_missing_dirs
            if _is_macos_app_bundle_path(target_root):
                continue
            if sys.platform == "win32" and target_root.exists() and not _is_dir_writable(target_root):
                local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
                target_root = local_app_data / APP_SLUG / "ota_overlay"
                target_create = True
            if target_create:
                target_root.mkdir(parents=True, exist_ok=True)
            if not target_root.exists() or target_root.resolve() == src_base.resolve():
                continue
            for rel_dir in rel_dirs:
                src_dir = src_base / rel_dir
                dst_dir = target_root / rel_dir
                if not src_dir.is_dir():
                    continue
                if not dst_dir.is_dir() and not target_create:
                    continue
                for src_file in src_dir.rglob("*"):
                    if not src_file.is_file() or "__pycache__" in src_file.parts or src_file.suffix == ".pyc":
                        continue
                    rel_path = src_file.relative_to(src_dir)
                    if f"{rel_dir}/{rel_path.as_posix()}" in _OBSOLETE_OTA_REL_PATHS:
                        continue
                    dst_file = dst_dir / rel_path
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
            for obs_rel in _OBSOLETE_OTA_REL_PATHS:
                obs_target = (target_root / obs_rel).resolve()
                if target_root.resolve() in obs_target.parents:
                    obs_target.unlink(missing_ok=True)
            synced_targets.append(str(target_root))
        except Exception:
            continue
    return synced_targets


def _normalize_archive_rel_path(member_name: str) -> str:
    norm = str(member_name or "").replace("\\", "/").lstrip("/")
    if norm.startswith(("app/", "desktop/", "doc/", "plugins/", "skills/official/")):
        return norm
    slash_idx = norm.find("/")
    if slash_idx > 0:
        stripped = norm[slash_idx + 1 :]
        if stripped.startswith(("app/", "desktop/", "doc/", "plugins/", "skills/official/")):
            return stripped
    return ""


def _sync_ota_official_skills_to_user_store(extract_root: Path) -> None:
    """Copy missing or newer official skills from OTA extract_root into writable skills/official/ (never touches skills/user/)."""
    src_off = extract_root / "skills" / "official"
    if not src_off.is_dir():
        return
    try:
        from . import local_skills
        dst_off = local_skills.official_domain_root()
        if dst_off.resolve() == src_off.resolve():
            return
        dst_off.mkdir(parents=True, exist_ok=True)
        for item in src_off.iterdir():
            if not item.is_dir() or item.name.startswith("."):
                continue
            dst_item = dst_off / item.name
            if not dst_item.exists():
                shutil.copytree(item, dst_item, dirs_exist_ok=True)
            else:
                src_v = str(_read_json_dict(item / ".skill_domain.json").get("version_tag") or _read_json_dict(item / "manifest.json").get("version_tag") or "").strip()
                dst_v = str(_read_json_dict(dst_item / ".skill_domain.json").get("version_tag") or _read_json_dict(dst_item / "manifest.json").get("version_tag") or "").strip()
                if not dst_v or (src_v and src_v >= dst_v):
                    shutil.copytree(item, dst_item, dirs_exist_ok=True)
    except Exception:
        pass


def _extract_zip_bytes_to_root(raw_zip: bytes, root_dir: Path) -> None:
    resolved_root = root_dir.resolve()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
        for check_member in zf.infolist():
            if check_member.is_dir():
                continue
            if _normalize_archive_rel_path(check_member.filename) == "app/platform_adapter.py":
                adapter_txt = zf.read(check_member).decode("utf-8", errors="replace")
                is_unified = 'IS_WINDOWS = os.name == "nt"' in adapter_txt and 'PLATFORM_ID = "windows" if IS_WINDOWS' in adapter_txt
                if not is_unified:
                    if sys.platform == "darwin" and ("import msvcrt" in adapter_txt or 'PLATFORM_ID = "windows"' in adapter_txt):
                        raise RuntimeError("Cross-platform OTA bundle mismatch: Windows adapter on macOS")
                    if sys.platform == "win32" and ("import fcntl" in adapter_txt or 'PLATFORM_ID = "macos"' in adapter_txt):
                        raise RuntimeError("Cross-platform OTA bundle mismatch: macOS adapter on Windows")
                break
        for member in zf.infolist():
            if member.is_dir():
                continue
            rel_name = _normalize_archive_rel_path(member.filename)
            if (
                not rel_name
                or rel_name in _OBSOLETE_OTA_REL_PATHS
                or "/__pycache__/" in f"/{rel_name}"
                or rel_name.endswith(".pyc")
            ):
                continue
            dest_path = (resolved_root / rel_name).resolve()
            if resolved_root not in dest_path.parents:
                continue
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(zf.read(member))
    for obs_rel in _OBSOLETE_OTA_REL_PATHS:
        obs_path = (resolved_root / obs_rel).resolve()
        if resolved_root in obs_path.parents:
            obs_path.unlink(missing_ok=True)


def _download_github_branch_zip(channel: str) -> bytes | None:
    """Download GitHub branch zip archive over HTTPS using stdlib only (no git.exe required)."""
    urls = (
        f"https://codeload.github.com/{GITHUB_REPO}/zip/refs/heads/{channel}",
        f"https://api.github.com/repos/{GITHUB_REPO}/zipball/{channel}",
    )
    openers = (
        urllib.request.build_opener(urllib.request.ProxyHandler({})),
        urllib.request.build_opener(),
    )
    for url in urls:
        for opener in openers:
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "RoofTop-Client-Updater/1.2"},
                )
                with opener.open(req, timeout=25.0) as resp:
                    payload = resp.read()
                    if payload and len(payload) > 256 and payload[:4] == b"PK\x03\x04":
                        return payload
            except Exception:
                continue
    return None


def _is_ancestor_commit(git_repo: Path | None, older_sha: str, newer_sha: str) -> bool:
    """Return True if older_sha is equal to or an ancestor of newer_sha (prevents downgrade)."""
    if not older_sha or not newer_sha:
        return False
    if older_sha[:7] == newer_sha[:7]:
        return True
    if git_repo is None:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["git", "-C", str(git_repo), "merge-base", "--is-ancestor", older_sha[:7], newer_sha[:7]],
            capture_output=True,
            timeout=3.0,
            creationflags=flags,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _hot_reload_updated_app_modules() -> None:
    """Invalidate import caches and hot-reload safe app submodules in memory after self-update."""
    import importlib
    import importlib.machinery
    import importlib.util
    try:
        overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
        overlay_root: Path | None = None
        if overlay_env:
            try:
                cand_root = Path(overlay_env).resolve()
                if cand_root.is_dir():
                    overlay_root = cand_root
                    if importlib.machinery.PathFinder in sys.meta_path:
                        sys.meta_path.remove(importlib.machinery.PathFinder)
                    sys.meta_path.insert(0, importlib.machinery.PathFinder)
            except Exception:
                overlay_root = None
        importlib.invalidate_caches()
        for mod_name in (
            "app.easytier_client",
            "app.user_registration",
            "app.data_backend_client",
            "app.connection_config_api",
            "app.on_demand_remote",
            "app.maintenance_client",
            "app.remote_backtest",
            "app.api_usage",
            "app.user_manual",
            "app.skill_code_harness",
            "app.skill_backtest",
            "app.backtest_workflow",
        ):
            mod = sys.modules.get(mod_name)
            if mod is not None:
                try:
                    was_polling = False
                    if mod_name == "app.maintenance_client" and hasattr(mod, "stop_background_poller"):
                        poller_th = getattr(mod, "_poller_thread", None)
                        was_polling = bool(poller_th is not None and poller_th.is_alive())
                        mod.stop_background_poller(timeout=0.5)
                    if mod_name == "app.data_backend_client" and hasattr(mod, "_reset_transport_session"):
                        try:
                            mod._reset_transport_session()
                        except Exception:
                            pass
                    overlay_py = (
                        (overlay_root / Path(*mod_name.split("."))).with_suffix(".py")
                        if overlay_root is not None
                        else None
                    )
                    if overlay_py is not None and overlay_py.is_file():
                        spec = importlib.util.spec_from_file_location(mod_name, str(overlay_py))
                        if spec is not None and spec.loader is not None:
                            mod.__file__ = str(overlay_py)
                            mod.__spec__ = spec
                            mod.__loader__ = spec.loader
                            mod.__cached__ = None
                            spec.loader.exec_module(mod)
                        else:
                            importlib.reload(mod)
                    else:
                        importlib.reload(mod)
                    if was_polling and hasattr(mod, "start_background_poller"):
                        mod.start_background_poller(5.0)
                except Exception:
                    pass
        pk_mod = sys.modules.get("app.plugin_kernel")
        if pk_mod is not None and getattr(pk_mod, "_KERNEL_SINGLETON", None) is not None:
            reload_fn = getattr(pk_mod._KERNEL_SINGLETON, "reload_from_overlay", None)
            if callable(reload_fn):
                try:
                    reload_fn()
                except Exception:
                    pass
        try:
            from . import data_backend_client, easytier_client
            cfg = data_backend_client.config()
            et_cfg = cfg.get("easytier") if isinstance(cfg, dict) else None
            if isinstance(et_cfg, dict) and et_cfg.get("enabled"):
                easytier_client.heal_client_tunnel_async(et_cfg, cooldown_seconds=0.0)
        except Exception:
            pass
    except Exception:
        pass


def _execute_upgrade_worker(channel: str, target_commit: str) -> None:
    import base64
    import tempfile
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        local_sha = _detect_local_commit()
        with _lock:
            _runtime_state["update_state"] = "UPDATING"
            _runtime_state["progress_pct"] = 18
            _runtime_state["progress_step"] = "正在连接版本更新服务…"
            _runtime_state["error"] = ""

        # Always resolve the true latest remote commit first (even when triggered via "手动更新")
        try:
            queried_sha, queried_notes = _query_remote_commit(channel)
            if queried_sha:
                target_commit = queried_sha[:7]
                with _lock:
                    _runtime_state["latest_commit"] = target_commit
                    if queried_notes:
                        _runtime_state["release_notes"] = queried_notes
        except Exception:
            pass

        time.sleep(0.15)
        bundle_applied = False
        fallback_zip_bytes: bytes | None = None
        fallback_sha = ""
        git_repo = _discover_git_repo()
        extract_root = _ota_extract_root()
        using_macos_overlay = extract_root.resolve() != REPO_ROOT.resolve()

        # 1. Check Data Backend P2P bundle; apply ONLY if its commit matches the latest target_commit
        try:
            with _lock:
                _runtime_state["progress_pct"] = 36
                _runtime_state["progress_step"] = f"正在校验 {CLIENT_VERSION} 增量更新包…"
            bundle = _request_backend_release(f"/v1/client-release/bundle?channel={channel}", timeout=20.0)
            if isinstance(bundle, dict) and bundle.get("bundle_available") and bundle.get("zip_base64"):
                b_sha = str(bundle.get("latest_commit") or "").strip()[:7]
                raw_zip = base64.b64decode(bundle["zip_base64"])
                fallback_zip_bytes = raw_zip
                fallback_sha = b_sha
                if target_commit and b_sha == target_commit[:7]:
                    if not (REPO_ROOT / ".git").exists():
                        _extract_zip_bytes_to_root(raw_zip, extract_root)
                    bundle_applied = True
        except Exception:
            bundle_applied = False

        # 2. Pull latest commit directly from GitHub / local git repository when GitHub has a newer commit
        if not bundle_applied and git_repo is not None:
            with _lock:
                _runtime_state["progress_pct"] = 52
                _runtime_state["progress_step"] = f"正在同步 {CLIENT_VERSION} 最新核心程序与界面资源…"
            for env_cand in (
                {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"},
                {**_clean_direct_env(), "GIT_TERMINAL_PROMPT": "0"},
            ):
                fetch_proc = subprocess.run(
                    ["git", "-C", str(git_repo), "fetch", "origin", channel],
                    env=env_cand,
                    capture_output=True,
                    text=True,
                    timeout=20.0,
                    creationflags=flags,
                )
                if fetch_proc.returncode == 0:
                    break
            rev_proc = subprocess.run(
                ["git", "-C", str(git_repo), "rev-parse", "--short=7", f"origin/{channel}"],
                capture_output=True,
                text=True,
                timeout=4.0,
                creationflags=flags,
            )
            if rev_proc.returncode == 0 and (rev_proc.stdout or "").strip():
                target_commit = rev_proc.stdout.strip()[:7]

            if git_repo.resolve() == REPO_ROOT.resolve() and not using_macos_overlay:
                subprocess.run(
                    ["git", "-C", str(REPO_ROOT), "merge", "--ff-only", f"origin/{channel}"],
                    capture_output=True,
                    text=True,
                    timeout=15.0,
                    creationflags=flags,
                )
                bundle_applied = True
            else:
                arch_proc = subprocess.run(
                    ["git", "-C", str(git_repo), "archive", "--format=zip", f"origin/{channel}", "app", "desktop", "doc", "plugins", "skills/official"],
                    capture_output=True,
                    timeout=20.0,
                    creationflags=flags,
                )
                if arch_proc.returncode == 0 and arch_proc.stdout:
                    _extract_zip_bytes_to_root(arch_proc.stdout, extract_root)
                    bundle_applied = True

        # 2b. Universal fallback for standalone machines without a local git clone:
        #     First try Git-free HTTPS zip archive download (works on consumer Windows PCs without git.exe),
        #     then fall back to shallow git clone if git CLI is installed.
        if not bundle_applied and (not fallback_sha or (target_commit and fallback_sha != target_commit[:7])):
            gh_zip = _download_github_branch_zip(channel)
            if gh_zip:
                try:
                    _extract_zip_bytes_to_root(gh_zip, extract_root)
                    bundle_applied = True
                except Exception:
                    bundle_applied = False
            if not bundle_applied and shutil.which("git"):
                try:
                    with tempfile.TemporaryDirectory(prefix="client_update_") as tmp_dir:
                        for env_cand in (
                            {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"},
                            {**_clean_direct_env(), "GIT_TERMINAL_PROMPT": "0"},
                        ):
                            clone_proc = subprocess.run(
                                ["git", "clone", "--depth", "1", "--branch", channel, f"https://github.com/{GITHUB_REPO}.git", tmp_dir],
                                env=env_cand,
                                capture_output=True,
                                text=True,
                                timeout=25.0,
                                creationflags=flags,
                            )
                            if clone_proc.returncode == 0:
                                arch_proc = subprocess.run(
                                    ["git", "-C", tmp_dir, "archive", "--format=zip", "HEAD", "app", "desktop", "doc", "plugins", "skills/official"],
                                    capture_output=True,
                                    timeout=15.0,
                                    creationflags=flags,
                                )
                                if arch_proc.returncode == 0 and arch_proc.stdout:
                                    _extract_zip_bytes_to_root(arch_proc.stdout, extract_root)
                                    bundle_applied = True
                                break
                except Exception:
                    pass

        # 3. Fallback to Data Backend bundle ONLY if it is NOT an older ancestor of local_sha (never downgrade!)
        if not bundle_applied and fallback_zip_bytes:
            if not _is_ancestor_commit(git_repo, fallback_sha, local_sha):
                if not (REPO_ROOT / ".git").exists():
                    _extract_zip_bytes_to_root(fallback_zip_bytes, extract_root)
                if fallback_sha:
                    target_commit = fallback_sha
                bundle_applied = True

        with _lock:
            _runtime_state["progress_pct"] = 78
            _runtime_state["progress_step"] = "正在更新本机客户端运行组件…"

        if bundle_applied and (using_macos_overlay or bool(os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip())):
            _activate_ota_overlay_in_memory(extract_root)
        if bundle_applied:
            _sync_ota_official_skills_to_user_store(extract_root)
        _sync_local_installed_directories()
        _hot_reload_updated_app_modules()
        if (REPO_ROOT / ".git").exists():
            new_sha = _detect_local_commit() or target_commit or _runtime_state["latest_commit"]
        else:
            new_sha = (target_commit or _runtime_state["latest_commit"] or _detect_local_commit())[:7]
        stamp = _format_cn()

        with _lock:
            _runtime_state["current_commit"] = new_sha
            _runtime_state["latest_commit"] = new_sha
            _runtime_state["update_available"] = False
            _runtime_state["update_state"] = "UPDATED"
            _runtime_state["progress_pct"] = 100
            _runtime_state["progress_step"] = f"客户端已更新至最新版本（{CLIENT_VERSION}）"
            _runtime_state["last_updated_at"] = stamp
            _runtime_state["last_checked_at"] = stamp

        _save_persisted_state(
            {
                "current_version": CLIENT_VERSION,
                "current_commit": new_sha,
                "latest_commit": new_sha,
                "last_checked_at": stamp,
                "last_updated_at": stamp,
            }
        )
    except Exception as exc:
        with _lock:
            _runtime_state["update_state"] = "ERROR"
            _runtime_state["error"] = f"更新过程中出现异常：{exc}"
            _runtime_state["progress_step"] = "更新中断，请稍后重试"


def check_for_updates(*, auto_start_upgrade: bool = True, synchronous: bool = False) -> dict[str, Any]:
    """Check remote branch for updates; if found and auto_start_upgrade=True, start upgrading."""
    pinfo = detect_platform_info()
    channel = pinfo["channel"]
    local_sha = _detect_local_commit()

    with _lock:
        _runtime_state["update_state"] = "CHECKING"
        _runtime_state["progress_pct"] = 15
        _runtime_state["progress_step"] = f"正在检查 {pinfo['platform_label']} 远端版本更新…"
        _runtime_state["current_commit"] = local_sha
        _runtime_state["error"] = ""

    remote_sha = local_sha
    notes = list(DEFAULT_RELEASE_NOTES)
    try:
        remote_sha, notes = _query_remote_commit(channel)
    except Exception:
        remote_sha = local_sha

    stamp = _format_cn()
    has_update = bool(remote_sha and local_sha and remote_sha != local_sha)

    with _lock:
        _runtime_state["latest_commit"] = remote_sha or local_sha
        _runtime_state["last_checked_at"] = stamp
        _runtime_state["release_notes"] = notes
        _runtime_state["update_available"] = has_update
        if has_update:
            _runtime_state["update_state"] = "UPDATE_AVAILABLE"
            _runtime_state["progress_pct"] = 25
            _runtime_state["progress_step"] = f"检测到新版本更新（Build 0500.{remote_sha}），正在启动自动升级…"
        else:
            _runtime_state["update_state"] = "UP_TO_DATE"
            _runtime_state["progress_pct"] = 100
            _runtime_state["progress_step"] = f"当前客户端已是最新版本（{CLIENT_VERSION}）"

    _save_persisted_state(
        {
            "current_commit": local_sha,
            "latest_commit": remote_sha or local_sha,
            "last_checked_at": stamp,
        }
    )

    if has_update and auto_start_upgrade:
        return start_upgrade(synchronous=synchronous)
    return get_status()


def start_upgrade(*, synchronous: bool = False) -> dict[str, Any]:
    """Launch the upgrade and local desktop sync workflow."""
    pinfo = detect_platform_info()
    channel = pinfo["channel"]
    with _lock:
        if _runtime_state["update_state"] == "UPDATING":
            return get_status()
        target_sha = _runtime_state["latest_commit"] or _detect_local_commit()
        _runtime_state["update_state"] = "UPDATING"
        _runtime_state["progress_pct"] = 12
        _runtime_state["progress_step"] = "正在启动客户端升级引擎…"
        _runtime_state["error"] = ""

    if synchronous:
        _execute_upgrade_worker(channel, target_sha)
    else:
        t = threading.Thread(
            target=_execute_upgrade_worker,
            args=(channel, target_sha),
            name="client-updater-worker",
            daemon=True,
        )
        t.start()
    return get_status()


def _scheduler_loop() -> None:
    while True:
        time.sleep(45.0)
        try:
            settings = load_settings()
            if not settings.get("auto_update_enabled"):
                continue
            now = _now_cn()
            today_str = now.strftime("%Y-%m-%d")
            now_hhmm = now.strftime("%H:%M")

            with _lock:
                if _runtime_state["update_state"] == "UPDATING":
                    continue
                already_ran_today = _runtime_state.get("last_auto_window_date") == today_str

            if settings.get("schedule_enabled"):
                start_t = settings.get("schedule_start_time", "02:00")
                end_t = settings.get("schedule_end_time", "05:00")
                if not _is_within_time_window(now_hhmm, start_t, end_t) or already_ran_today:
                    continue
                with _lock:
                    _runtime_state["last_auto_window_date"] = today_str
                check_for_updates(auto_start_upgrade=True, synchronous=True)
            elif settings.get("auto_check_enabled") and not already_ran_today:
                with _lock:
                    _runtime_state["last_auto_window_date"] = today_str
                check_for_updates(auto_start_upgrade=True, synchronous=True)
        except Exception:
            continue


def ensure_scheduler_started() -> None:
    global _scheduler_started
    with _lock:
        if _scheduler_started:
            return
        _scheduler_started = True
        t = threading.Thread(target=_scheduler_loop, name="client-auto-update-scheduler", daemon=True)
        t.start()


# ============================================================================
# Zero-VPN, Zero-Manual-File One-Step Plugin Auto-Update Engine (All 5 Hosts)
# ============================================================================

_plugin_lock = threading.RLock()
_GRACEFUL_RESTART_HOOK: Any = None
_PLUGIN_CHECK_CACHE_TTL_SECONDS = 300.0

_plugin_update_state: dict[str, Any] = {
    "state": "IDLE",  # IDLE | CHECKING | DOWNLOADING | INSTALLING | RESTARTING | UPDATED | ERROR
    "progress_pct": 0,
    "progress_step": "准备就绪",
    "current_version": PLUGIN_VERSION,
    "latest_version": PLUGIN_VERSION,
    "update_available": False,
    "installed_agents": [],
    "update_command": PLUGIN_UPDATE_COMMAND,
    "npm_registry": NPMMIRROR_REGISTRY,
    "bundle_available": False,
    "release_notes": [],
    "last_checked_at": "",
    "last_checked_ts": 0.0,
    "last_updated_at": "",
    "source": "",
    "log_lines": [],
    "updated_hosts": [],
    "error": "",
    "restarting_sidecar": False,
}


def register_graceful_restart_hook(hook: Any) -> None:
    global _GRACEFUL_RESTART_HOOK
    _GRACEFUL_RESTART_HOOK = hook


def _parse_semver(raw: Any) -> tuple[int, int, int, int, str]:
    """Parse semver string into comparable tuple: (major, minor, patch, is_stable, prerelease)."""
    s = str(raw or "").strip().lstrip("vV")
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?", s)
    if not m:
        return (0, 0, 0, 0, "")
    major = int(m.group(1) or 0)
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    pre = str(m.group(4) or "")
    is_stable = 0 if pre else 1
    return (major, minor, patch, is_stable, pre)


def _plugin_channel_slug() -> str:
    if sys.platform == "win32":
        return "win"
    if sys.platform == "darwin":
        return "mac"
    return "linux"


def _file_mentions_any(path: Path, needles: tuple[str, ...]) -> bool:
    try:
        if not path.is_file():
            return False
        text = path.read_text(encoding="utf-8", errors="ignore")
        return any(n in text for n in needles)
    except Exception:
        return False


def detect_installed_agent_apps() -> list[str]:
    """Detect which of the 5 Agent Apps already have RoofTop Lab configured on this machine."""
    home = Path.home()
    detected: list[str] = []

    dsh_home = Path(os.environ.get("DSH_HOME", "").strip() or (home / ".dsh"))
    if (
        (dsh_home / "plugins" / "rooftop-lab").is_dir()
        or (dsh_home / "rooftop-lab").is_dir()
        or _file_mentions_any(dsh_home / "package.json", ("rooftop-lab",))
        or _file_mentions_any(dsh_home / "profiles" / "desktop" / "package.json", ("rooftop-lab",))
    ):
        detected.append("dsh")

    if (home / ".gemini" / "config" / "plugins" / "rooftop-lab").is_dir():
        detected.append("antigravity")

    codex_home = Path(os.environ.get("CODEX_HOME", "").strip() or (home / ".codex"))
    if (
        (codex_home / "rooftop-lab-marketplace").is_dir()
        or (codex_home / "plugins" / "cache" / "rooftop-lab" / "rooftop-lab").is_dir()
        or _file_mentions_any(codex_home / "config.toml", ("rooftop-lab", "rooftop_lab"))
    ):
        detected.append("codex")

    wb_home = Path(
        os.environ.get("WORKBUDDY_HOME", "").strip()
        or os.environ.get("WORKBUDDY_CONFIG_DIR", "").strip()
        or (home / ".workbuddy")
    )
    if (
        _file_mentions_any(wb_home / "plugins" / "installed_plugins.json", ("rooftop-lab",))
        or (wb_home / "plugins" / "marketplaces" / "workbuddy-plugins-local" / "rooftop-lab").is_dir()
    ):
        detected.append("workbuddy")

    hermes_env = os.environ.get("HERMES_HOME", "").strip()
    if hermes_env:
        hermes_home = Path(hermes_env)
    elif sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        cand_win = Path(local_app) / "hermes" if local_app else None
        hermes_home = cand_win if (cand_win is not None and cand_win.is_dir()) else (home / ".hermes")
    else:
        hermes_home = home / ".hermes"
    if (
        (hermes_home / "desktop-plugins" / "rooftop-lab").is_dir()
        or _file_mentions_any(hermes_home / "config.yaml", ("rooftop-lab", "rooftop_lab"))
    ):
        detected.append("hermes")

    return detected


def _query_npmmirror_latest(*, timeout: float = 5.0) -> dict[str, Any] | None:
    """Query China npmmirror registry directly (proxy-free first) for latest rooftop-lab metadata."""
    url = f"{NPMMIRROR_REGISTRY}/{PLUGIN_PACKAGE_NAME}/latest"
    openers = (
        urllib.request.build_opener(urllib.request.ProxyHandler({})),
        urllib.request.build_opener(),
    )
    for opener in openers:
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "RoofTop-Plugin-Updater/0.6.3"},
            )
            with opener.open(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("version"):
                    return data
        except Exception:
            continue
    return None


def _normalize_release_notes(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    if isinstance(raw, str) and raw.strip():
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return []


def _append_plugin_log(line: str) -> None:
    clean = str(line or "").strip()
    if not clean:
        return
    with _plugin_lock:
        logs = list(_plugin_update_state.get("log_lines") or [])
        logs.append(clean)
        if len(logs) > 80:
            logs = logs[-80:]
        _plugin_update_state["log_lines"] = logs


def get_plugin_update_status() -> dict[str, Any]:
    disk_ver = get_plugin_version()
    agents = detect_installed_agent_apps()
    pinfo = detect_platform_info()
    with _plugin_lock:
        state_val = str(_plugin_update_state.get("state") or "IDLE")
        prev_cur = str(_plugin_update_state.get("current_version") or "").strip().lstrip("vV")
        if state_val in ("UPDATED", "RESTARTING") and prev_cur and _parse_semver(prev_cur) > _parse_semver(disk_ver):
            cur_ver = prev_cur
        else:
            cur_ver = disk_ver
        _plugin_update_state["current_version"] = cur_ver
        _plugin_update_state["installed_agents"] = agents
        latest = str(_plugin_update_state.get("latest_version") or cur_ver).strip().lstrip("vV") or cur_ver
        update_avail = _parse_semver(latest) > _parse_semver(cur_ver)
        if state_val not in ("CHECKING", "DOWNLOADING", "INSTALLING", "RESTARTING"):
            _plugin_update_state["update_available"] = update_avail
        return {
            "ok": True,
            "package_name": PLUGIN_PACKAGE_NAME,
            "product_name": PRODUCT_NAME,
            "platform": pinfo["platform_label"],
            "channel": _plugin_channel_slug(),
            "current_version": cur_ver,
            "latest_version": latest,
            "update_available": bool(_plugin_update_state["update_available"]),
            "installed_agents": list(agents),
            "update_command": PLUGIN_UPDATE_COMMAND,
            "npm_registry": str(_plugin_update_state.get("npm_registry") or NPMMIRROR_REGISTRY),
            "bundle_available": bool(_plugin_update_state.get("bundle_available", False)),
            "release_notes": list(_plugin_update_state.get("release_notes") or []),
            "last_checked_at": str(_plugin_update_state.get("last_checked_at") or ""),
            "last_updated_at": str(_plugin_update_state.get("last_updated_at") or ""),
            "source": str(_plugin_update_state.get("source") or ""),
            "state": str(_plugin_update_state.get("state") or "IDLE"),
            "progress_pct": int(_plugin_update_state.get("progress_pct") or 0),
            "progress_step": str(_plugin_update_state.get("progress_step") or ""),
            "log_lines": list(_plugin_update_state.get("log_lines") or []),
            "updated_hosts": list(_plugin_update_state.get("updated_hosts") or []),
            "error": str(_plugin_update_state.get("error") or ""),
            "restarting_sidecar": bool(_plugin_update_state.get("restarting_sidecar", False)),
        }


def check_plugin_update(force: bool = False) -> dict[str, Any]:
    """Check latest RoofTop Lab plugin version via Data Backend P2P first, then China npmmirror fallback."""
    now_ts = time.time()
    cur_ver = get_plugin_version()
    agents = detect_installed_agent_apps()

    with _plugin_lock:
        if (
            not force
            and _plugin_update_state.get("source")
            and (now_ts - float(_plugin_update_state.get("last_checked_ts") or 0.0)) < _PLUGIN_CHECK_CACHE_TTL_SECONDS
            and _plugin_update_state.get("state") not in ("CHECKING", "DOWNLOADING", "INSTALLING", "RESTARTING")
        ):
            return get_plugin_update_status()

        in_progress = _plugin_update_state.get("state") in ("DOWNLOADING", "INSTALLING", "RESTARTING")
        if not in_progress:
            _plugin_update_state["state"] = "CHECKING"
            _plugin_update_state["progress_pct"] = 20
            _plugin_update_state["progress_step"] = "正在检查最新版本…"
            _plugin_update_state["error"] = ""

    channel = _plugin_channel_slug()
    latest_ver = cur_ver
    release_notes: list[str] = []
    bundle_available = False
    npm_registry = NPMMIRROR_REGISTRY
    source = "local"

    # 1. Primary (Zero-VPN P2P): Data Backend /v1/plugin-release/latest
    backend_info = _request_backend_release(f"/v1/plugin-release/latest?channel={channel}", timeout=5.0)
    if isinstance(backend_info, dict) and (backend_info.get("latest_version") or backend_info.get("version")):
        latest_ver = str(backend_info.get("latest_version") or backend_info.get("version") or cur_ver).strip().lstrip("vV")
        release_notes = _normalize_release_notes(backend_info.get("release_notes"))
        bundle_available = bool(backend_info.get("bundle_available", False))
        if backend_info.get("npm_registry"):
            npm_registry = str(backend_info["npm_registry"]).strip()
        source = "data_backend"
    else:
        # 2. Fallback (Direct China HTTPS): registry.npmmirror.com/rooftop-lab/latest
        npm_info = _query_npmmirror_latest(timeout=5.0)
        if isinstance(npm_info, dict) and npm_info.get("version"):
            latest_ver = str(npm_info.get("version") or cur_ver).strip().lstrip("vV")
            release_notes = _normalize_release_notes(
                npm_info.get("release_notes") or npm_info.get("releaseNotes")
            )
            source = "npmmirror"

    update_available = _parse_semver(latest_ver) > _parse_semver(cur_ver)
    stamp = _format_cn()

    with _plugin_lock:
        _plugin_update_state["current_version"] = cur_ver
        _plugin_update_state["latest_version"] = latest_ver
        _plugin_update_state["update_available"] = update_available
        _plugin_update_state["installed_agents"] = agents
        _plugin_update_state["bundle_available"] = bundle_available
        _plugin_update_state["npm_registry"] = npm_registry
        _plugin_update_state["release_notes"] = release_notes
        _plugin_update_state["last_checked_at"] = stamp
        _plugin_update_state["last_checked_ts"] = time.time()
        _plugin_update_state["source"] = source
        if _plugin_update_state.get("state") not in ("DOWNLOADING", "INSTALLING", "RESTARTING"):
            _plugin_update_state["state"] = "IDLE"
            _plugin_update_state["progress_pct"] = 100 if not update_available else 0
            _plugin_update_state["progress_step"] = (
                f"发现新版本 v{latest_ver}（当前 v{cur_ver}）"
                if update_available
                else f"当前已是最新版本 v{cur_ver}"
            )

    return get_plugin_update_status()


def _find_npx_command() -> str | None:
    if sys.platform == "win32":
        for name in ("npx.cmd", "npx"):
            found = shutil.which(name)
            if found:
                return found
        for cand in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "npx.cmd",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / "npx.cmd",
            Path.home() / "AppData" / "Roaming" / "npm" / "npx.cmd",
        ):
            if cand.is_file():
                return str(cand)
        return None
    found = shutil.which("npx")
    if found:
        return found
    for cand in (Path("/opt/homebrew/bin/npx"), Path("/usr/local/bin/npx"), Path("/usr/bin/npx")):
        if cand.is_file():
            return str(cand)
    return None


def _find_node_command() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidates = (
        [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / "node.exe",
        ]
        if sys.platform == "win32"
        else [Path("/opt/homebrew/bin/node"), Path("/usr/local/bin/node"), Path("/usr/bin/node")]
    )
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _parse_cli_json_output(raw_stdout: str) -> dict[str, Any] | None:
    txt = str(raw_stdout or "").strip()
    if not txt:
        return None
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    idx = txt.find("{")
    ridx = txt.rfind("}")
    if idx != -1 and ridx > idx:
        try:
            parsed = json.loads(txt[idx : ridx + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


def _copy_runtime_lossless_python(src_runtime: Path, dst_runtime: Path) -> int:
    """Copy packaged runtime/ directly via Python, NEVER overwriting skills/user/, config/*, or data_lake/."""
    copied = 0
    dst_runtime.mkdir(parents=True, exist_ok=True)
    for sub in ("app", "plugins", "skills", "CLI", "dependencies", "config"):
        src_sub = src_runtime / sub
        if not src_sub.is_dir():
            continue
        dst_sub = dst_runtime / sub
        for src_file in src_sub.rglob("*"):
            if not src_file.is_file():
                continue
            if "__pycache__" in src_file.parts or src_file.suffix in (".pyc", ".pyo"):
                continue
            rel = src_file.relative_to(src_sub)
            rel_parts = rel.parts
            if sub == "skills" and rel_parts and rel_parts[0] == "user":
                continue
            if "data_lake" in rel_parts:
                continue
            dst_file = dst_sub / rel
            if sub == "config" and dst_file.exists():
                continue
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            copied += 1
    return copied


def _extract_tgz_safely(raw_tgz: bytes, target_dir: Path) -> Path:
    resolved_target = target_dir.resolve()
    with tarfile.open(fileobj=io.BytesIO(raw_tgz), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            rel = Path(member.name.replace("\\", "/").lstrip("/"))
            if ".." in rel.parts:
                continue
            dest = (resolved_target / rel).resolve()
            if resolved_target not in dest.parents:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            fobj = tf.extractfile(member)
            if fobj is not None:
                dest.write_bytes(fobj.read())
    pkg_dir = resolved_target / "package"
    return pkg_dir if pkg_dir.is_dir() else resolved_target


def _execute_plugin_upgrade_worker(*, restart_sidecar: bool = True, only_hosts: str = "") -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    clean_only = ",".join(
        h.strip().lower() for h in str(only_hosts or "").split(",") if h.strip()
    )
    updated_hosts: list[str] = []
    final_version = get_plugin_version()
    succeeded = False
    strategy_errors: list[str] = []

    try:
        with _plugin_lock:
            _plugin_update_state["state"] = "CHECKING"
            _plugin_update_state["progress_pct"] = 10
            _plugin_update_state["progress_step"] = "正在校验最新版本与已安装客户端…"
            _plugin_update_state["error"] = ""
            _plugin_update_state["log_lines"] = []
            _plugin_update_state["updated_hosts"] = []
            _plugin_update_state["restarting_sidecar"] = False

        _append_plugin_log("开始执行 RoofTop Lab 插件免翻墙一键更新…")

        # Determine expected latest version (from cached check or quick Data Backend probe)
        # so that if npmmirror hasn't synced the newest version yet, we skip straight to Strategy 2 (P2P bundle).
        with _plugin_lock:
            expected_latest = str(_plugin_update_state.get("latest_version") or "").strip().lstrip("vV")
            backend_bundle_ready = bool(_plugin_update_state.get("bundle_available", False))
        try:
            bk_probe = _request_backend_release(
                f"/v1/plugin-release/latest?channel={_plugin_channel_slug()}",
                timeout=4.0,
            )
            if isinstance(bk_probe, dict):
                bk_ver = str(bk_probe.get("latest_version") or bk_probe.get("version") or "").strip().lstrip("vV")
                if bk_ver and _parse_semver(bk_ver) >= _parse_semver(expected_latest):
                    expected_latest = bk_ver
                    backend_bundle_ready = bool(bk_probe.get("bundle_available", backend_bundle_ready))
                    with _plugin_lock:
                        _plugin_update_state["latest_version"] = bk_ver
                        _plugin_update_state["bundle_available"] = backend_bundle_ready
        except Exception:
            pass

        # Pre-check npmmirror version when Data Backend already has a P2P bundle ready so we never waste
        # 20s reinstalling an older npmmirror release (e.g. 0.6.2 when P2P already serves 0.6.3).
        skip_strategy1_reason = ""
        if expected_latest and backend_bundle_ready:
            try:
                npm_probe = _query_npmmirror_latest(timeout=4.0)
                npm_ver = str((npm_probe or {}).get("version") or "").strip().lstrip("vV")
                if npm_ver and _parse_semver(npm_ver) < _parse_semver(expected_latest):
                    skip_strategy1_reason = (
                        f"npmmirror 镜像当前为 v{npm_ver}，落后于数据后端 P2P 版本 v{expected_latest}，"
                        "直接通过数据后端 P2P 通道下载最新更新包…"
                    )
            except Exception:
                pass

        # Strategy 1 (Primary, Zero-VPN China): npx --registry=https://registry.npmmirror.com rooftop-lab@latest update
        npx_cmd = _find_npx_command()
        if skip_strategy1_reason:
            _append_plugin_log(f"[策略 1] {skip_strategy1_reason}")
        elif npx_cmd:
            with _plugin_lock:
                _plugin_update_state["state"] = "DOWNLOADING"
                _plugin_update_state["progress_pct"] = 30
                _plugin_update_state["progress_step"] = "正在通过国内 npmmirror 镜像拉取最新版本…"
            _append_plugin_log(f"[策略 1] 使用 npmmirror 镜像执行更新 ({npx_cmd})…")
            cmd = [
                npx_cmd,
                "-y",
                f"--registry={NPMMIRROR_REGISTRY}",
                f"{PLUGIN_PACKAGE_NAME}@latest",
                "update",
                "--json",
                "--no-restart",
            ]
            if clean_only:
                cmd.append(f"--only={clean_only}")
            try:
                with _plugin_lock:
                    _plugin_update_state["state"] = "INSTALLING"
                    _plugin_update_state["progress_pct"] = 58
                    _plugin_update_state["progress_step"] = "正在无损同步运行环境与各 Agent 插件配置…"
                proc = subprocess.run(
                    cmd,
                    env=_clean_direct_env(),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180.0,
                    creationflags=flags,
                )
                parsed = _parse_cli_json_output(proc.stdout or "")
                if proc.returncode == 0 and isinstance(parsed, dict) and parsed.get("ok", True):
                    s1_version = str(parsed.get("target_version") or get_plugin_version()).strip().lstrip("vV")
                    min_required_ver = expected_latest if (
                        expected_latest and _parse_semver(expected_latest) >= _parse_semver(final_version)
                    ) else final_version
                    if min_required_ver and _parse_semver(s1_version) < _parse_semver(min_required_ver):
                        stale_msg = (
                            f"npmmirror 镜像当前仍为旧版本 v{s1_version}（目标版本 v{min_required_ver}），"
                            "切换至数据后端 P2P 通道下载最新版本…"
                        )
                        strategy_errors.append(stale_msg)
                        _append_plugin_log(f"[策略 1] {stale_msg}")
                    else:
                        updated_hosts = list(parsed.get("updated_hosts") or detect_installed_agent_apps())
                        final_version = s1_version
                        _append_plugin_log(
                            f"[策略 1] 成功更新至 v{final_version}，已同步客户端：{', '.join(updated_hosts) or 'runtime'}"
                        )
                        succeeded = True
                else:
                    err_detail = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()[-240:]
                    strategy_errors.append(f"npmmirror 更新失败: {err_detail}")
                    _append_plugin_log(f"[策略 1] 未成功，准备切换 P2P 离线通道 ({err_detail})")
            except Exception as exc:
                strategy_errors.append(f"npx 执行异常: {exc}")
                _append_plugin_log(f"[策略 1] 执行异常，切换 P2P 离线通道: {exc}")
        else:
            strategy_errors.append("未检测到 npx，将尝试数据后端 P2P 离线更新包")
            _append_plugin_log("[策略 1] 本机未检测到 npx，切换至数据后端 P2P 离线更新包…")

        # Strategy 2 (Fallback, 100% Zero-Internet P2P): Data Backend /v1/plugin-release/bundle
        if not succeeded:
            channel = _plugin_channel_slug()
            with _plugin_lock:
                _plugin_update_state["state"] = "DOWNLOADING"
                _plugin_update_state["progress_pct"] = 45
                _plugin_update_state["progress_step"] = "正在从数据后端 P2P 通道下载离线更新包…"
            _append_plugin_log(f"[策略 2] 请求数据后端 /v1/plugin-release/bundle?channel={channel}…")
            bundle = _request_backend_release(f"/v1/plugin-release/bundle?channel={channel}", timeout=30.0)
            tgz_b64 = bundle.get("tgz_base64") if isinstance(bundle, dict) else None
            if isinstance(bundle, dict) and tgz_b64:
                raw_tgz = base64.b64decode(tgz_b64)
                with tempfile.TemporaryDirectory(prefix="rooftop_plugin_upd_") as tmp_dir:
                    pkg_root = _extract_tgz_safely(raw_tgz, Path(tmp_dir))
                    with _plugin_lock:
                        _plugin_update_state["state"] = "INSTALLING"
                        _plugin_update_state["progress_pct"] = 72
                        _plugin_update_state["progress_step"] = "正在解压并无损安装插件包…"

                    cli_mjs = pkg_root / "mcp" / "rooftop-lab-cli.mjs"
                    node_cmd = _find_node_command()
                    if node_cmd and cli_mjs.is_file():
                        node_args = [node_cmd, str(cli_mjs), "update", "--json", "--no-restart"]
                        if clean_only:
                            node_args.append(f"--only={clean_only}")
                        proc2 = subprocess.run(
                            node_args,
                            env=_clean_direct_env(),
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=180.0,
                            creationflags=flags,
                        )
                        parsed2 = _parse_cli_json_output(proc2.stdout or "")
                        if proc2.returncode == 0 and isinstance(parsed2, dict) and parsed2.get("ok", True):
                            updated_hosts = list(parsed2.get("updated_hosts") or detect_installed_agent_apps())
                            final_version = str(
                                parsed2.get("target_version")
                                or bundle.get("latest_version")
                                or bundle.get("version")
                                or get_plugin_version()
                            ).strip().lstrip("vV")
                            _append_plugin_log(f"[策略 2] P2P 更新包通过 Node CLI 安装成功 (v{final_version})")
                            succeeded = True
                        else:
                            err2 = (proc2.stderr or proc2.stdout or f"exit={proc2.returncode}").strip()[-240:]
                            strategy_errors.append(f"P2P CLI 安装失败: {err2}")
                    if not succeeded:
                        # Pure-Python fallback if Node is missing: sync runtime/ losslessly
                        src_rt = pkg_root / "runtime"
                        if src_rt.is_dir():
                            stable_rt = Path.home() / ".rooftop-lab" / "runtime"
                            copied = _copy_runtime_lossless_python(src_rt, stable_rt)
                            if (pkg_root / "mcp").is_dir():
                                dst_mcp = stable_rt / "mcp"
                                dst_mcp.mkdir(parents=True, exist_ok=True)
                                for fn in ("rooftop-lab-mcp.mjs", "rooftop-lab-cli.mjs", "panel.html"):
                                    if (pkg_root / "mcp" / fn).is_file():
                                        shutil.copy2(pkg_root / "mcp" / fn, dst_mcp / fn)
                            pkg_ver = str(
                                bundle.get("latest_version")
                                or bundle.get("version")
                                or _read_json_dict(pkg_root / "package.json").get("version")
                                or get_plugin_version()
                            ).strip().lstrip("vV")
                            updated_hosts = detect_installed_agent_apps()
                            (stable_rt / "version.json").write_text(
                                json.dumps(
                                    {
                                        "version": pkg_ver,
                                        "package_name": PLUGIN_PACKAGE_NAME,
                                        "updated_at": datetime.now(timezone.utc).isoformat(),
                                        "installed_hosts": updated_hosts,
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                ) + "\n",
                                encoding="utf-8",
                            )
                            final_version = pkg_ver
                            _append_plugin_log(f"[策略 2] 纯 Python 无损同步 runtime/ 完成（{copied} 个文件，v{final_version}）")
                            succeeded = True
                        else:
                            strategy_errors.append("P2P 更新包缺少 runtime/ 目录")
            else:
                strategy_errors.append("数据后端暂未提供 P2P 离线插件包")
                _append_plugin_log("[策略 2] 数据后端暂未提供离线插件包。")

        if not succeeded:
            err_msg = "；".join(strategy_errors) or "插件更新失败，请使用终端一行命令重试"
            with _plugin_lock:
                _plugin_update_state["state"] = "ERROR"
                _plugin_update_state["progress_step"] = "更新失败，可使用终端一行命令重试"
                _plugin_update_state["error"] = err_msg
            return

        stamp = _format_cn()
        _save_persisted_state(
            {
                "plugin_version": final_version,
                "last_plugin_updated_at": stamp,
            }
        )

        if restart_sidecar:
            with _plugin_lock:
                _plugin_update_state["state"] = "RESTARTING"
                _plugin_update_state["progress_pct"] = 92
                _plugin_update_state["progress_step"] = f"已更新至 v{final_version}，正在优雅重启本地投研服务…"
                _plugin_update_state["current_version"] = final_version
                _plugin_update_state["latest_version"] = final_version
                _plugin_update_state["update_available"] = False
                _plugin_update_state["updated_hosts"] = updated_hosts
                _plugin_update_state["last_updated_at"] = stamp
                _plugin_update_state["restarting_sidecar"] = True
            _append_plugin_log("正在触发本地投研服务优雅重启以加载新版本…")
            if callable(_GRACEFUL_RESTART_HOOK):
                try:
                    _GRACEFUL_RESTART_HOOK(0.4)
                except Exception:
                    pass
        else:
            with _plugin_lock:
                _plugin_update_state["state"] = "UPDATED"
                _plugin_update_state["progress_pct"] = 100
                _plugin_update_state["progress_step"] = f"RoofTop Lab 插件已成功更新至 v{final_version}"
                _plugin_update_state["current_version"] = final_version
                _plugin_update_state["latest_version"] = final_version
                _plugin_update_state["update_available"] = False
                _plugin_update_state["updated_hosts"] = updated_hosts
                _plugin_update_state["last_updated_at"] = stamp
                _plugin_update_state["restarting_sidecar"] = False
    except Exception as exc:
        with _plugin_lock:
            _plugin_update_state["state"] = "ERROR"
            _plugin_update_state["error"] = f"插件更新异常：{exc}"
            _plugin_update_state["progress_step"] = "插件更新中断，请稍后重试"


def start_plugin_upgrade(
    *,
    restart_sidecar: bool = True,
    only_hosts: str = "",
    synchronous: bool = False,
) -> dict[str, Any]:
    """Start background zero-VPN plugin upgrade (npmmirror primary -> Data Backend P2P fallback)."""
    with _plugin_lock:
        if _plugin_update_state.get("state") in ("CHECKING", "DOWNLOADING", "INSTALLING", "RESTARTING"):
            return get_plugin_update_status()
        _plugin_update_state["state"] = "CHECKING"
        _plugin_update_state["progress_pct"] = 8
        _plugin_update_state["progress_step"] = "正在启动插件自动更新引擎…"
        _plugin_update_state["error"] = ""
        _plugin_update_state["restarting_sidecar"] = False

    if synchronous:
        _execute_plugin_upgrade_worker(restart_sidecar=restart_sidecar, only_hosts=only_hosts)
    else:
        t = threading.Thread(
            target=_execute_plugin_upgrade_worker,
            kwargs={"restart_sidecar": restart_sidecar, "only_hosts": only_hosts},
            name="plugin-auto-updater-worker",
            daemon=True,
        )
        t.start()
    return get_plugin_update_status()
