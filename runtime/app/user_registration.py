"""Zero-Config Client Registration, Hardware MAC Reporting, Membership Payment & Onboarding.

1. Built-in EasyTier P2P Tunnel Defaults:
   Starts the domestic direct EasyTier tunnel (`127.0.0.1:19770 -> 10.144.70.1:18770`)
   automatically on first launch with zero manual configuration files required.
2. Cross-Platform Physical Hardware MAC Collection:
   Collects physical NIC MAC addresses cleanly on Windows (`CREATE_NO_WINDOW`) and macOS,
   filtering out virtual/VPN/tunnel adapters, normalizing to `AA:BB:CC:DD:EE:FF`, and caching
   in process memory.
3. First-Run User Registration, Live Backend Verification & ¥20/Month Membership Activation:
   Connects to Data Backend `/v1/auth/register`, `/v1/auth/login`, `/v1/auth/verify`, and
   `/v1/account/membership/pay` over the P2P tunnel with `X-Rooftop-Client-Mac`.
"""
from __future__ import annotations

import contextvars
import csv
import ctypes
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import quote
import uuid
import requests

from . import db

CN_TZ = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parents[1]
PRODUCT_ID = "rooftop"
PRODUCT_NAME = "RoofTop Lab"
EXECUTABLE_NAME = "RoofTopInvestment.exe"
MACOS_APP_NAME = "RoofTopInvestment.app"
CLIENT_VERSION = "v0.6.0-plugin"
ENDPOINT_KIND = "agent_plugin"
MEMBERSHIP_PRICE_CNY = 20.0
NEW_USER_PROMO_API_CREDIT_CNY = 10.0
NEW_USER_FREE_TRIAL_DAYS = 14

DEFAULT_TRIAL_EXPIRED_DELETED_NOTICE = (
    "2周免费体验期已结束，请重新注册账号并开通正式会员（¥20/月）以继续使用服务。"
)

REVOKED_SHARED_KEYS = {
    "rtk_mac_9nm-rXAJpKg612kg29XHPgFns1voipR6b2qvnm9vUl7x-6Hb",
}

DEFAULT_EASYTIER_CONFIG: dict = {
    "enabled": True,
    "network_name": "rt_p2p_4a851dcf7a1a2109",
    "network_secret": "rts_bo-Yyc7jA2Cr-4AaxZ-PIPpks3N8Ppr7tWODUv30",
    "server_virtual_ip": "10.144.70.1",
    "remote_gateway_port": 18770,
    "local_forward_port": 19770,
    "bootstrap_peers": [
        "tcp://easytier.weiai.org.cn:11010",
        "tcp://et.sumnight.top:11010",
        "tcp://et1.fuis.top:11010",
        "udp://et1.fuis.top:11010",
    ],
}

DEFAULT_MODELS: list[dict] = [
    {
        "id": "deepseek-flash",
        "model": "deepseek-flash",
        "label": "DeepSeek V4.1 Flash",
        "category": "llm",
        "api_style": "chat",
        "relay_via_backend": True,
    },
    {
        "id": "gpt-6.2-sol",
        "model": "gpt-6.2-sol",
        "label": "GPT-6.2 Sol",
        "category": "llm",
        "api_style": "responses",
        "relay_via_backend": True,
    },
    {
        "id": "gpt-6.2-astra",
        "model": "gpt-6.2-astra",
        "label": "GPT-6.2 Astra",
        "category": "llm",
        "api_style": "responses",
        "relay_via_backend": True,
    },
    {
        "id": "gemini-4-argon",
        "model": "gemini-4-argon",
        "label": "Gemini 4 Argon",
        "category": "llm",
        "api_style": "responses",
        "relay_via_backend": True,
    },
    {
        "id": "gemini-4-carbon",
        "model": "gemini-4-carbon",
        "label": "Gemini 4 Carbon",
        "category": "llm",
        "api_style": "responses",
        "relay_via_backend": True,
    },
    {
        "id": "qwen3-asr-flash-filetrans",
        "model": "qwen3-asr-flash-filetrans",
        "label": "Qwen3 ASR Flash Filetrans",
        "category": "speech",
        "api_style": "dashscope_asr_async",
        "relay_via_backend": True,
    },
    {
        "id": "qwen3.8-omni-flash",
        "model": "qwen3.8-omni-flash",
        "label": "Qwen3.8 Omni Flash",
        "category": "audio",
        "api_style": "responses",
        "relay_via_backend": True,
    },
]

TIER_LABELS = {
    "PERMANENT": "核心终端 (永久豁免)",
    "TRIAL": "新用户2周免费体验",
    "MEMBER": "正式会员 (¥20/月)",
    "UNPAID": "待立即付费 (¥20/月)",
    # Legacy / alias fallback keys so nothing breaks:
    "MEMBER_ACTIVE": "正式会员 (¥20/月)",
    "PAYMENT_REQUIRED": "待立即付费 (¥20/月)",
    "FREE": "新用户2周免费体验",
    "PLUS": "正式会员 (¥20/月)",
    "PRO": "正式会员 (¥20/月)",
}

_VIRTUAL_SUBSTRINGS = (
    "easytier",
    "wintun",
    "virtual",
    "vmware",
    "vbox",
    "virtualbox",
    "hyper-v",
    "vethernet",
    "wsl",
    "loopback",
    "tunnel",
    "teredo",
    "isatap",
    "bluetooth",
    "蓝牙",
    "wan miniport",
    "wi-fi direct",
    "tailscale",
    "zerotier",
    "wireguard",
    "docker",
    "npcap",
    "parallels",
    "thunderbolt bridge",
    "utun",
    "awdl",
    "llw",
)
_VIRTUAL_WORD_RE = re.compile(r"(?:^|[^a-z0-9])(?:tap|tun|tap\d+|tun\d+|bridge\d*)(?:$|[^a-z0-9])", re.IGNORECASE)
_MAC_SIX_OCTET_RE = re.compile(r"^\s*([0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5})\s*$")

_lock = threading.RLock()
_mac_lock = threading.Lock()
_MAC_CACHE: tuple[str, tuple[str, ...]] | None = None
_VERIFY_CACHE_LOCK = threading.Lock()
_VERIFY_CACHE: dict = {"key": None, "ts": 0.0, "result": None}
_REG_CACHE_LOCK = threading.Lock()
_REG_RECORD_CACHE: dict = {"key": None, "data": None}
_REG_RAW_CACHE: dict = {"key": None, "data": None}


def _now_cn() -> str:
    return datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")


def normalize_mac_address(raw: str | None) -> str:
    """Normalize any MAC string into strict uppercase `AA:BB:CC:DD:EE:FF`, or return `""` if invalid."""
    if raw is None:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    cleaned = re.sub(r"[:\-\.\s]", "", s).upper()
    if len(cleaned) != 12 or not re.fullmatch(r"[0-9A-F]{12}", cleaned):
        return ""
    formatted = ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))
    if formatted in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
        return ""
    return formatted


def _is_virtual_adapter_name(label: str) -> bool:
    low = str(label or "").strip().lower()
    if not low:
        return False
    for kw in _VIRTUAL_SUBSTRINGS:
        if kw in low:
            return True
    return bool(_VIRTUAL_WORD_RE.search(low))


def _decode_subprocess_bytes(raw: bytes) -> str:
    if not raw:
        return ""
    for enc in ("utf-8", "gbk", "cp936", "mbcs"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def _parse_windows_ipconfig_output(text: str) -> list[str]:
    found: list[str] = []
    cur_header = ""
    cur_desc = ""
    cur_mac = ""

    def _flush() -> None:
        nonlocal cur_header, cur_desc, cur_mac
        if cur_mac and not _is_virtual_adapter_name(f"{cur_header} {cur_desc}"):
            norm = normalize_mac_address(cur_mac)
            if norm and norm not in found:
                found.append(norm)
        cur_desc = ""
        cur_mac = ""

    for raw_line in (text or "").splitlines():
        if not raw_line.strip():
            continue
        if not raw_line[0].isspace():
            _flush()
            cur_header = raw_line.strip()
            continue
        if ":" not in raw_line:
            continue
        key_part, val_part = raw_line.split(":", 1)
        key_low = key_part.strip().lower()
        val_str = val_part.strip()
        if "description" in key_low or "描述" in key_low:
            cur_desc = val_str
        elif "physical address" in key_low or "物理地址" in key_low:
            m = _MAC_SIX_OCTET_RE.match(val_str)
            if m:
                cur_mac = m.group(1)
    _flush()
    return found


def _parse_windows_getmac_csv_output(text: str) -> list[str]:
    found: list[str] = []
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return found
    try:
        reader = csv.reader(io.StringIO("\n".join(lines)))
        for idx, row in enumerate(reader):
            if not row:
                continue
            # Skip header row if no cell is a 6-octet MAC
            mac_cell = ""
            meta_cells: list[str] = []
            for cell in row:
                m = _MAC_SIX_OCTET_RE.match(str(cell or "").strip())
                if m and not mac_cell:
                    mac_cell = m.group(1)
                else:
                    meta_cells.append(str(cell or ""))
            if not mac_cell:
                if idx == 0:
                    continue
                continue
            if _is_virtual_adapter_name(" ".join(meta_cells)):
                continue
            norm = normalize_mac_address(mac_cell)
            if norm and norm not in found:
                found.append(norm)
    except Exception:
        pass
    return found


def _collect_windows_macs() -> list[str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    found: list[str] = []
    try:
        res = subprocess.run(
            ["ipconfig", "/all"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=3.5,
            check=False,
            creationflags=flags,
        )
        out = res.stdout if isinstance(res.stdout, bytes) else str(res.stdout or "").encode("utf-8")
        found.extend(_parse_windows_ipconfig_output(_decode_subprocess_bytes(out)))
    except Exception:
        pass
    if not found:
        try:
            res = subprocess.run(
                ["getmac", "/v", "/fo", "csv"],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=4.0,
                check=False,
                creationflags=flags,
            )
            out = res.stdout if isinstance(res.stdout, bytes) else str(res.stdout or "").encode("utf-8")
            found.extend(_parse_windows_getmac_csv_output(_decode_subprocess_bytes(out)))
        except Exception:
            pass
    return found


def _parse_macos_networksetup_output(text: str) -> list[str]:
    found: list[str] = []
    port_name = ""
    device_name = ""
    eth_addr = ""

    def _flush() -> None:
        nonlocal port_name, device_name, eth_addr
        if eth_addr and not _is_virtual_adapter_name(f"{port_name} {device_name}"):
            norm = normalize_mac_address(eth_addr)
            if norm and norm not in found:
                found.append(norm)
        port_name = ""
        device_name = ""
        eth_addr = ""

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            _flush()
            continue
        low = line.lower()
        if low.startswith("hardware port:"):
            _flush()
            port_name = line.split(":", 1)[1].strip()
        elif low.startswith("device:"):
            device_name = line.split(":", 1)[1].strip()
        elif low.startswith("ethernet address:"):
            eth_addr = line.split(":", 1)[1].strip()
    _flush()
    return found


def _collect_macos_macs() -> list[str]:
    found: list[str] = []
    try:
        res = subprocess.run(
            ["networksetup", "-listallhardwareports"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=3.5,
            check=False,
        )
        out = res.stdout.decode("utf-8", errors="ignore") if isinstance(res.stdout, bytes) else str(res.stdout or "")
        found.extend(_parse_macos_networksetup_output(out))
    except Exception:
        pass
    if not found:
        for iface in ("en0", "en1"):
            try:
                res = subprocess.run(
                    ["ifconfig", iface],
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    timeout=2.5,
                    check=False,
                )
                out = res.stdout.decode("utf-8", errors="ignore") if isinstance(res.stdout, bytes) else str(res.stdout or "")
                for m in re.finditer(r"\bether\s+([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})\b", out):
                    norm = normalize_mac_address(m.group(1))
                    if norm and norm not in found:
                        found.append(norm)
            except Exception:
                continue
    return found


def _collect_linux_macs() -> list[str]:
    found: list[str] = []
    net_root = Path("/sys/class/net")
    if not net_root.is_dir():
        return found
    for entry in sorted(net_root.iterdir(), key=lambda p: p.name):
        name = entry.name
        if name == "lo" or _is_virtual_adapter_name(name):
            continue
        try:
            if "virtual" in str(entry.resolve()).lower():
                continue
            raw = (entry / "address").read_text(encoding="utf-8").strip()
            norm = normalize_mac_address(raw)
            if norm and norm not in found:
                found.append(norm)
        except Exception:
            continue
    return found


def _uuid_node_fallback_mac() -> str:
    try:
        node = int(uuid.getnode())
    except Exception:
        return ""
    # RFC 4122: multicast bit (bit 40) == 1 indicates a random generated pseudo-MAC, not real hardware.
    if ((node >> 40) & 1) != 0:
        return ""
    return normalize_mac_address(f"{node:012X}")


def reset_mac_cache() -> None:
    global _MAC_CACHE
    with _mac_lock:
        _MAC_CACHE = None


def get_device_mac_addresses(*, force_refresh: bool = False) -> tuple[str, list[str]]:
    """Return `(primary_mac, all_physical_macs)` normalized to `AA:BB:CC:DD:EE:FF` and cached in memory."""
    global _MAC_CACHE
    env_raw = os.environ.get("ROOFTOP_TEST_MAC_ADDRESS", "").strip()
    if env_raw:
        override_macs: list[str] = []
        for token in re.split(r"[,;\s]+", env_raw):
            norm = normalize_mac_address(token)
            if norm and norm not in override_macs:
                override_macs.append(norm)
        if override_macs:
            return override_macs[0], list(override_macs)

    with _mac_lock:
        if not force_refresh and _MAC_CACHE is not None:
            return _MAC_CACHE[0], list(_MAC_CACHE[1])

        if sys.platform == "win32":
            collected = _collect_windows_macs()
        elif sys.platform == "darwin":
            collected = _collect_macos_macs()
        else:
            collected = _collect_linux_macs()

        # Filter out multicast addresses and prefer globally unique IEEE OUI MACs over locally administered ones
        universal: list[str] = []
        local_admin: list[str] = []
        for m in collected:
            first_octet = int(m[:2], 16)
            if (first_octet & 0x01) != 0:
                continue
            if (first_octet & 0x02) == 0:
                if m not in universal:
                    universal.append(m)
            else:
                if m not in local_admin:
                    local_admin.append(m)

        ordered = universal + local_admin
        if not ordered:
            fb = _uuid_node_fallback_mac()
            if fb:
                ordered = [fb]

        primary = ordered[0] if ordered else ""
        _MAC_CACHE = (primary, tuple(ordered))
        return primary, list(ordered)


def _detect_platform_label() -> str:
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
        return f"Windows {rel} ({arch})"
    if sys_name == "Darwin":
        arch = "Apple Silicon / arm64" if mach in ("arm64", "aarch64") else "Intel / x64"
        return f"macOS ({arch})"
    return f"{sys_name or 'Linux'} ({mach or 'x64'})"


def _hostname() -> str:
    try:
        return socket.gethostname().strip() or "client-device"
    except Exception:
        return "client-device"


_REQUEST_AGENT_APP_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("rooftop_request_agent_app", default="")
_AGENT_HOST_LOCK = threading.Lock()
_LAST_ACTIVE_AGENT_APP: str = ""
_HARDWARE_CACHE_LOCK = threading.Lock()
_HARDWARE_DEVICE_CACHE: str | None = None

_AGENT_APP_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("deepseek-harness", "deepseek harness", "dsh-desktop", "dsh-web", "dsh"), "DeepSeek Harness (DSH)"),
    (("google-antigravity", "antigravity", "gemini-antigravity", "agy"), "Google Antigravity"),
    (("openai-codex", "codex-mcp-client", "codex-app", "codex-cli", "codex"), "OpenAI Codex"),
    (("tencent-workbuddy", "tencent workbuddy", "workbuddy-app", "workbuddy", "codebuddy-code", "codebuddy"), "Tencent WorkBuddy"),
    (("hermes-agent", "nous-hermes", "hermes"), "Hermes Agent"),
    (("claude-code", "claude_code", "claude desktop", "claude-desktop", "claude"), "Claude Code"),
    (("cursor-ide", "cursor"), "Cursor"),
    (("windsurf", "codeium-windsurf"), "Windsurf"),
    (("cline",), "Cline"),
    (("roo-code", "roocode"), "Roo Code"),
    (("zed",), "Zed Agent"),
)

_GENERIC_OEM_STRINGS = {
    "",
    "system manufacturer",
    "system product name",
    "to be filled by o.e.m.",
    "default string",
    "oem",
    "none",
    "n/a",
    "not specified",
    "unknown",
    "standard pc",
}


def normalize_agent_app_name(raw: str | None) -> str:
    """Normalize raw MCP clientInfo / header / env agent identifier into a canonical Agent App display name."""
    s = str(raw or "").strip()
    if not s:
        return ""
    low = s.lower()
    for needles, canonical in _AGENT_APP_ALIASES:
        for needle in needles:
            if low == needle or needle in low:
                return canonical
    return s[:64]


def _active_agent_persist_path() -> Path:
    return db.DATA_LAKE / "config" / "active_agent_host.json"


def _detect_env_agent_app() -> str:
    for env_key in ("ROOFTOP_AGENT_APP", "ROOFTOP_HOST_AGENT", "MCP_CLIENT_NAME"):
        val = normalize_agent_app_name(os.environ.get(env_key, ""))
        if val:
            return val
    if os.environ.get("DSH_HOME") or os.environ.get("DSH_PROFILE"):
        return "DeepSeek Harness (DSH)"
    if any(k.startswith("ANTIGRAVITY_") for k in os.environ):
        return "Google Antigravity"
    if os.environ.get("CODEX_HOME") or any(k.startswith("CODEX_") for k in os.environ):
        return "OpenAI Codex"
    if os.environ.get("WORKBUDDY_CONFIG_DIR") or os.environ.get("WORKBUDDY_HOME") or any(k.startswith("WORKBUDDY_") for k in os.environ):
        return "Tencent WorkBuddy"
    plug_root = str(os.environ.get("PLUGIN_ROOT") or "").replace("\\", "/").lower()
    if "/.workbuddy/" in plug_root:
        return "Tencent WorkBuddy"
    if os.environ.get("HERMES_HOME") or any(k.startswith("HERMES_") for k in os.environ):
        return "Hermes Agent"
    if any(k.startswith("CLAUDE_CODE") for k in os.environ):
        return "Claude Code"
    if any(k.startswith("CURSOR_") for k in os.environ):
        return "Cursor"
    return ""


def record_active_agent_app(raw_agent_app: str | None) -> str:
    """Record the latest active Agent App in memory and persist a lightweight hint for background workers."""
    global _LAST_ACTIVE_AGENT_APP
    norm = normalize_agent_app_name(raw_agent_app)
    if not norm:
        return get_active_agent_app()
    with _AGENT_HOST_LOCK:
        changed = norm != _LAST_ACTIVE_AGENT_APP
        _LAST_ACTIVE_AGENT_APP = norm
    if changed and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        try:
            target = _active_agent_persist_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps({"agent_app": norm, "updated_at": _now_cn()}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass
    return norm


class _RequestAgentAppScope:
    def __init__(self, raw_agent_app: str | None):
        norm = normalize_agent_app_name(raw_agent_app)
        self._norm = norm
        self._token: contextvars.Token[str] | None = None

    def __enter__(self) -> str:
        if self._norm:
            self._token = _REQUEST_AGENT_APP_CTX.set(self._norm)
            record_active_agent_app(self._norm)
        return get_active_agent_app()

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            try:
                _REQUEST_AGENT_APP_CTX.reset(self._token)
            except Exception:
                pass


def activate_request_agent_app(raw_agent_app: str | None) -> _RequestAgentAppScope:
    """Context manager scoping an incoming HTTP request's `X-Rooftop-Agent-App` header."""
    return _RequestAgentAppScope(raw_agent_app)


def get_active_agent_app() -> str:
    """Return the active Agent App for the current request or sidecar runtime."""
    global _LAST_ACTIVE_AGENT_APP
    ctx_val = _REQUEST_AGENT_APP_CTX.get()
    if ctx_val:
        return ctx_val
    env_val = _detect_env_agent_app()
    with _AGENT_HOST_LOCK:
        if _LAST_ACTIVE_AGENT_APP:
            return _LAST_ACTIVE_AGENT_APP
        if env_val:
            _LAST_ACTIVE_AGENT_APP = env_val
            return env_val
    try:
        p = _active_agent_persist_path()
        if p.is_file():
            obj = json.loads(p.read_text(encoding="utf-8"))
            persisted = normalize_agent_app_name((obj or {}).get("agent_app"))
            if persisted:
                with _AGENT_HOST_LOCK:
                    _LAST_ACTIVE_AGENT_APP = persisted
                return persisted
    except Exception:
        pass
    return "Coding Agent (MCP)"


def get_scoped_client_instance_id(agent_app: str | None = None) -> str:
    """Build a stable per-Agent-App instance ID so concurrent Agent Apps on one machine are tracked distinctly."""
    base_id = os.environ.setdefault("ROOFTOP_APPLICATION_INSTANCE_ID", uuid.uuid4().hex)
    app_name = normalize_agent_app_name(agent_app) or get_active_agent_app()
    slug = re.sub(r"[^a-z0-9]+", "-", app_name.lower()).strip("-")[:28] or "agent"
    seed = f"{_hostname().lower()}:{base_id}:{slug}"
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]
    return f"plugin-{slug}-{digest}"


def _clean_cpu_brand(raw_cpu: str) -> str:
    s = re.sub(r"\s+", " ", str(raw_cpu or "").strip())
    if not s:
        return ""
    s = re.sub(r"\((?:R|TM|C)\)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d+-Core Processor\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\bCPU\s*@\s*[\d.]+\s*GHz\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*@\s*[\d.]+\s*GHz\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" -·,")
    return s[:48]


def detect_hardware_device_type() -> str:
    """Detect physical hardware device form-factor, model, and CPU/chip cross-platform (cached, zero window flash)."""
    global _HARDWARE_DEVICE_CACHE
    with _HARDWARE_CACHE_LOCK:
        if _HARDWARE_DEVICE_CACHE:
            return _HARDWARE_DEVICE_CACHE

    override = os.environ.get("ROOFTOP_HARDWARE_TYPE", "").strip()
    if override:
        with _HARDWARE_CACHE_LOCK:
            _HARDWARE_DEVICE_CACHE = override[:96]
            return _HARDWARE_DEVICE_CACHE

    sys_name = platform.system().strip()
    mach = platform.machine().strip().lower()
    host_low = _hostname().lower()
    result = ""

    if sys_name == "Windows":
        has_battery = False
        try:
            class _SYSTEM_POWER_STATUS(ctypes.Structure):
                _fields_ = [
                    ("ACLineStatus", ctypes.c_byte),
                    ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte),
                    ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong),
                    ("BatteryFullLifeTime", ctypes.c_ulong),
                ]
            sps = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
                flag = int(sps.BatteryFlag) & 0xFF
                if flag != 128 and flag != 255:
                    has_battery = True
        except Exception:
            pass

        manufacturer = ""
        product_name = ""
        cpu_brand = ""
        try:
            import winreg  # type: ignore[import-not-found]
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
                for val_name, attr in (("SystemManufacturer", "mfg"), ("SystemProductName", "prod")):
                    try:
                        v, _ = winreg.QueryValueEx(k, val_name)
                        sv = str(v or "").strip()
                        if sv.lower() not in _GENERIC_OEM_STRINGS:
                            if attr == "mfg":
                                manufacturer = sv
                            else:
                                product_name = sv
                    except OSError:
                        pass
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as ck:
                v, _ = winreg.QueryValueEx(ck, "ProcessorNameString")
                cpu_brand = _clean_cpu_brand(str(v or ""))
        except Exception:
            cpu_brand = _clean_cpu_brand(platform.processor())

        combined_hint = f"{host_low} {manufacturer.lower()} {product_name.lower()}"
        if any(w in combined_hint for w in ("laptop", "notebook", "thinkpad", "ideapad", "legion", "zephyrus", "zenbook", "vivobook", "surface", "matebook", "magicbook", "macbook", "xps")):
            form_factor = "Windows 笔记本"
        elif any(w in combined_hint for w in ("desktop", "workstation", "station", "tower", "optiplex", "precision")):
            form_factor = "Windows 台式工作站" if "station" in combined_hint or "workstation" in combined_hint else "Windows 台式主机"
        else:
            form_factor = "Windows 笔记本" if has_battery else "Windows 台式主机"

        hw_parts: list[str] = []
        if product_name and manufacturer and manufacturer.lower() not in product_name.lower():
            hw_parts.append(f"{manufacturer} {product_name}"[:36])
        elif product_name:
            hw_parts.append(product_name[:36])
        elif manufacturer:
            hw_parts.append(manufacturer[:24])
        if cpu_brand:
            hw_parts.append(cpu_brand)

        arch = "x64" if mach in ("amd64", "x86_64", "x64") else (mach or "x64")
        detail = " / ".join(hw_parts)
        result = f"{form_factor} · {detail} ({arch})" if detail else f"{form_factor} ({arch})"

    elif sys_name == "Darwin":
        hw_model = ""
        cpu_brand = ""
        for key_name in ("hw.model", "machdep.cpu.brand_string"):
            try:
                out = subprocess.check_output(["sysctl", "-n", key_name], stderr=subprocess.DEVNULL, timeout=1.5).decode("utf-8", errors="ignore").strip()
                if key_name == "hw.model":
                    hw_model = out
                else:
                    cpu_brand = _clean_cpu_brand(out)
            except Exception:
                pass
        m_low = f"{hw_model.lower()} {host_low}"
        if "macbookpro" in m_low or "macbook-pro" in m_low:
            mac_family = "MacBook Pro"
        elif "macbookair" in m_low or "macbook-air" in m_low:
            mac_family = "MacBook Air"
        elif "macmini" in m_low or "mac-mini" in m_low:
            mac_family = "Mac mini"
        elif "macstudio" in m_low or "mac-studio" in m_low:
            mac_family = "Mac Studio"
        elif "imac" in m_low:
            mac_family = "iMac"
        elif "macpro" in m_low or "mac-pro" in m_low:
            mac_family = "Mac Pro"
        else:
            mac_family = "Apple Mac"
        chip = cpu_brand or ("Apple Silicon" if mach in ("arm64", "aarch64") else "Intel x64")
        result = f"{mac_family} · {chip}"
    else:
        arch = mach or "x64"
        cpu_brand = _clean_cpu_brand(platform.processor())
        result = f"{sys_name or 'Linux'} 主机 · {cpu_brand} ({arch})" if cpu_brand else f"{sys_name or 'Linux'} 主机 ({arch})"

    result = result[:96]
    with _HARDWARE_CACHE_LOCK:
        _HARDWARE_DEVICE_CACHE = result
    return result


def _mask_key(raw_key: str) -> str:
    s = str(raw_key or "").strip()
    if not s:
        return "未分配"
    if len(s) <= 14:
        return s[:6] + "••••"
    return f"{s[:12]}••••{s[-4:]}"


def _is_macos_app_bundle_path(path: Path) -> bool:
    return sys.platform == "darwin" and ".app/Contents" in path.as_posix()


def _registration_paths() -> list[Path]:
    paths = [
        db.DATA_LAKE / "config" / "user_registration.json",
    ]
    if not _is_macos_app_bundle_path(REPO_ROOT):
        paths.append(REPO_ROOT / "config" / "user_registration.json")
    if sys.platform == "win32":
        explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
        has_custom_root = False
        if explicit_ud:
            paths.append(Path(explicit_ud) / "data_lake" / "config" / "user_registration.json")
            has_custom_root = True
        if getattr(sys, "frozen", False):
            inst = Path(sys.executable).resolve().parent
            if (inst / "user_data").is_dir() or not explicit_ud:
                paths.append(inst / "user_data" / "data_lake" / "config" / "user_registration.json")
                has_custom_root = True
        if os.environ.get("ARGUS_DATA_LAKE", "").strip():
            has_custom_root = True
        local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        local_app_root = local_app / "RoofTopInvestment"
        if local_app_root.is_dir() or not has_custom_root:
            paths.append(local_app_root / "data_lake" / "config" / "user_registration.json")
    elif sys.platform == "darwin":
        explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
        if explicit_ud:
            paths.append(Path(explicit_ud) / "data_lake" / "config" / "user_registration.json")
        mac_root = Path.home() / "Library" / "Application Support" / "RoofTopInvestment"
        if mac_root.is_dir() or (not explicit_ud and not os.environ.get("ARGUS_DATA_LAKE", "").strip()):
            paths.append(mac_root / "data_lake" / "config" / "user_registration.json")
    unique: list[Path] = []
    for p in paths:
        if p not in unique:
            unique.append(p)
    return unique


def _runtime_config_dirs() -> list[Path]:
    target_dirs = [
        db.DATA_LAKE / "config",
    ]
    if not _is_macos_app_bundle_path(REPO_ROOT):
        target_dirs.append(REPO_ROOT / "config")
    if sys.platform == "win32":
        explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
        if explicit_ud:
            ud = Path(explicit_ud)
            target_dirs.extend([ud / "data_lake" / "config", ud / "config", ud.parent / "_internal" / "config"])
        if getattr(sys, "frozen", False):
            inst = Path(sys.executable).resolve().parent
            target_dirs.extend([
                inst / "user_data" / "data_lake" / "config",
                inst / "user_data" / "config",
                inst / "_internal" / "config",
            ])
        local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        for cand_d in (
            local_app / "RoofTopInvestment" / "data_lake" / "config",
            local_app / "RoofTopInvestment" / "config",
            local_app / "Programs" / "RoofTopInvestment" / "_internal" / "config",
        ):
            if cand_d.parent.is_dir():
                target_dirs.append(cand_d)
    elif sys.platform == "darwin":
        explicit_ud = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
        if explicit_ud:
            ud = Path(explicit_ud)
            target_dirs.extend([ud / "data_lake" / "config", ud / "config"])
        else:
            target_dirs.extend([
                Path.home() / "Library" / "Application Support" / "RoofTopInvestment" / "data_lake" / "config",
                Path.home() / "Library" / "Application Support" / "RoofTopInvestment" / "config",
            ])
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        explicit_api_cfg = os.environ.get("ROOFTOP_API_CONFIG", "").strip()
        if explicit_api_cfg:
            api_parent = Path(explicit_api_cfg).resolve().parent
            if not _is_macos_app_bundle_path(api_parent):
                target_dirs.append(api_parent)
    unique: list[Path] = []
    for d in target_dirs:
        if d not in unique:
            unique.append(d)
    return unique


def _registration_paths_sig(paths: list[Path]) -> tuple:
    sig = []
    for p in paths:
        try:
            st = p.stat()
            sig.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((str(p), None, None))
    return tuple(sig)


def _clone_reg_dict(data: dict) -> dict:
    if not data:
        return {}
    out = dict(data)
    if isinstance(out.get("user"), dict):
        out["user"] = dict(out["user"])
    if isinstance(out.get("mac_addresses"), list):
        out["mac_addresses"] = list(out["mac_addresses"])
    return out


def _invalidate_registration_cache() -> None:
    with _REG_CACHE_LOCK:
        _REG_RECORD_CACHE["key"] = None
        _REG_RECORD_CACHE["data"] = None
        _REG_RAW_CACHE["key"] = None
        _REG_RAW_CACHE["data"] = None


def _load_raw_registration_state() -> dict:
    paths = _registration_paths()
    sig = _registration_paths_sig(paths)
    with _REG_CACHE_LOCK:
        if _REG_RAW_CACHE["key"] == sig and _REG_RAW_CACHE["data"] is not None:
            return _clone_reg_dict(_REG_RAW_CACHE["data"])
    found: dict = {}
    for path in paths:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    found = data
                    break
            except Exception:
                continue
    with _REG_CACHE_LOCK:
        _REG_RAW_CACHE["key"] = sig
        _REG_RAW_CACHE["data"] = _clone_reg_dict(found)
    return _clone_reg_dict(found)


def _load_registration_record() -> dict:
    paths = _registration_paths()
    sig = _registration_paths_sig(paths)
    with _REG_CACHE_LOCK:
        if _REG_RECORD_CACHE["key"] == sig and _REG_RECORD_CACHE["data"] is not None:
            return _clone_reg_dict(_REG_RECORD_CACHE["data"])
    found: dict = {}
    for path in paths:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict) and data.get("registered") and data.get("api_key"):
                    if str(data.get("api_key")).strip() not in REVOKED_SHARED_KEYS:
                        found = data
                        break
            except Exception:
                continue
    with _REG_CACHE_LOCK:
        _REG_RECORD_CACHE["key"] = sig
        _REG_RECORD_CACHE["data"] = _clone_reg_dict(found)
    return _clone_reg_dict(found)


def _save_registration_record(record: dict) -> None:
    payload = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").replace("\u5929\u53f0\u667a\u6295", PRODUCT_NAME)
    for path in _registration_paths():
        if _is_macos_app_bundle_path(path):
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8")
        except Exception:
            continue
    _invalidate_registration_cache()


def default_easytier_config(
    sys_platform: str | None = None,
    *,
    port_pair: tuple[int, int] | None = None,
) -> dict:
    from . import data_backend_client, easytier_client

    pairs = easytier_client.platform_gateway_port_pairs(sys_platform)
    if port_pair is not None and port_pair in pairs:
        active_local, active_remote = port_pair
    else:
        active_local, active_remote = data_backend_client.get_active_port_pair(sys_platform=sys_platform)
    return {
        **DEFAULT_EASYTIER_CONFIG,
        "local_forward_port": active_local,
        "remote_gateway_port": active_remote,
        "port_forwards": [{"local_port": lp, "remote_port": rp} for lp, rp in pairs],
        "bootstrap_peers": list(DEFAULT_EASYTIER_CONFIG["bootstrap_peers"]),
    }


def _write_runtime_api_configs(api_key: str, *, sys_platform: str | None = None) -> None:
    et_cfg = default_easytier_config(sys_platform=sys_platform)
    local_port = et_cfg["local_forward_port"]
    base_url = os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip() or f"http://127.0.0.1:{local_port}"
    api_cfg = {
        "provider": "remote-data-backend",
        "base_url": base_url,
        "relay_base_url": base_url,
        "invoke_endpoint": "/v1/models/invoke",
        "models_endpoint": "/v1/models",
        "preflight_endpoint": "/v1/models/preflight",
        "api_key": api_key,
        "llm_api_key": api_key,
        "remote_documents": True,
        "remote_market": True,
        "remote_models": True,
        "easytier": et_cfg,
        "default_model": "deepseek-flash",
        "models": list(DEFAULT_MODELS),
    }
    legacy_cfg = {
        "base_url": base_url,
        "api_key": api_key,
        "remote_documents": True,
        "remote_models": True,
        "enabled": True,
    }
    api_json = json.dumps(api_cfg, ensure_ascii=False, indent=2) + "\n"
    legacy_json = json.dumps(legacy_cfg, ensure_ascii=False, indent=2) + "\n"
    for d in _runtime_config_dirs():
        if _is_macos_app_bundle_path(d):
            continue
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / "api_config.json").write_text(api_json, encoding="utf-8")
            (d / "rooftop_data_client.json").write_text(legacy_json, encoding="utf-8")
            (d / "data_backend.json").write_text(legacy_json, encoding="utf-8")
        except Exception:
            continue
    if api_key:
        try:
            from . import maintenance_client
            maintenance_client.reset_state()
            maintenance_client.start_background_poller(5.0)
        except Exception:
            pass


def _clear_runtime_api_configs(*, sys_platform: str | None = None) -> None:
    """Clear dead API keys from runtime configs so client stops polling with a deleted user's key."""
    et_cfg = default_easytier_config(sys_platform=sys_platform)
    local_port = et_cfg["local_forward_port"]
    base_url = os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip() or f"http://127.0.0.1:{local_port}"
    cleared_api_cfg = {
        "provider": "remote-data-backend",
        "base_url": base_url,
        "relay_base_url": base_url,
        "invoke_endpoint": "/v1/models/invoke",
        "models_endpoint": "/v1/models",
        "preflight_endpoint": "/v1/models/preflight",
        "api_key": "",
        "llm_api_key": "",
        "enabled": False,
        "remote_documents": False,
        "remote_market": False,
        "remote_models": False,
        "easytier": {**et_cfg, "enabled": False},
        "default_model": "deepseek-flash",
        "models": list(DEFAULT_MODELS),
    }
    cleared_legacy_cfg = {
        "base_url": base_url,
        "api_key": "",
        "remote_documents": False,
        "remote_models": False,
        "remote_market": False,
        "enabled": False,
    }
    api_json = json.dumps(cleared_api_cfg, ensure_ascii=False, indent=2) + "\n"
    legacy_json = json.dumps(cleared_legacy_cfg, ensure_ascii=False, indent=2) + "\n"
    for d in _runtime_config_dirs():
        if _is_macos_app_bundle_path(d):
            continue
        for fname, content in (
            ("api_config.json", api_json),
            ("rooftop_data_client.json", legacy_json),
            ("data_backend.json", legacy_json),
        ):
            target = d / fname
            if target.is_file() or d == (db.DATA_LAKE / "config") or (not _is_macos_app_bundle_path(REPO_ROOT) and d == (REPO_ROOT / "config")):
                try:
                    d.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")
                except Exception:
                    continue


def handle_trial_expired_account_deleted(backend_data: dict | None = None) -> dict:
    """Clear local user_registration.json and dead runtime API keys when 2-week trial expired unpaid."""
    data = backend_data if isinstance(backend_data, dict) else {}
    primary_mac, all_macs = get_device_mac_addresses()
    notice = str(data.get("message") or "").strip() or DEFAULT_TRIAL_EXPIRED_DELETED_NOTICE
    deleted_record = {
        "registered": False,
        "account_deleted_unpaid": True,
        "mac_blacklisted": True,
        "mac_address": primary_mac,
        "mac_addresses": all_macs,
        "membership_price_cny": MEMBERSHIP_PRICE_CNY,
        "status_notice": notice,
        "deleted_at": _now_cn(),
    }
    with _lock:
        _save_registration_record(deleted_record)
        _clear_runtime_api_configs()
    try:
        from . import data_backend_client
        data_backend_client.reset()
    except Exception:
        pass
    try:
        from . import api_usage
        api_usage.invalidate_remote_account_cache()
    except Exception:
        pass
    return deleted_record


def _resolve_membership_fields(user_info: dict | None, *, rec: dict | None = None) -> dict:
    u = dict(user_info) if isinstance(user_info, dict) else {}
    r = rec if isinstance(rec, dict) else {}
    primary_mac, all_macs = get_device_mac_addresses()

    raw_status = str(u.get("membership_status") or "").strip().upper()
    raw_tier = str(u.get("membership_tier") or "").strip().upper()

    mac_blacklisted = bool(u.get("mac_blacklisted", False))
    membership_paid = bool(u.get("membership_paid", False)) or raw_status in ("MEMBER", "MEMBER_ACTIVE", "PERMANENT") or raw_tier in ("MEMBER", "PERMANENT")

    if "data_push_allowed" in u and u.get("data_push_allowed") is not None:
        data_push_allowed = bool(u.get("data_push_allowed"))
    elif raw_status in ("PAYMENT_REQUIRED", "UNPAID") or raw_tier == "UNPAID":
        data_push_allowed = False
    elif mac_blacklisted and not membership_paid and raw_status != "PERMANENT" and raw_tier != "PERMANENT":
        data_push_allowed = False
    else:
        data_push_allowed = True

    if "payment_required" in u and u.get("payment_required") is not None:
        payment_required = bool(u.get("payment_required"))
    else:
        payment_required = not data_push_allowed

    if raw_status == "PERMANENT" or raw_tier == "PERMANENT":
        tier = "PERMANENT"
        status_code = "PERMANENT"
    elif not data_push_allowed or payment_required or raw_status in ("PAYMENT_REQUIRED", "UNPAID") or raw_tier == "UNPAID":
        tier = "UNPAID"
        status_code = raw_status if raw_status in ("PAYMENT_REQUIRED", "UNPAID") else "PAYMENT_REQUIRED"
    elif membership_paid or raw_status in ("MEMBER", "MEMBER_ACTIVE") or raw_tier == "MEMBER":
        tier = "MEMBER"
        status_code = raw_status if raw_status in ("MEMBER", "MEMBER_ACTIVE") else "MEMBER"
    else:
        tier = "TRIAL"
        status_code = raw_status or "TRIAL"

    label = str(u.get("membership_label") or "").strip()
    if not label or label in ("省心 Plus", "免费版 Free", "尊享 Pro"):
        label = TIER_LABELS.get(tier, TIER_LABELS["TRIAL"])

    trial_eligible = bool(u.get("trial_eligible", not mac_blacklisted))
    trial_expires_at = str(u.get("trial_expires_at") or "").strip()
    reg_at_str = str(u.get("registered_at") or u.get("created_at") or r.get("registered_at") or r.get("created_at") or "").strip()
    if not trial_expires_at and tier == "TRIAL" and trial_eligible and reg_at_str:
        try:
            reg_dt = datetime.fromisoformat(reg_at_str.replace("Z", "+00:00"))
            if reg_dt.tzinfo is None:
                reg_dt = reg_dt.replace(tzinfo=CN_TZ)
            trial_expires_at = (reg_dt + timedelta(days=NEW_USER_FREE_TRIAL_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    trial_days_remaining = u.get("trial_days_remaining")
    if trial_days_remaining is None and tier == "TRIAL" and trial_expires_at:
        try:
            exp_dt = datetime.fromisoformat(trial_expires_at.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=CN_TZ)
            rem_sec = (exp_dt - datetime.now(CN_TZ)).total_seconds()
            trial_days_remaining = max(0, int((rem_sec + 86399) // 86400))
        except Exception:
            trial_days_remaining = None

    balance_val = u.get("balance_cny")
    if balance_val is None:
        try:
            from . import api_usage
            balance_val = float(api_usage._load_ledger().get("balance_cny") or 0.0)
        except Exception:
            balance_val = 0.0
    else:
        try:
            balance_val = round(float(balance_val), 4)
        except (TypeError, ValueError):
            balance_val = 0.0

    raw_promo_credit = u.get("promo_api_credit_cny")
    if raw_promo_credit is None and isinstance(r.get("user"), dict):
        raw_promo_credit = r["user"].get("promo_api_credit_cny")
    try:
        promo_api_credit_cny = round(float(raw_promo_credit or 0.0), 4)
    except (TypeError, ValueError):
        promo_api_credit_cny = 0.0

    return {
        "user_id": str(u.get("user_id") or r.get("user_id") or "").strip(),
        "username": str(u.get("username") or r.get("username") or "").strip(),
        "display_name": str(u.get("display_name") or r.get("display_name") or u.get("username") or r.get("username") or "").strip(),
        "email": str(u.get("email") or "").strip(),
        "organization": str(u.get("organization") or "").strip(),
        "registered_at": str(u.get("registered_at") or r.get("registered_at") or "").strip(),
        "mac_address": normalize_mac_address(u.get("mac_address")) or primary_mac,
        "mac_addresses": u.get("mac_addresses") if isinstance(u.get("mac_addresses"), list) and u.get("mac_addresses") else all_macs,
        "membership_status": status_code,
        "membership_tier": tier,
        "membership_label": label,
        "membership_price_cny": MEMBERSHIP_PRICE_CNY,
        "trial_eligible": trial_eligible,
        "trial_days": NEW_USER_FREE_TRIAL_DAYS,
        "trial_expires_at": trial_expires_at,
        "trial_days_remaining": trial_days_remaining,
        "membership_paid": membership_paid,
        "membership_expires_at": str(u.get("membership_expires_at") or "").strip(),
        "mac_blacklisted": mac_blacklisted,
        "data_push_allowed": data_push_allowed,
        "payment_required": payment_required,
        "payment_required_reason": str(u.get("payment_required_reason") or "").strip(),
        "balance_cny": round(float(balance_val or 0.0), 4),
        "promo_api_credit_cny": promo_api_credit_cny,
        "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
    }


def _sync_local_ledger_balance(
    balance_cny: float | int | None,
    *,
    promo_api_credit_cny: float | int | None = None,
    invalidate_cache: bool = False,
) -> None:
    try:
        from . import api_usage
        if balance_cny is not None or promo_api_credit_cny is not None:
            with api_usage._lock:
                ledger = api_usage._load_ledger()
                if balance_cny is not None:
                    ledger["balance_cny"] = max(0.0, round(float(balance_cny), 6))
                if promo_api_credit_cny is not None:
                    ledger["promo_api_credit_cny"] = max(0.0, round(float(promo_api_credit_cny), 4))
                ledger["updated_at"] = _now_cn()
                api_usage._save_ledger(ledger)
        if invalidate_cache:
            api_usage.invalidate_remote_account_cache()
    except Exception:
        pass


def ensure_builtin_tunnel(*, sys_platform: str | None = None) -> dict:
    """Start the built-in EasyTier P2P tunnel using platform-dedicated dual ports even before user registration."""
    from . import easytier_client
    try:
        return easytier_client.ensure_client_tunnel(
            default_easytier_config(sys_platform=sys_platform),
            sys_platform=sys_platform,
        )
    except Exception as exc:
        return {"running": False, "error": str(exc)}


def _backend_base_url(*, sys_platform: str | None = None) -> str:
    env_url = os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip().rstrip("/")
    if env_url:
        return env_url
    from . import data_backend_client
    local_port, _ = data_backend_client.get_active_port_pair(sys_platform=sys_platform)
    return f"http://127.0.0.1:{local_port}"


def _build_client_headers(
    *,
    api_key: str = "",
    primary_mac: str = "",
    port_pair: tuple[int, int] | None = None,
    username_hint: str = "",
) -> dict[str, str]:
    agent_app = get_active_agent_app()
    hw_type = detect_hardware_device_type()
    plat_label = _detect_platform_label()
    host_name = _hostname()
    rec_user = str(username_hint or "").strip()
    if not rec_user:
        try:
            rec = _load_registration_record()
            rec_user = str((rec or {}).get("username") or "").strip()
        except Exception:
            rec_user = ""
    headers: dict[str, str] = {
        "Content-Type": "application/json; charset=utf-8",
        "X-Rooftop-Client": "application",
        "X-Rooftop-Client-Version": quote(CLIENT_VERSION, safe="@._:-() "),
        "X-Rooftop-Client-Id": get_scoped_client_instance_id(agent_app),
        "X-Rooftop-Client-Host": quote(host_name, safe="@._:-() "),
        "X-Rooftop-Client-Platform": quote(plat_label, safe="@._:-()/ "),
        "X-Rooftop-Endpoint-Kind": ENDPOINT_KIND,
        "X-Rooftop-Agent-App": quote(agent_app, safe="@._:-()/ "),
        "X-Rooftop-Hardware-Type": quote(hw_type, safe="@._:-()/ "),
    }
    if rec_user:
        headers["X-Rooftop-Client-User"] = quote(rec_user, safe="@._:-() ")
    if primary_mac:
        headers["X-Rooftop-Client-Mac"] = primary_mac
    if port_pair is not None:
        headers["X-Rooftop-Client-Port"] = f"{int(port_pair[0])}->{int(port_pair[1])}"
    clean_key = str(api_key or "").strip()
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"
        headers["X-Rooftop-Key"] = clean_key
    return headers


def _request_backend_with_failover(
    method: str,
    path: str,
    *,
    api_key: str = "",
    primary_mac: str = "",
    json_body: dict | None = None,
    timeout: float | tuple[float, float] = 12.0,
) -> tuple[requests.Response, dict | None]:
    from . import data_backend_client, easytier_client

    env_url = os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip().rstrip("/")
    can_failover = not bool(env_url)
    if can_failover:
        cur_pair: tuple[int, int] | None = data_backend_client.get_active_port_pair()
        base_url = f"http://127.0.0.1:{cur_pair[0]}"
    else:
        cur_pair = None
        base_url = env_url
        try:
            from urllib.parse import urlsplit
            env_port = urlsplit(env_url).port
            if env_port in easytier_client.LOCAL_TO_REMOTE_PORT_MAP:
                cur_pair = (env_port, easytier_client.LOCAL_TO_REMOTE_PORT_MAP[env_port])
        except Exception:
            cur_pair = None

    max_tries = 2 if can_failover else 1
    did_failover = False
    for _attempt in range(max_tries):
        headers = _build_client_headers(
            api_key=api_key,
            primary_mac=primary_mac,
            port_pair=cur_pair,
        )
        sess = requests.Session()
        sess.trust_env = False
        try:
            if method.upper() == "GET":
                resp = sess.get(f"{base_url}{path}", headers=headers, timeout=timeout)
            else:
                resp = sess.post(f"{base_url}{path}", json=json_body, headers=headers, timeout=timeout)
        except Exception as exc:
            if (
                can_failover
                and not did_failover
                and cur_pair is not None
                and isinstance(exc, (requests.ConnectionError, requests.Timeout))
            ):
                did_failover = True
                cur_pair = data_backend_client.failover_active_port_pair(cur_pair)
                base_url = f"http://127.0.0.1:{cur_pair[0]}"
                continue
            raise
        finally:
            try:
                sess.close()
            except Exception:
                pass

        try:
            data = resp.json()
        except Exception:
            data = None

        err_code = str(data.get("error") or "").strip() if isinstance(data, dict) else ""
        if (
            (resp.status_code == 503 and err_code == "PORT_CAPACITY_FULL")
            or (resp.status_code == 421 and err_code == "GATEWAY_PORT_PLATFORM_MISMATCH")
        ):
            if can_failover and not did_failover and cur_pair is not None:
                did_failover = True
                cur_pair = data_backend_client.failover_active_port_pair(
                    cur_pair,
                    data if isinstance(data, dict) else None,
                )
                base_url = f"http://127.0.0.1:{cur_pair[0]}"
                continue
            if resp.status_code == 503 and err_code == "PORT_CAPACITY_FULL":
                raise data_backend_client.BackendError(
                    data_backend_client.PORT_CAPACITY_FULL_MESSAGE,
                    "PORT_CAPACITY_FULL",
                )

        return resp, data if isinstance(data, dict) else None

    raise RuntimeError("unreachable")


def _should_skip_auto_verify() -> bool:
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        if not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip() and getattr(requests.Session, "__module__", "") == "requests.sessions":
            return True
    return False


def verify_with_backend(*, force: bool = False, timeout: float = 2.5) -> dict | None:
    """Query Data Backend `GET /v1/auth/verify` with `X-Rooftop-Client-Mac` (registered or unregistered)."""
    primary_mac, all_macs = get_device_mac_addresses()
    rec = _load_registration_record()
    api_key = str(rec.get("api_key") or "").strip() if rec else ""
    active_agent = get_active_agent_app()
    cache_key = (api_key, primary_mac, _backend_base_url(), active_agent)

    is_mocked_or_test_url = (
        getattr(requests.Session, "__module__", "") != "requests.sessions"
        or bool(os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip())
    )
    if not force and not is_mocked_or_test_url:
        now_m = time.monotonic()
        with _VERIFY_CACHE_LOCK:
            if _VERIFY_CACHE["key"] == cache_key and (now_m - float(_VERIFY_CACHE["ts"])) < 3.0:
                return _VERIFY_CACHE["result"]

    if not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip():
        ensure_builtin_tunnel()

    conn_to = min(1.8, max(0.5, float(timeout)))
    try:
        resp, data = _request_backend_with_failover(
            "GET",
            "/v1/auth/verify",
            api_key=api_key,
            primary_mac=primary_mac,
            timeout=(conn_to, float(timeout)),
        )
    except Exception:
        with _VERIFY_CACHE_LOCK:
            _VERIFY_CACHE["key"] = (api_key, primary_mac, _backend_base_url())
            _VERIFY_CACHE["ts"] = time.monotonic()
            _VERIFY_CACHE["result"] = None
        return None

    if not isinstance(data, dict):
        return None

    reason = str(data.get("reason") or data.get("error") or "").strip()
    if reason == "TRIAL_EXPIRED_ACCOUNT_DELETED":
        deleted_info = handle_trial_expired_account_deleted(data)
        result = {
            "reason": "TRIAL_EXPIRED_ACCOUNT_DELETED",
            "account_deleted_unpaid": True,
            "mac_blacklisted": True,
            "status_notice": deleted_info["status_notice"],
            "raw": data,
        }
        with _VERIFY_CACHE_LOCK:
            _VERIFY_CACHE["key"] = ("", primary_mac, _backend_base_url())
            _VERIFY_CACHE["ts"] = time.monotonic()
            _VERIFY_CACHE["result"] = result
        return result

    if rec and api_key:
        user_payload = data.get("user") if isinstance(data.get("user"), dict) else None
        if data.get("ok") and user_payload is not None:
            merged_raw = {
                **(rec.get("user") if isinstance(rec.get("user"), dict) else {}),
                **user_payload,
            }
            for top_field in (
                "mac_blacklisted",
                "data_push_allowed",
                "payment_required",
                "payment_required_reason",
                "trial_eligible",
                "trial_expires_at",
                "trial_days_remaining",
                "membership_status",
                "membership_tier",
                "membership_label",
                "membership_paid",
                "membership_expires_at",
                "balance_cny",
                "promo_api_credit_cny",
                "new_user_promo_api_credit_cny",
            ):
                if top_field in data and data[top_field] is not None and top_field not in user_payload:
                    merged_raw[top_field] = data[top_field]
            normalized_user = _resolve_membership_fields(merged_raw, rec=rec)
            with _lock:
                rec["user"] = normalized_user
                rec["user_id"] = normalized_user["user_id"] or rec.get("user_id") or ""
                rec["username"] = normalized_user["username"] or rec.get("username") or ""
                rec["display_name"] = normalized_user["display_name"] or rec.get("display_name") or ""
                rec["mac_address"] = primary_mac
                rec["mac_addresses"] = all_macs
                _save_registration_record(rec)
            if "balance_cny" in user_payload or "balance_cny" in data or "promo_api_credit_cny" in user_payload or "promo_api_credit_cny" in data:
                _sync_local_ledger_balance(
                    normalized_user.get("balance_cny") if ("balance_cny" in user_payload or "balance_cny" in data) else None,
                    promo_api_credit_cny=normalized_user.get("promo_api_credit_cny") if ("promo_api_credit_cny" in user_payload or "promo_api_credit_cny" in data) else None,
                )
            if normalized_user.get("data_push_allowed"):
                try:
                    from . import data_backend_client
                    data_backend_client.clear_access_block()
                except Exception:
                    pass
        elif resp.status_code == 402 or reason in ("MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED", "MAC_BLACKLISTED_UNPAID"):
            merged_raw = {
                **(rec.get("user") if isinstance(rec.get("user"), dict) else {}),
                **(user_payload or {}),
                "data_push_allowed": False,
                "payment_required": True,
                "membership_status": "PAYMENT_REQUIRED",
                "membership_tier": "UNPAID",
                "payment_required_reason": str(data.get("message") or reason),
            }
            if data.get("mac_blacklisted") is not None:
                merged_raw["mac_blacklisted"] = bool(data.get("mac_blacklisted"))
            normalized_user = _resolve_membership_fields(merged_raw, rec=rec)
            with _lock:
                rec["user"] = normalized_user
                _save_registration_record(rec)
    else:
        # Unregistered device blacklist check: if admin removed MAC from blacklist, clear stale local flag
        if data.get("mac_blacklisted") is False:
            raw_disk = _load_raw_registration_state()
            if raw_disk.get("account_deleted_unpaid") or raw_disk.get("mac_blacklisted"):
                with _lock:
                    _save_registration_record({"registered": False, "mac_blacklisted": False})

    with _VERIFY_CACHE_LOCK:
        _VERIFY_CACHE["key"] = (api_key, primary_mac, _backend_base_url())
        _VERIFY_CACHE["ts"] = time.monotonic()
        _VERIFY_CACHE["result"] = data
    return data


def get_status(*, verify_remote: bool = True, force_verify: bool = False) -> dict:
    from . import data_backend_client, easytier_client

    primary_mac, all_macs = get_device_mac_addresses()
    verify_data: dict | None = None
    if verify_remote and (force_verify or not _should_skip_auto_verify()):
        verify_data = verify_with_backend(force=force_verify)

    with _lock:
        tunnel = ensure_builtin_tunnel()
        active_local, active_remote = data_backend_client.get_active_port_pair()
        os_pairs = easytier_client.platform_gateway_port_pairs()
        rec = _load_registration_record()
        raw_state = _load_raw_registration_state() if not rec else rec
        registered = bool(rec.get("registered") and rec.get("api_key"))

        if registered:
            user_obj = _resolve_membership_fields(
                rec.get("user") if isinstance(rec.get("user"), dict) else {},
                rec=rec,
            )
            if user_obj.get("data_push_allowed", True):
                _write_runtime_api_configs(str(rec["api_key"]))
            return {
                "ok": True,
                "product_id": PRODUCT_ID,
                "product_name": PRODUCT_NAME,
                "endpoint_kind": ENDPOINT_KIND,
                "agent_app": get_active_agent_app(),
                "hardware_type": detect_hardware_device_type(),
                "client_version": CLIENT_VERSION,
                "platform": _detect_platform_label(),
                "hostname": _hostname(),
                "mac_address": primary_mac,
                "mac_addresses": all_macs,
                "membership_price_cny": MEMBERSHIP_PRICE_CNY,
                "new_user_free_trial_days": NEW_USER_FREE_TRIAL_DAYS,
                "promo_api_credit_cny": user_obj["promo_api_credit_cny"],
                "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
                "registered": True,
                "account_deleted_unpaid": False,
                "mac_blacklisted": bool(user_obj["mac_blacklisted"]),
                "trial_eligible": bool(user_obj["trial_eligible"]),
                "membership_status": user_obj["membership_status"],
                "membership_tier": user_obj["membership_tier"],
                "membership_label": user_obj["membership_label"],
                "data_push_allowed": bool(user_obj["data_push_allowed"]),
                "payment_required": bool(user_obj["payment_required"]),
                "payment_required_reason": user_obj["payment_required_reason"],
                "status_notice": str(
                    (verify_data or {}).get("message")
                    or (user_obj["payment_required_reason"] if not user_obj["data_push_allowed"] else "")
                ),
                "tutorial_completed": bool(rec.get("tutorial_completed", False)),
                "user_id": user_obj["user_id"],
                "username": user_obj["username"],
                "user": user_obj,
                "api_key_masked": _mask_key(str(rec.get("api_key") or "")),
                "tunnel": {
                    "running": bool(tunnel.get("running", True)),
                    "local_forward": f"127.0.0.1:{active_local}",
                    "remote_target": f"{DEFAULT_EASYTIER_CONFIG['server_virtual_ip']}:{active_remote}",
                    "local_forward_ports": [lp for lp, _ in os_pairs],
                    "remote_gateway_ports": [rp for _, rp in os_pairs],
                    "bootstrap_peer": "easytier.weiai.org.cn:11010 / et.sumnight.top:11010 / et1.fuis.top:11010",
                    "error": tunnel.get("error") or "",
                },
            }

        v_dict = verify_data if isinstance(verify_data, dict) else {}
        v_device = v_dict.get("device") if isinstance(v_dict.get("device"), dict) else {}
        account_deleted_unpaid = bool(
            v_dict.get("reason") == "TRIAL_EXPIRED_ACCOUNT_DELETED"
            or v_dict.get("account_deleted_unpaid")
            or raw_state.get("account_deleted_unpaid")
        )
        mac_blacklisted = bool(
            account_deleted_unpaid
            or v_dict.get("mac_blacklisted")
            or v_device.get("mac_blacklisted")
            or raw_state.get("mac_blacklisted")
        )
        if v_dict.get("mac_blacklisted") is False and not account_deleted_unpaid:
            mac_blacklisted = False

        trial_eligible = False if mac_blacklisted else bool(v_dict.get("trial_eligible", True))
        status_notice = str(
            v_dict.get("status_notice")
            or v_dict.get("message")
            or raw_state.get("status_notice")
            or (DEFAULT_TRIAL_EXPIRED_DELETED_NOTICE if account_deleted_unpaid else "")
        ).strip()
        if mac_blacklisted and not status_notice:
            status_notice = (
                "当前设备已体验过新用户专属福利，注册账号后开通正式会员（¥20/月）即可立即激活全部数据推送服务。"
            )

        return {
            "ok": True,
            "product_id": PRODUCT_ID,
            "product_name": PRODUCT_NAME,
            "endpoint_kind": ENDPOINT_KIND,
            "agent_app": get_active_agent_app(),
            "hardware_type": detect_hardware_device_type(),
            "client_version": CLIENT_VERSION,
            "platform": _detect_platform_label(),
            "hostname": _hostname(),
            "mac_address": primary_mac,
            "mac_addresses": all_macs,
            "membership_price_cny": MEMBERSHIP_PRICE_CNY,
            "new_user_free_trial_days": NEW_USER_FREE_TRIAL_DAYS,
            "promo_api_credit_cny": 0.0,
            "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
            "registered": False,
            "account_deleted_unpaid": account_deleted_unpaid,
            "mac_blacklisted": mac_blacklisted,
            "trial_eligible": trial_eligible,
            "membership_status": "UNPAID" if mac_blacklisted else "UNREGISTERED",
            "membership_tier": "UNPAID" if mac_blacklisted else "TRIAL",
            "membership_label": TIER_LABELS["UNPAID"] if mac_blacklisted else TIER_LABELS["TRIAL"],
            "data_push_allowed": False,
            "payment_required": mac_blacklisted,
            "payment_required_reason": status_notice if mac_blacklisted else "",
            "status_notice": status_notice,
            "tutorial_completed": False,
            "user": None,
            "api_key_masked": "未注册（首次注册后由数据后端自动分配）",
            "tunnel": {
                "running": bool(tunnel.get("running", True)),
                "local_forward": f"127.0.0.1:{active_local}",
                "remote_target": f"{DEFAULT_EASYTIER_CONFIG['server_virtual_ip']}:{active_remote}",
                "local_forward_ports": [lp for lp, _ in os_pairs],
                "remote_gateway_ports": [rp for _, rp in os_pairs],
                "bootstrap_peer": "easytier.weiai.org.cn:11010 / et.sumnight.top:11010 / et1.fuis.top:11010",
                "error": tunnel.get("error") or "",
            },
        }


def _call_backend_auth(endpoint: str, payload: dict) -> dict:
    from . import data_backend_client

    if not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip():
        ensure_builtin_tunnel()
    if isinstance(payload, dict) and payload.get("agent_app"):
        record_active_agent_app(str(payload.get("agent_app")))
    agent_app = get_active_agent_app()
    hw_type = detect_hardware_device_type()
    primary_mac, all_macs = get_device_mac_addresses()
    body = {
        **payload,
        "endpoint_kind": ENDPOINT_KIND,
        "agent_app": agent_app,
        "hardware_type": hw_type,
        "hostname": _hostname(),
        "platform_type": _detect_platform_label(),
        "client_version": CLIENT_VERSION,
        "device_id": get_scoped_client_instance_id(agent_app),
        "mac_address": primary_mac,
        "mac_addresses": all_macs,
    }
    try:
        resp, data = _request_backend_with_failover(
            "POST",
            endpoint,
            primary_mac=primary_mac,
            json_body=body,
            timeout=12,
        )
    except data_backend_client.BackendError:
        raise
    except Exception as exc:
        local_port, _ = data_backend_client.get_active_port_pair()
        raise ValueError(f"无法连接数据后端直连网关 (127.0.0.1:{local_port})，请稍候片刻待 P2P 隧道就绪后重试：{exc}") from None
    if not isinstance(data, dict):
        raise ValueError(f"数据后端返回异常状态 (HTTP {resp.status_code})")
    if not resp.ok or not data.get("ok"):
        msg = data.get("message") or data.get("error") or f"注册请求失败 (HTTP {resp.status_code})"
        raise ValueError(str(msg))
    return data


def _trigger_market_cache_warmup_async(thread_name: str = "post-register-cache-warmup") -> None:
    def _bg_warmup() -> None:
        try:
            from . import skill_backtest, skill_graph
            skill_backtest.sync_latest_recommended_strategy_skills(force=True)
            skill_graph.invalidate_local_index()
        except Exception:
            pass
        try:
            from . import remote_market
            remote_market.refresh_market_cache(quick=True)
        except Exception:
            pass

    threading.Thread(target=_bg_warmup, name=thread_name, daemon=True).start()


def register_or_login(payload: dict, *, mode: str = "register") -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求格式无效")
    endpoint = "/v1/auth/login" if mode == "login" else "/v1/auth/register"
    data = _call_backend_auth(endpoint, payload)
    creds = data.get("credentials") if isinstance(data.get("credentials"), dict) else {}
    raw_user = data.get("user") if isinstance(data.get("user"), dict) else {}
    api_key = str(creds.get("api_key") or data.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("数据后端未返回有效专属 API Key")

    primary_mac, all_macs = get_device_mac_addresses()
    merged_user_raw = dict(raw_user)
    for top_field in (
        "mac_blacklisted",
        "data_push_allowed",
        "payment_required",
        "payment_required_reason",
        "trial_eligible",
        "trial_expires_at",
        "trial_days_remaining",
        "membership_status",
        "membership_tier",
        "membership_label",
        "membership_paid",
        "membership_expires_at",
        "balance_cny",
        "promo_api_credit_cny",
        "new_user_promo_api_credit_cny",
    ):
        if top_field in data and data[top_field] is not None and top_field not in merged_user_raw:
            merged_user_raw[top_field] = data[top_field]

    normalized_user = _resolve_membership_fields(
        merged_user_raw,
        rec={
            "user_id": raw_user.get("user_id") or "",
            "username": raw_user.get("username") or payload.get("username") or "",
            "display_name": raw_user.get("display_name") or payload.get("display_name") or payload.get("username") or "",
            "registered_at": raw_user.get("registered_at") or _now_cn(),
        },
    )

    with _lock:
        record = {
            "registered": True,
            "tutorial_completed": False,
            "product_id": PRODUCT_ID,
            "product_name": PRODUCT_NAME,
            "user_id": normalized_user["user_id"],
            "username": normalized_user["username"],
            "display_name": normalized_user["display_name"],
            "mac_address": primary_mac,
            "mac_addresses": all_macs,
            "api_key": api_key,
            "api_key_masked": _mask_key(api_key),
            "registered_at": normalized_user["registered_at"] or _now_cn(),
            "user": normalized_user,
        }
        _save_registration_record(record)
        _write_runtime_api_configs(api_key)

    has_bal = "balance_cny" in raw_user or "balance_cny" in data
    has_promo = "promo_api_credit_cny" in raw_user or "promo_api_credit_cny" in data
    _sync_local_ledger_balance(
        normalized_user.get("balance_cny") if has_bal else None,
        promo_api_credit_cny=normalized_user.get("promo_api_credit_cny") if has_promo else None,
        invalidate_cache=True,
    )

    with _VERIFY_CACHE_LOCK:
        _VERIFY_CACHE["key"] = None
        _VERIFY_CACHE["ts"] = 0.0
        _VERIFY_CACHE["result"] = None

    try:
        from . import data_backend_client, skill_backtest
        saved_pair = data_backend_client.get_active_port_pair()
        data_backend_client.reset()
        data_backend_client.set_active_port_pair(*saved_pair)
        skill_backtest.invalidate_catalogue_caches()
    except Exception:
        pass

    if normalized_user.get("data_push_allowed", True):
        try:
            from . import data_backend_client
            data_backend_client.clear_access_block()
        except Exception:
            pass
        _trigger_market_cache_warmup_async("post-register-cache-warmup")
        try:
            from . import account_cloud_sync
            account_cloud_sync.trigger_account_sync_async(force=True)
        except Exception:
            pass

    return get_status(verify_remote=False)


def pay_membership(months: int = 1) -> dict:
    """Pay ¥20/month membership using product account balance via `POST /v1/account/membership/pay`."""
    try:
        m_int = int(months or 1)
    except (TypeError, ValueError):
        raise ValueError("无效的开通月数") from None
    if m_int < 1 or m_int > 60:
        raise ValueError("开通月数须在 1 至 60 个月之间")

    rec = _load_registration_record()
    api_key = str(rec.get("api_key") or "").strip() if rec else ""
    if not rec or not api_key:
        raise ValueError("请先注册或登录个人账号后再开通正式会员")

    prev_user = _resolve_membership_fields(rec.get("user") if isinstance(rec.get("user"), dict) else {}, rec=rec)
    prev_push_allowed = bool(prev_user.get("data_push_allowed", True))

    if not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip():
        ensure_builtin_tunnel()

    from . import data_backend_client

    primary_mac, all_macs = get_device_mac_addresses()
    body = {
        "months": m_int,
        "mac_address": primary_mac,
        "mac_addresses": all_macs,
    }
    try:
        resp, data = _request_backend_with_failover(
            "POST",
            "/v1/account/membership/pay",
            api_key=api_key,
            primary_mac=primary_mac,
            json_body=body,
            timeout=12,
        )
    except data_backend_client.BackendError:
        raise
    except Exception as exc:
        local_port, _ = data_backend_client.get_active_port_pair()
        raise ValueError(f"无法连接数据后端支付接口 (127.0.0.1:{local_port})，请稍后重试：{exc}") from None

    if data is None:
        raise ValueError(f"会员开通请求返回异常状态 (HTTP {resp.status_code})")

    if not isinstance(data, dict) or not resp.ok or not data.get("ok"):
        err_msg = (
            (data.get("message") if isinstance(data, dict) else None)
            or (data.get("error") if isinstance(data, dict) else None)
            or f"会员开通失败 (HTTP {resp.status_code})"
        )
        raise ValueError(str(err_msg))

    returned_user = data.get("user") if isinstance(data.get("user"), dict) else {}
    returned_acct = data.get("account") if isinstance(data.get("account"), dict) else {}
    merged_raw = {
        **(rec.get("user") if isinstance(rec.get("user"), dict) else {}),
        **returned_user,
        "membership_paid": True,
        "data_push_allowed": bool(returned_user.get("data_push_allowed", data.get("data_push_allowed", True))),
        "payment_required": False,
        "payment_required_reason": "",
        "mac_blacklisted": bool(returned_user.get("mac_blacklisted", data.get("mac_blacklisted", False))),
        "membership_tier": str(returned_user.get("membership_tier") or data.get("membership_tier") or "MEMBER"),
        "membership_status": str(returned_user.get("membership_status") or data.get("membership_status") or "MEMBER"),
    }
    if data.get("membership_expires_at") and not merged_raw.get("membership_expires_at"):
        merged_raw["membership_expires_at"] = str(data["membership_expires_at"])
    for bal_candidate in (
        returned_user.get("balance_cny"),
        returned_acct.get("balance_cny"),
        data.get("balance_cny"),
        data.get("balance_after_cny"),
    ):
        if bal_candidate is not None:
            merged_raw["balance_cny"] = bal_candidate
            _sync_local_ledger_balance(bal_candidate, invalidate_cache=True)
            break

    normalized_user = _resolve_membership_fields(merged_raw, rec=rec)
    with _lock:
        rec["user"] = normalized_user
        rec["mac_address"] = primary_mac
        rec["mac_addresses"] = all_macs
        _save_registration_record(rec)
        _write_runtime_api_configs(api_key)

    with _VERIFY_CACHE_LOCK:
        _VERIFY_CACHE["key"] = None
        _VERIFY_CACHE["ts"] = 0.0
        _VERIFY_CACHE["result"] = None

    try:
        from . import data_backend_client, skill_backtest
        saved_pair = data_backend_client.get_active_port_pair()
        data_backend_client.reset()
        data_backend_client.set_active_port_pair(*saved_pair)
        skill_backtest.invalidate_catalogue_caches()
        data_backend_client.clear_access_block()
    except Exception:
        pass

    if (not prev_push_allowed) and normalized_user.get("data_push_allowed", True):
        _trigger_market_cache_warmup_async("post-membership-pay-warmup")

    st = get_status(verify_remote=False)
    st["profile"] = get_account_profile()
    st["payment"] = data.get("payment") or {
        "months": m_int,
        "amount_cny": round(MEMBERSHIP_PRICE_CNY * m_int, 2),
        "membership_expires_at": normalized_user.get("membership_expires_at") or "",
    }
    st["message"] = str(
        data.get("message")
        or f"已成功开通 {m_int} 个月正式会员（¥{MEMBERSHIP_PRICE_CNY * m_int:.2f}），全部数据推送服务已激活！"
    )
    return st


def complete_tutorial(*, skipped: bool = False) -> dict:
    with _lock:
        rec = _load_registration_record()
        if rec:
            rec["tutorial_completed"] = True
            rec["tutorial_skipped"] = bool(skipped)
            rec["tutorial_finished_at"] = _now_cn()
            _save_registration_record(rec)
    return get_status(verify_remote=False)


def _profile_path() -> Path:
    return db.DATA_LAKE / "config" / "user_account_profile.json"


def _tickets_path() -> Path:
    return db.DATA_LAKE / "config" / "user_support_tickets.json"


def _mask_privacy_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"\b(1[3-9]\d)\d{4}(\d{4})\b", r"\1****\2", s)
    s = re.sub(r"\b(\d{4})\d{10}(\d{3}[\dXx])\b", r"\1**********\2", s)
    s = re.sub(r"\b(\d{4})\d{8,11}(\d{4})\b", r"\1********\2", s)
    return s


def get_account_profile() -> dict:
    with _lock:
        rec = _load_registration_record()
        raw_state = _load_raw_registration_state() if not rec else rec
        primary_mac, all_macs = get_device_mac_addresses()
        user_info = _resolve_membership_fields(
            rec.get("user") if isinstance(rec.get("user"), dict) else {},
            rec=rec,
        )
        if not rec and (raw_state.get("mac_blacklisted") or raw_state.get("account_deleted_unpaid")):
            user_info["mac_blacklisted"] = True
            user_info["trial_eligible"] = False
            user_info["membership_tier"] = "UNPAID"
            user_info["membership_status"] = "UNPAID"
            user_info["membership_label"] = TIER_LABELS["UNPAID"]
            user_info["data_push_allowed"] = False
            user_info["payment_required"] = True

        default_nick = (
            user_info.get("display_name")
            or rec.get("display_name")
            or user_info.get("username")
            or rec.get("username")
            or "RoofTop Lab用户"
        )
        profile = {
            "user_id": user_info.get("user_id") or rec.get("user_id") or "usr_local",
            "username": user_info.get("username") or rec.get("username") or "",
            "nickname": default_nick,
            "dismissed_terms": [],
        }
        p_path = _profile_path()
        if p_path.is_file():
            try:
                loaded = json.loads(p_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    if loaded.get("nickname"):
                        profile["nickname"] = str(loaded["nickname"])
                    if isinstance(loaded.get("dismissed_terms"), list):
                        profile["dismissed_terms"] = list(loaded["dismissed_terms"])
            except Exception:
                pass
        if not profile.get("nickname") or profile["nickname"] in ("Alex · 个人量化投资者", "RoofTop Lab用户"):
            if default_nick and default_nick not in ("Alex · 个人量化投资者", "RoofTop Lab用户"):
                profile["nickname"] = default_nick

        # Authoritative membership / trial / MAC fields (cannot be self-switched locally without paying ¥20/month)
        profile.update(
            {
                "mac_address": primary_mac,
                "mac_addresses": all_macs,
                "membership_price_cny": MEMBERSHIP_PRICE_CNY,
                "membership_status": user_info["membership_status"],
                "membership_tier": user_info["membership_tier"],
                "membership_label": user_info["membership_label"],
                "trial_eligible": bool(user_info["trial_eligible"]),
                "trial_expires_at": user_info["trial_expires_at"],
                "trial_days_remaining": user_info["trial_days_remaining"],
                "membership_paid": bool(user_info["membership_paid"]),
                "membership_expires_at": user_info["membership_expires_at"],
                "mac_blacklisted": bool(user_info["mac_blacklisted"]),
                "data_push_allowed": bool(user_info["data_push_allowed"]),
                "payment_required": bool(user_info["payment_required"]),
                "payment_required_reason": user_info["payment_required_reason"],
                "balance_cny": user_info["balance_cny"],
                "promo_api_credit_cny": user_info["promo_api_credit_cny"],
                "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
            }
        )
        return profile


def update_account_profile(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("无效的账户设置格式")
    with _lock:
        profile = get_account_profile()
        if "nickname" in payload and str(payload["nickname"]).strip():
            profile["nickname"] = str(payload["nickname"]).strip()[:40]
            rec = _load_registration_record()
            if rec:
                rec["display_name"] = profile["nickname"]
                if isinstance(rec.get("user"), dict):
                    rec["user"]["display_name"] = profile["nickname"]
                _save_registration_record(rec)
        # NOTE: Local `membership_tier` self-switching is strictly prohibited.
        # Paid membership (`MEMBER`) can only be activated via `POST /api/account/membership/pay` (¥20/month)
        # or backend administrator activation.
        if payload.get("reset_dismissed_terms"):
            profile["dismissed_terms"] = []
        elif "dismiss_term" in payload and str(payload["dismiss_term"]).strip():
            terms = list(profile.get("dismissed_terms") or [])
            t = str(payload["dismiss_term"]).strip()
            if t not in terms:
                terms.append(t)
            profile["dismissed_terms"] = terms

        persisted = {
            "user_id": profile["user_id"],
            "username": profile["username"],
            "nickname": profile["nickname"],
            "dismissed_terms": profile["dismissed_terms"],
        }
        p_path = _profile_path()
        p_path.parent.mkdir(parents=True, exist_ok=True)
        p_path.write_text(json.dumps(persisted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        def _sync_profile_bg(snap: dict) -> None:
            try:
                from . import data_backend_client
                if data_backend_client.enabled():
                    data_backend_client.account_update_profile(
                        {
                            "display_name": snap.get("nickname"),
                        },
                        timeout=4.0,
                    )
            except Exception:
                pass

        threading.Thread(target=_sync_profile_bg, args=(dict(profile),), name="sync-account-profile", daemon=True).start()
        return get_account_profile()


def get_support_tickets() -> dict:
    with _lock:
        t_path = _tickets_path()
        items: list[dict] = []
        if t_path.is_file():
            try:
                loaded = json.loads(t_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, list):
                    items = loaded
            except Exception:
                items = []
        return {"ok": True, "items": items}


def post_support_message(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("无效的客服消息格式")
    with _lock:
        profile = get_account_profile()
        user_masked = str(profile.get("nickname") or "用户")[:2] + "***"
        tickets = get_support_tickets().get("items") or []
        now_str = _now_cn()
        ticket_id = str(payload.get("ticket_id") or "").strip()
        text = _mask_privacy_text(str(payload.get("text") or "").strip())
        if not text:
            raise ValueError("消息内容不能为空")

        if ticket_id:
            for tk in tickets:
                if tk.get("ticket_id") == ticket_id:
                    msgs = tk.setdefault("messages", [])
                    msgs.append({
                        "sender": "user",
                        "sender_label": user_masked,
                        "text": text,
                        "time": now_str,
                    })
                    tk["updated_at"] = now_str
                    _tickets_path().parent.mkdir(parents=True, exist_ok=True)
                    _tickets_path().write_text(json.dumps(tickets, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    _sync_ticket_bg(tk)
                    return {"ok": True, "ticket": tk}

        new_id = "TK-" + datetime.now(CN_TZ).strftime("%m%d%H%M%S")
        category = str(payload.get("category") or "回测与数据异常").strip()
        subject = _mask_privacy_text(str(payload.get("subject") or "用户反馈").strip())
        new_tk = {
            "ticket_id": new_id,
            "category": category,
            "subject": subject,
            "status": "OPEN",
            "user_name_masked": user_masked,
            "created_at": now_str,
            "updated_at": now_str,
            "messages": [
                {
                    "sender": "user",
                    "sender_label": user_masked,
                    "text": text,
                    "time": now_str,
                },
                {
                    "sender": "staff",
                    "sender_label": "RoofTop Lab合规与客服专员",
                    "text": "您好，您的反馈工单已完成隐私脱敏并同步至后台客服工作台，我们将尽快为您核查处理。",
                    "time": now_str,
                },
            ],
        }
        tickets.insert(0, new_tk)
        _tickets_path().parent.mkdir(parents=True, exist_ok=True)
        _tickets_path().write_text(json.dumps(tickets, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _sync_ticket_bg(new_tk)
        return {"ok": True, "ticket": new_tk}


def _sync_ticket_bg(ticket: dict) -> None:
    def _worker() -> None:
        try:
            from . import data_backend_client
            if data_backend_client.enabled():
                data_backend_client.account_post_ticket(dict(ticket), timeout=4.0)
        except Exception:
            pass
    threading.Thread(target=_worker, name="sync-support-ticket", daemon=True).start()
