"""Application-side data API client. Provider credentials never cross this boundary."""
from datetime import datetime, timezone
import getpass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import socket
import threading
import time
import uuid
from urllib.parse import urlencode, quote, urlsplit
import requests

from .db import DATA_LAKE
from .easytier_client import (
    ALL_STANDARD_LOCAL_PORTS,
    ALL_STANDARD_REMOTE_PORTS,
    LOCAL_TO_REMOTE_PORT_MAP,
    MACOS_PORT_PAIRS,
    REMOTE_TO_LOCAL_PORT_MAP,
    WINDOWS_PORT_PAIRS,
    platform_gateway_port_pairs,
)
from .user_registration import (
    CLIENT_VERSION as _PLUGIN_CLIENT_VERSION,
    ENDPOINT_KIND as _PLUGIN_ENDPOINT_KIND,
    detect_hardware_device_type,
    get_active_agent_app,
    get_device_mac_addresses,
    get_scoped_client_instance_id,
    normalize_mac_address,
)

DEFAULT_BACKEND_URL = 'http://127.0.0.1:8770'
PORT_CAPACITY_FULL_MESSAGE = '当前平台专属数据通道 (2个端口共20台配额) 已满载，请稍后重试'
_port_pair_lock = threading.RLock()
_active_port_pair: tuple[int, int] | None = None
_config_cache_lock = threading.Lock()
_config_cache: dict = {'key': None, 'value': None}
_cached_read_lock = threading.Lock()
_cached_read_mem: dict = {}
_cached_read_inflight: dict = {}
_CACHED_READ_MEM_MAX = 256
PLACEHOLDER_KEYS = {'', 'YOUR_API_KEY_HERE'}
API_CONFIG_PATH = Path(os.environ.get('ROOFTOP_API_CONFIG', str(Path(__file__).resolve().parents[1] / 'config' / 'api_config.json')))
LEGACY_CLIENT_CONFIG_PATH = Path(os.environ.get('ROOFTOP_DATA_CLIENT_CONFIG', str(API_CONFIG_PATH.with_name('rooftop_data_client.json'))))
CONFIG_PATH = Path(os.environ['ROOFTOP_DATA_CLIENT_CONFIG']) if 'ROOFTOP_DATA_CLIENT_CONFIG' in os.environ else (API_CONFIG_PATH if API_CONFIG_PATH.is_file() else LEGACY_CLIENT_CONFIG_PATH)
_lock = threading.RLock()
_documents = None
_documents_at = 0.
_documents_identity = None
_transport = threading.local()
_STARTUP_GRACE_SECONDS = 12.0
_health_lock = threading.Lock()
_transport_health = {
    'consecutive_failures': 0,
    'last_ok_at': 0.,
    'last_err_at': 0.,
    'last_rtt_ms': 0.,
    'boot_at': time.monotonic(),
}
_gateway_token_cap_lock = threading.Lock()
_gateway_token_cap_by_url: dict[str, int] = {}
_access_block_lock = threading.Lock()
_last_access_block: dict = {
    'blocked': False,
    'status_code': 0,
    'code': '',
    'reason': '',
    'message': '',
    'recorded_at': 0.0,
    'retry_after_monotonic': 0.0,
    'api_key': '',
}

# Official per-model x per-thinking-mode max_output_tokens specifications:
# - DeepSeek V4.1 Flash (api-docs.deepseek.com):
#     off/disabled -> 8,192 (8K); low/high -> 65,536 (64K); max -> 131,072 (128K); hard API max -> 393,216 (384K).
# - OpenAI GPT-6.2 Sol / GPT-6.2 Astra (Responses API):
#     all reasoning.effort levels (low/medium/high/xhigh/max) -> 128,000 (128K).
# - Google Gemini 4 Argon / Gemini 4 Carbon (Responses API via Data Backend):
#     all reasoning.effort levels (low/medium/high) -> 65,536 (64K).
# - Alibaba Qwen3.8 Omni Flash (DashScope):
#     omni / speech / video -> 131,072 (128K / 131K).
# - Alibaba Qwen3 ASR Flash Filetrans:
#     async ASR -> 8,192 (8K).
OFFICIAL_MODEL_OUTPUT_SPECS: dict[str, dict] = {
    'deepseek-flash': {
        'by_effort': {
            'off': 8192,
            'disabled': 8192,
            'none': 8192,
            'low': 65536,
            'minimal': 65536,
            'medium': 65536,
            'high': 65536,
            'enabled': 65536,
            'xhigh': 131072,
            'max': 131072,
        },
        'default': 131072,
        'hard_max': 393216,
    },
    'gpt-6.2-sol': {
        'by_effort': {
            'off': 128000,
            'none': 128000,
            'low': 128000,
            'medium': 128000,
            'high': 128000,
            'xhigh': 128000,
            'max': 128000,
        },
        'default': 128000,
        'hard_max': 128000,
    },
    'gpt-6.2-astra': {
        'by_effort': {
            'off': 128000,
            'none': 128000,
            'low': 128000,
            'medium': 128000,
            'high': 128000,
            'xhigh': 128000,
            'max': 128000,
        },
        'default': 128000,
        'hard_max': 128000,
    },
    'gemini-4-argon': {
        'by_effort': {
            'off': 65536,
            'none': 65536,
            'low': 65536,
            'medium': 65536,
            'high': 65536,
            'xhigh': 65536,
            'max': 65536,
        },
        'default': 65536,
        'hard_max': 65536,
    },
    'gemini-4-carbon': {
        'by_effort': {
            'off': 65536,
            'none': 65536,
            'low': 65536,
            'medium': 65536,
            'high': 65536,
            'xhigh': 65536,
            'max': 65536,
        },
        'default': 65536,
        'hard_max': 65536,
    },
    'gpt-6.1-sol': {
        'by_effort': {
            'off': 128000,
            'none': 128000,
            'low': 128000,
            'medium': 128000,
            'high': 128000,
            'xhigh': 128000,
            'max': 128000,
        },
        'default': 128000,
        'hard_max': 128000,
    },
    'gpt-6-astra': {
        'by_effort': {
            'off': 128000,
            'low': 128000,
            'medium': 128000,
            'high': 128000,
            'xhigh': 128000,
            'max': 128000,
        },
        'default': 128000,
        'hard_max': 128000,
    },
    'qwen3.8-omni-flash': {
        'by_effort': {
            'off': 131072,
            'disabled': 131072,
            'low': 131072,
            'medium': 131072,
            'high': 131072,
            'max': 131072,
        },
        'default': 131072,
        'hard_max': 131072,
    },
    'qwen3-asr-flash-filetrans': {
        'by_effort': {},
        'default': 8192,
        'hard_max': 8192,
    },
}


def _infer_official_model_key(model=None, model_ids=None, task_kind='llm') -> str:
    candidates = []
    if model:
        candidates.append(str(model).strip().lower())
    if model_ids:
        candidates.extend(str(m).strip().lower() for m in model_ids if m)
    for ident in candidates:
        if 'gpt-6.2-sol' in ident or 'gpt62sol' in ident:
            return 'gpt-6.2-sol'
        if 'gpt-6.2-astra' in ident or 'gpt62astra' in ident:
            return 'gpt-6.2-astra'
        if 'gpt-6.1-sol' in ident or 'gpt61sol' in ident:
            return 'gpt-6.1-sol'
        if 'gpt-6-astra' in ident or 'gpt6astra' in ident:
            return 'gpt-6-astra'
        if 'gemini-4-argon' in ident or 'argon' in ident:
            return 'gemini-4-argon'
        if 'gemini-4-carbon' in ident or 'carbon' in ident:
            return 'gemini-4-carbon'
        if 'sol' in ident and 'gpt' in ident:
            return 'gpt-6.2-sol'
        if 'astra' in ident:
            return 'gpt-6.2-astra'
        if 'qwen3.8-omni' in ident or 'qwen38-omni' in ident or 'omni' in ident:
            return 'qwen3.8-omni-flash'
        if 'asr' in ident:
            return 'qwen3-asr-flash-filetrans'
        if 'deepseek' in ident:
            return 'deepseek-flash'
    kind = str(task_kind or 'llm').strip().lower()
    if kind == 'omni':
        return 'qwen3.8-omni-flash'
    if kind == 'asr':
        return 'qwen3-asr-flash-filetrans'
    if kind == 'vlm':
        return 'gpt-6.2-astra'
    return 'deepseek-flash'


def _resolve_official_output_limit(*, model=None, model_ids=None, task_kind='llm', reasoning_effort=None, thinking=None) -> tuple[int, int, str]:
    model_key = _infer_official_model_key(model, model_ids, task_kind)
    spec = OFFICIAL_MODEL_OUTPUT_SPECS[model_key]
    eff = str(reasoning_effort or '').strip().lower()
    thinking_type = str(thinking.get('type') or '').strip().lower() if isinstance(thinking, dict) else ''
    if thinking_type == 'disabled' or eff in ('off', 'disabled', 'none'):
        eff_key = 'off'
    elif eff:
        eff_key = eff
    elif thinking_type == 'enabled':
        eff_key = 'max'
    else:
        eff_key = 'max' if str(task_kind or 'llm').strip().lower() == 'llm' else ''
    official_tokens = int(spec['by_effort'].get(eff_key, spec['default']))
    return official_tokens, int(spec['hard_max']), model_key


def official_max_output_tokens(model=None, *, model_ids=None, task_kind='llm', reasoning_effort=None, thinking=None) -> int:
    official_tokens, _, _ = _resolve_official_output_limit(
        model=model,
        model_ids=model_ids,
        task_kind=task_kind,
        reasoning_effort=reasoning_effort,
        thinking=thinking,
    )
    return official_tokens
# Workers inherit the parent's environment and must count as one app.
_CLIENT_ID = os.environ.setdefault('ROOFTOP_APPLICATION_INSTANCE_ID', uuid.uuid4().hex)
_CLIENT_VERSION = os.environ.get('ROOFTOP_CLIENT_VERSION', _PLUGIN_CLIENT_VERSION).strip() or _PLUGIN_CLIENT_VERSION
try:
    _CLIENT_HOST = socket.gethostname().strip() or 'localhost'
except Exception:
    _CLIENT_HOST = 'localhost'
try:
    _CLIENT_USER = (os.environ.get('ROOFTOP_USER_ID') or getpass.getuser() or 'user').strip()
except Exception:
    _CLIENT_USER = 'user'


def _detect_client_platform() -> str:
    sys_name = platform.system().strip()
    mach = platform.machine().strip().lower()
    if sys_name == 'Windows':
        rel = platform.release().strip() or '11'
        try:
            import sys
            if getattr(sys.getwindowsversion(), 'build', 0) >= 22000:
                rel = '11'
        except Exception:
            pass
        arch = 'x64' if mach in ('amd64', 'x86_64', 'x64') else (mach or 'x64')
        return f'Windows {rel} ({arch})'
    if sys_name == 'Darwin':
        arch = 'Apple Silicon / arm64' if mach in ('arm64', 'aarch64') else 'Intel / x64'
        return f'macOS ({arch})'
    return f'{sys_name or "Unknown"} ({mach or "x64"})'


_CLIENT_PLATFORM = _detect_client_platform()


def client_telemetry_identity() -> dict:
    try:
        primary_mac, _ = get_device_mac_addresses()
    except Exception:
        primary_mac = ''
    agent_app = get_active_agent_app()
    hw_type = detect_hardware_device_type()
    return {
        'client_id': get_scoped_client_instance_id(agent_app),
        'endpoint_kind': _PLUGIN_ENDPOINT_KIND,
        'agent_app': agent_app,
        'hardware_type': hw_type,
        'mac_address': primary_mac,
        'hostname': _CLIENT_HOST,
        'user': _CLIENT_USER,
        'platform_type': _CLIENT_PLATFORM,
        'client_version': _CLIENT_VERSION,
    }


def compute_preferred_port_pair(*, sys_platform: str | None = None, seed: str | None = None) -> tuple[int, int]:
    pairs = platform_gateway_port_pairs(sys_platform)
    raw_seed = str(seed or '').strip()
    if not raw_seed:
        try:
            primary_mac, _ = get_device_mac_addresses()
        except Exception:
            primary_mac = ''
        raw_seed = primary_mac or _CLIENT_ID
    slot = int(hashlib.sha256(raw_seed.encode('utf-8')).hexdigest(), 16) % len(pairs)
    return pairs[slot]


def get_active_port_pair(*, sys_platform: str | None = None) -> tuple[int, int]:
    global _active_port_pair
    pairs = platform_gateway_port_pairs(sys_platform)
    with _port_pair_lock:
        if _active_port_pair in pairs:
            return _active_port_pair
        _active_port_pair = compute_preferred_port_pair(sys_platform=sys_platform)
        return _active_port_pair


def set_active_port_pair(local_port: int, remote_port: int | None = None) -> tuple[int, int]:
    global _active_port_pair
    lp = int(local_port)
    rp = int(remote_port) if remote_port is not None else LOCAL_TO_REMOTE_PORT_MAP.get(lp, 18770)
    with _port_pair_lock:
        _active_port_pair = (lp, rp)
    with _config_cache_lock:
        _config_cache['key'] = None
        _config_cache['value'] = None
    return (lp, rp)


def failover_active_port_pair(
    current_pair: tuple[int, int] | None = None,
    err_payload: dict | None = None,
    *,
    sys_platform: str | None = None,
) -> tuple[int, int]:
    global _active_port_pair
    pairs = platform_gateway_port_pairs(sys_platform)
    with _port_pair_lock:
        cur = current_pair or _active_port_pair or pairs[0]
        chosen: tuple[int, int] | None = None
        if isinstance(err_payload, dict):
            rec_local = err_payload.get('recommended_local_port')
            rec_remote = err_payload.get('recommended_port')
            if rec_local is not None:
                try:
                    rl_int = int(rec_local)
                    for pair in pairs:
                        if pair[0] == rl_int and pair != cur:
                            chosen = pair
                            break
                except (TypeError, ValueError):
                    pass
            if chosen is None and rec_remote is not None:
                try:
                    rr_int = int(rec_remote)
                    for pair in pairs:
                        if pair[1] == rr_int and pair != cur:
                            chosen = pair
                            break
                except (TypeError, ValueError):
                    pass
            if chosen is None and isinstance(err_payload.get('candidate_ports'), list):
                for cand in err_payload['candidate_ports']:
                    try:
                        c_int = int(cand)
                    except (TypeError, ValueError):
                        continue
                    for pair in pairs:
                        if (pair[1] == c_int or pair[0] == c_int) and pair != cur:
                            chosen = pair
                            break
                    if chosen is not None:
                        break
        if chosen is None:
            for pair in pairs:
                if pair != cur:
                    chosen = pair
                    break
        if chosen is None:
            chosen = pairs[0]
        _active_port_pair = chosen
    with _config_cache_lock:
        _config_cache['key'] = None
        _config_cache['value'] = None
    return chosen


def _is_standard_easytier_loopback_url(url: str) -> bool:
    if os.environ.get('ROOFTOP_DATA_BACKEND_URL', '').strip():
        return False
    try:
        parsed = urlsplit(str(url or '').strip())
    except Exception:
        return False
    return (
        parsed.scheme == 'http'
        and (parsed.hostname or '').strip().lower() in ('127.0.0.1', 'localhost')
        and parsed.port in ALL_STANDARD_LOCAL_PORTS
    )


def _rewrite_loopback_base_url(url: str, local_port: int) -> str:
    parsed = urlsplit(str(url or '').strip())
    host = parsed.hostname or '127.0.0.1'
    path = parsed.path.rstrip('/')
    return f'{parsed.scheme}://{host}:{int(local_port)}{path}'


def _apply_port_pair_to_settings(settings: dict, pair: tuple[int, int]) -> dict:
    updated = dict(settings)
    lp, rp = int(pair[0]), int(pair[1])
    if _is_standard_easytier_loopback_url(updated.get('base_url', '')):
        updated['base_url'] = _rewrite_loopback_base_url(updated['base_url'], lp)
    if isinstance(updated.get('relay_base_url'), str) and _is_standard_easytier_loopback_url(updated['relay_base_url']):
        updated['relay_base_url'] = _rewrite_loopback_base_url(updated['relay_base_url'], lp)
    et_cfg = updated.get('easytier')
    if isinstance(et_cfg, dict):
        raw_lp = et_cfg.get('local_forward_port')
        raw_rp = et_cfg.get('remote_gateway_port')
        try:
            lp_val = int(raw_lp) if raw_lp not in (None, '') else 0
            rp_val = int(raw_rp) if raw_rp not in (None, '') else 0
        except (TypeError, ValueError):
            lp_val, rp_val = 0, 0
        if (lp_val == 0 or lp_val in ALL_STANDARD_LOCAL_PORTS) and (rp_val == 0 or rp_val in ALL_STANDARD_REMOTE_PORTS):
            updated['easytier'] = {
                **et_cfg,
                'local_forward_port': lp,
                'remote_gateway_port': rp,
            }
    return updated


def _clean_secret(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError('invalid api_key')
    cleaned = value.strip()
    if cleaned in PLACEHOLDER_KEYS or cleaned.startswith('<'):
        return ''
    return cleaned


def _is_private_or_lan_host(hostname):
    if not hostname:
        return False
    host = hostname.strip().lower().rstrip('.')
    if host in ('localhost', '127.0.0.1', '::1'):
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_unspecified or ip.is_multicast:
            return False
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True
        if ip.version == 4 and ip in ipaddress.ip_network('100.64.0.0/10'):
            return True
        return False
    except ValueError:
        pass
    if '.' not in host and re.fullmatch(r'[a-z0-9-]+', host):
        return True
    return host.endswith(('.local', '.lan', '.internal', '.home.arpa', '.ts.net'))


def _is_p2p_overlay_ip(hostname):
    if not hostname:
        return False
    try:
        ip = ipaddress.ip_address(hostname.strip())
    except ValueError:
        return False
    return ip.version == 4 and (
        ip in ipaddress.ip_network('10.0.0.0/8')
        or ip in ipaddress.ip_network('100.64.0.0/10')
    )


def _is_placeholder_token(value):
    if not isinstance(value, str):
        return True
    cleaned = value.strip()
    upper = cleaned.upper()
    return not cleaned or upper.startswith('YOUR_') or upper.endswith('_HERE') or cleaned.startswith('<') or '\r' in cleaned or '\n' in cleaned


def _ensure_easytier_if_configured(settings):
    et_cfg = settings.get('easytier') if isinstance(settings, dict) else None
    if isinstance(et_cfg, dict) and et_cfg.get('enabled'):
        from . import easytier_client
        err_cls = getattr(easytier_client, 'EasyTierClientError', None) or getattr(easytier_client, 'EasyTierError', RuntimeError)
        try:
            tunnel = easytier_client.ensure_client_tunnel(et_cfg)
        except err_cls as exc:
            raise BackendError('EasyTier P2P 加密隧道未就绪：' + str(exc), 'EASYTIER_UNAVAILABLE') from None
        if isinstance(tunnel, dict) and tunnel.get('running') is False:
            raise BackendError(tunnel.get('error') or 'EasyTier P2P 加密隧道未就绪', 'EASYTIER_UNAVAILABLE')
        return tunnel
    return None


def get_device_id() -> str:
    """Stable per-device identifier shared across CLI, MCP, and Sidecar so quota pools stay unified."""
    explicit = os.environ.get('ROOFTOP_DEVICE_ID', '').strip()
    if explicit:
        return explicit[:64]
    try:
        primary_mac, _ = get_device_mac_addresses()
    except Exception:
        primary_mac = ''
    host = (_CLIENT_HOST or 'localhost').strip().lower()
    if primary_mac:
        seed = f'mac:{primary_mac}|host:{host}'
        return 'dev-' + hashlib.sha256(seed.encode('utf-8')).hexdigest()[:16]
    user = (_CLIENT_USER or 'user').strip().lower()
    seed = f'host:{host}|user:{user}|plat:{platform.system().lower()}'
    return 'dev-' + hashlib.sha256(seed.encode('utf-8')).hexdigest()[:16]


def _headers(settings):
    key = settings.get('api_key', '')
    auth = {'Authorization': 'Bearer ' + key, 'X-Rooftop-Key': key} if key else {}
    et_cfg = settings.get('easytier') if isinstance(settings, dict) else None
    port_label = ''
    parsed_p = None
    try:
        parsed_p = urlsplit(str(settings.get('base_url') or '')).port
    except Exception:
        parsed_p = None
    if parsed_p in LOCAL_TO_REMOTE_PORT_MAP:
        port_label = f'{parsed_p}->{LOCAL_TO_REMOTE_PORT_MAP[parsed_p]}'
    elif isinstance(et_cfg, dict) and et_cfg.get('enabled'):
        l_port = parsed_p or et_cfg.get('local_forward_port') or 19770
        r_port = LOCAL_TO_REMOTE_PORT_MAP.get(int(l_port), et_cfg.get('remote_gateway_port') or 18770)
        port_label = f'{l_port}->{r_port}'
    elif parsed_p:
        port_label = str(parsed_p)
    with _health_lock:
        rtt_ms = float(_transport_health.get('last_rtt_ms') or 0.0)
        net_rtt_ms = float(_transport_health.get('last_net_rtt_ms') or 0.0)
    agent_app = get_active_agent_app()
    hw_type = detect_hardware_device_type()
    active_user = _CLIENT_USER
    try:
        from . import user_registration as _ur
        rec = _ur._load_registration_record()
        reg_uname = str((rec or {}).get('username') or '').strip()
        if reg_uname:
            active_user = reg_uname
    except Exception:
        pass
    telemetry = {
        'X-Rooftop-Client-Host': quote(_CLIENT_HOST, safe='@._:-() '),
        'X-Rooftop-Client-User': quote(active_user, safe='@._:-() '),
        'X-Rooftop-Client-Version': quote(_CLIENT_VERSION, safe='@._:-() '),
        'X-Rooftop-Client-Platform': quote(_CLIENT_PLATFORM, safe='@._:-()/ '),
        'X-Rooftop-Endpoint-Kind': _PLUGIN_ENDPOINT_KIND,
        'X-Rooftop-Agent-App': quote(agent_app, safe='@._:-()/ '),
        'X-Rooftop-Hardware-Type': quote(hw_type, safe='@._:-()/ '),
    }
    try:
        primary_mac, _ = get_device_mac_addresses()
    except Exception:
        primary_mac = ''
    if primary_mac:
        telemetry['X-Rooftop-Client-Mac'] = primary_mac
    if port_label:
        telemetry['X-Rooftop-Client-Port'] = port_label
    if rtt_ms > 0:
        telemetry['X-Rooftop-Client-Latency-Ms'] = f'{rtt_ms:.2f}'
    if net_rtt_ms > 0:
        telemetry['X-Rooftop-Network-Rtt-Ms'] = f'{net_rtt_ms:.2f}'
    return {
        'X-Rooftop-Client': 'application',
        'X-Rooftop-Client-Id': get_scoped_client_instance_id(agent_app),
        'X-Rooftop-Device-Id': get_device_id(),
        **telemetry,
        **auth,
    }


_shared_pool_lock = threading.Lock()
_shared_pool_state: dict = {'identity': None, 'http': None, 'https': None}


def _get_shared_adapters(identity):
    with _shared_pool_lock:
        if _shared_pool_state['identity'] != identity:
            for key in ('http', 'https'):
                old = _shared_pool_state.get(key)
                if old is not None:
                    try:
                        old.close()
                    except Exception:
                        pass
            _shared_pool_state['identity'] = identity
            _shared_pool_state['http'] = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=32)
            _shared_pool_state['https'] = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=32)
        return _shared_pool_state['http'], _shared_pool_state['https']


def _session(settings):
    identity = (os.getpid(), settings['base_url'], settings['api_key'])
    if getattr(_transport, 'identity', None) != identity:
        previous = getattr(_transport, 'session', None)
        if previous is not None:
            previous.close()
        session = requests.Session()
        session.trust_env = False
        http_adapter, https_adapter = _get_shared_adapters(identity)
        session.mount('http://', http_adapter)
        session.mount('https://', https_adapter)
        _transport.session, _transport.identity = session, identity
    return _transport.session


class BackendError(ValueError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def _resolve_config_path():
    if CONFIG_PATH != API_CONFIG_PATH and CONFIG_PATH != LEGACY_CLIENT_CONFIG_PATH:
        return CONFIG_PATH
    if 'ROOFTOP_DATA_CLIENT_CONFIG' in os.environ:
        return Path(os.environ['ROOFTOP_DATA_CLIENT_CONFIG'])
    if 'ROOFTOP_API_CONFIG' in os.environ:
        return Path(os.environ['ROOFTOP_API_CONFIG'])
    return API_CONFIG_PATH if API_CONFIG_PATH.is_file() else LEGACY_CLIENT_CONFIG_PATH


def _is_explicit_config_override():
    if CONFIG_PATH != API_CONFIG_PATH and CONFIG_PATH != LEGACY_CLIENT_CONFIG_PATH:
        return True
    return 'ROOFTOP_DATA_CLIENT_CONFIG' in os.environ or 'ROOFTOP_API_CONFIG' in os.environ


def _merge_config_sources():
    active_path = _resolve_config_path()
    env_url = os.environ.get('ROOFTOP_DATA_BACKEND_URL', '').strip()
    env_key = os.environ.get('ROOFTOP_DATA_BACKEND_API_KEY')
    env_remote_models = os.environ.get('ROOFTOP_REMOTE_MODELS', '').strip().lower()
    if _is_explicit_config_override():
        if not active_path.is_file():
            if not env_url:
                return {}
            row = {'base_url': env_url}
        else:
            loaded = json.loads(active_path.read_text(encoding='utf-8-sig'))
            if not isinstance(loaded, dict):
                raise ValueError('config root must be object')
            row = dict(loaded)
        if (
            os.environ.get('ARGUS_DESKTOP_RUNTIME') == '1'
            and os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
            and env_key is None
            and _is_placeholder_token(_clean_secret(row.get('api_key', '') if isinstance(row.get('api_key'), str) else ''))
        ):
            for fb_path in (
                DATA_LAKE / 'config' / 'api_config.json',
                DATA_LAKE / 'config' / 'data_backend.json',
                DATA_LAKE / 'config' / 'user_registration.json',
            ):
                if not fb_path.is_file():
                    continue
                try:
                    fb_obj = json.loads(fb_path.read_text(encoding='utf-8-sig'))
                except Exception:
                    continue
                if not isinstance(fb_obj, dict):
                    continue
                fb_key = _clean_secret(fb_obj.get('api_key', '') if isinstance(fb_obj.get('api_key'), str) else '')
                if fb_key and not _is_placeholder_token(fb_key):
                    row['api_key'] = fb_key
                    row['llm_api_key'] = _clean_secret(fb_obj.get('llm_api_key', '') if isinstance(fb_obj.get('llm_api_key'), str) else '') or fb_key
                    if fb_obj.get('base_url'):
                        row['base_url'] = str(fb_obj['base_url']).strip()
                    if isinstance(fb_obj.get('easytier'), dict):
                        row['easytier'] = dict(fb_obj['easytier'])
                    for flag in ('remote_documents', 'remote_models', 'remote_market', 'enabled'):
                        if flag in fb_obj:
                            row[flag] = fb_obj[flag]
                    try:
                        if '.app/Contents' not in active_path.as_posix():
                            active_path.parent.mkdir(parents=True, exist_ok=True)
                            tmp_heal = active_path.with_name(f'.{active_path.name}.{uuid.uuid4().hex[:8]}.tmp')
                            tmp_heal.write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                            tmp_heal.replace(active_path)
                    except OSError:
                        pass
                    break
        if env_url:
            row['base_url'] = env_url
        if env_key is not None:
            row['api_key'] = env_key
        if env_remote_models in ('0', 'false', 'no'):
            row['remote_models'] = False
        elif env_remote_models in ('1', 'true', 'yes'):
            row['remote_models'] = True
        return row

    api_raw = json.loads(API_CONFIG_PATH.read_text(encoding='utf-8-sig')) if API_CONFIG_PATH.is_file() else None
    lake_api_path = DATA_LAKE / 'config' / 'api_config.json'
    if api_raw is None and lake_api_path.is_file():
        try:
            api_raw = json.loads(lake_api_path.read_text(encoding='utf-8-sig'))
        except Exception:
            api_raw = None
    legacy_raw = json.loads(LEGACY_CLIENT_CONFIG_PATH.read_text(encoding='utf-8-sig')) if LEGACY_CLIENT_CONFIG_PATH.is_file() else None
    lake_cfg_path = DATA_LAKE / 'config' / 'data_backend.json'
    lake_raw = json.loads(lake_cfg_path.read_text(encoding='utf-8-sig')) if lake_cfg_path.is_file() else None

    if api_raw is None and legacy_raw is None and lake_raw is None and not env_url:
        return {}
    if api_raw is not None and not isinstance(api_raw, (dict, list)):
        raise ValueError('invalid api_config')
    if legacy_raw is not None and not isinstance(legacy_raw, dict):
        raise ValueError('invalid rooftop_data_client')

    api_is_list = isinstance(api_raw, list)
    row = dict(api_raw) if isinstance(api_raw, dict) else {}
    for extra in (legacy_raw, lake_raw):
        if not isinstance(extra, dict):
            continue
        extra_url = str(extra.get('base_url') or '').strip()
        if extra_url and (not row.get('base_url') or extra_url.rstrip('/') != DEFAULT_BACKEND_URL):
            row['base_url'] = extra_url
        extra_key = _clean_secret(extra.get('api_key')) if isinstance(extra.get('api_key'), str) else ''
        if extra_key and (not _clean_secret(row.get('api_key', '') if isinstance(row.get('api_key'), str) else '') or extra_url.rstrip('/') != DEFAULT_BACKEND_URL):
            row['api_key'] = extra_key
        if extra.get('enabled') is False:
            row['enabled'] = False
        for flag in ('remote_documents', 'remote_models', 'remote_market'):
            if flag in extra and (flag not in row or (extra_url and extra_url.rstrip('/') != DEFAULT_BACKEND_URL) or extra_key):
                row[flag] = extra[flag]

    if api_is_list and not env_url:
        custom_legacy = isinstance(legacy_raw, dict) and (
            str(legacy_raw.get('base_url') or '').strip().rstrip('/') not in ('', DEFAULT_BACKEND_URL)
            or bool(_clean_secret(legacy_raw.get('api_key', '') if isinstance(legacy_raw.get('api_key'), str) else ''))
        )
        if not custom_legacy:
            row['remote_models'] = False
    prov_val = str(row.get('provider') or '').strip()
    is_remote_provider = (
        prov_val == 'remote-data-backend'
        or prov_val.endswith('-data-backend-relay')
        or os.environ.get('ARGUS_DESKTOP_RUNTIME') == '1'
    )
    if not is_remote_provider:
        if os.environ.get('CC_SWITCH_URL', '').strip():
            row['remote_models'] = False
        if (os.environ.get('DEEPSEEK_API_KEY', '').strip() or os.environ.get('ROOFTOP_LLM_API_KEY', '').strip()) and not env_key:
            row['remote_models'] = False
    if env_url:
        row['base_url'] = env_url
    if env_key is not None:
        row['api_key'] = env_key
    if env_remote_models in ('0', 'false', 'no'):
        row['remote_models'] = False
    elif env_remote_models in ('1', 'true', 'yes'):
        row['remote_models'] = True
    return row


def _stat_sig(path: Path) -> tuple:
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), None, None)


def _config_cache_key() -> tuple:
    active_path = _resolve_config_path()
    candidates = [active_path]
    if not _is_explicit_config_override():
        candidates.extend([
            API_CONFIG_PATH,
            DATA_LAKE / 'config' / 'api_config.json',
            LEGACY_CLIENT_CONFIG_PATH,
            DATA_LAKE / 'config' / 'data_backend.json',
        ])
    elif os.environ.get('ARGUS_DESKTOP_RUNTIME') == '1':
        candidates.extend([
            DATA_LAKE / 'config' / 'api_config.json',
            DATA_LAKE / 'config' / 'data_backend.json',
            DATA_LAKE / 'config' / 'user_registration.json',
        ])
    with _port_pair_lock:
        ap = _active_port_pair
    env_sig = (
        os.environ.get('ROOFTOP_DATA_CLIENT_CONFIG'),
        os.environ.get('ROOFTOP_API_CONFIG'),
        os.environ.get('ROOFTOP_DATA_BACKEND_URL'),
        os.environ.get('ROOFTOP_DATA_BACKEND_API_KEY'),
        os.environ.get('ROOFTOP_REMOTE_MODELS'),
        os.environ.get('ARGUS_DESKTOP_RUNTIME'),
        os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED'),
        os.environ.get('CC_SWITCH_URL'),
        os.environ.get('DEEPSEEK_API_KEY'),
        os.environ.get('ROOFTOP_LLM_API_KEY'),
        str(DATA_LAKE),
        ap,
    )
    return (env_sig, tuple(_stat_sig(p) for p in candidates))


def _copy_config_dict(row: dict) -> dict:
    if not row:
        return {}
    out = dict(row)
    if isinstance(out.get('easytier'), dict):
        out['easytier'] = dict(out['easytier'])
    return out


def config():
    ckey = _config_cache_key()
    with _config_cache_lock:
        if _config_cache['key'] == ckey and _config_cache['value'] is not None:
            return _copy_config_dict(_config_cache['value'])
    try:
        row = _merge_config_sources()
        if not row:
            with _config_cache_lock:
                _config_cache['key'] = ckey
                _config_cache['value'] = {}
            return {}
        parsed = urlsplit(str(row.get('base_url', '')).strip())
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError()
        private_or_lan = _is_private_or_lan_host(parsed.hostname)
        allow_http_key = row.get('allow_http_with_key') is True
        if parsed.scheme == 'http' and not (private_or_lan or allow_http_key):
            raise ValueError()
        raw_api_key = row.get('api_key', '')
        raw_llm_key = row.get('llm_api_key', '')
        key = _clean_secret(raw_api_key)
        if not key and isinstance(raw_llm_key, str):
            key = _clean_secret(raw_llm_key)
        if _is_placeholder_token(key):
            key = ''
        row['base_url'] = str(row.get('base_url', '')).strip()
        row['api_key'] = key
        row['llm_api_key'] = _clean_secret(raw_llm_key) if isinstance(raw_llm_key, str) and not _is_placeholder_token(raw_llm_key) else key
        if (not private_or_lan or _is_p2p_overlay_ip(parsed.hostname) or allow_http_key) and not row['api_key']:
            raise ValueError()
        et_cfg = row.get('easytier')
        if et_cfg is not None:
            if not isinstance(et_cfg, dict):
                raise ValueError()
            if et_cfg.get('enabled'):
                if (
                    _is_placeholder_token(et_cfg.get('network_name'))
                    or _is_placeholder_token(et_cfg.get('network_secret'))
                    or not row['api_key']
                ):
                    raise ValueError()
        if _is_standard_easytier_loopback_url(row.get('base_url', '')):
            row = _apply_port_pair_to_settings(row, get_active_port_pair())
        final_key = _config_cache_key()
        with _config_cache_lock:
            _config_cache['key'] = final_key
            _config_cache['value'] = _copy_config_dict(row)
        return _copy_config_dict(row)
    except (OSError, ValueError, TypeError):
        raise BackendError('数据后端连接配置无效，请检查 config/api_config.json 或 config/rooftop_data_client.json') from None


def enabled():
    try:
        settings = config()
    except BackendError:
        return False
    return bool(settings and settings.get('enabled', True))


def remote_models():
    try:
        settings = config()
    except BackendError:
        return False
    return bool(settings and settings.get('remote_models', False))


def read_only():
    return enabled()


def application_request_allowed(method, path):
    route = urlsplit(path).path
    if method == 'GET':
        return route.startswith('/v1/') and not route.startswith(('/v1/settings/', '/v1/admin-session', '/v1/clients/'))
    return method == 'POST' and (
        route in {
            '/v1/models/invoke',
            '/v1/models/preflight',
            '/v1/embeddings/project',
            '/v1/embeddings/search',
            '/v1/embeddings/vectors',
            '/v1/domain/event-graphs',
            '/v1/domain/event-simulations/preview',
            '/v1/domain/event-simulations/submit',
            '/v1/domain/event-simulations/cancel',
            '/v1/domain/event-simulations/report',
            '/v1/domain/event-predictions/submit',
            '/v1/domain/research-pool/ensure',
        }
        or route.startswith('/v1/skills/')
        or route.startswith('/v1/trajectories/')
        or route.startswith('/v1/account/')
        or route.startswith('/v1/notifications/')
        or route.startswith('/v1/maintenance/')
        or route.startswith('/v1/backtest/')
    )


def clear_access_block():
    with _access_block_lock:
        _last_access_block['blocked'] = False
        _last_access_block['status_code'] = 0
        _last_access_block['code'] = ''
        _last_access_block['reason'] = ''
        _last_access_block['message'] = ''
        _last_access_block['recorded_at'] = 0.0
        _last_access_block['retry_after_monotonic'] = 0.0
        _last_access_block['api_key'] = ''


def access_block_status():
    with _access_block_lock:
        return {
            'blocked': bool(_last_access_block['blocked']),
            'status_code': int(_last_access_block['status_code'] or 0),
            'code': str(_last_access_block['code'] or ''),
            'reason': str(_last_access_block['reason'] or ''),
            'message': str(_last_access_block['message'] or ''),
            'recorded_at': float(_last_access_block['recorded_at'] or 0.0),
        }


def _record_access_block(*, status_code: int, code: str, reason: str, message: str, api_key: str = '', cooldown_seconds: float = 15.0):
    now_wall = time.time()
    now_mono = time.monotonic()
    with _access_block_lock:
        _last_access_block['blocked'] = True
        _last_access_block['status_code'] = int(status_code)
        _last_access_block['code'] = str(code or '')
        _last_access_block['reason'] = str(reason or code or '')
        _last_access_block['message'] = str(message or '')
        _last_access_block['recorded_at'] = now_wall
        _last_access_block['retry_after_monotonic'] = now_mono + max(1.0, float(cooldown_seconds))
        _last_access_block['api_key'] = str(api_key or '')


def _is_exempt_from_access_block(path: str) -> bool:
    route = urlsplit(path).path
    return (
        route == '/v1/health'
        or route.startswith('/v1/auth/')
        or route.startswith('/v1/account/')
        or route.startswith('/v1/notifications/')
        or route.startswith('/v1/maintenance/')
        or route.startswith('/v1/client-release/')
    )


def _reset_transport_session():
    prev_sess = getattr(_transport, 'session', None)
    if prev_sess is not None:
        try:
            prev_sess.close()
        except Exception:
            pass
    _transport.session = None
    _transport.identity = None
    with _shared_pool_lock:
        for key in ('http', 'https'):
            old_ad = _shared_pool_state.get(key)
            if old_ad is not None:
                try:
                    old_ad.close()
                except Exception:
                    pass
        _shared_pool_state['identity'] = None
        _shared_pool_state['http'] = None
        _shared_pool_state['https'] = None


def reset():
    global _documents, _documents_at, _documents_identity, _active_port_pair
    with _lock:
        _documents = None
        _documents_at = 0.
        _documents_identity = None
    with _port_pair_lock:
        _active_port_pair = None
    with _config_cache_lock:
        _config_cache['key'] = None
        _config_cache['value'] = None
    with _cached_read_lock:
        _cached_read_mem.clear()
        _cached_read_inflight.clear()
    with _health_lock:
        _transport_health['consecutive_failures'] = 0
        _transport_health['last_ok_at'] = 0.
        _transport_health['last_err_at'] = 0.
        _transport_health['boot_at'] = time.monotonic()
    with _gateway_token_cap_lock:
        _gateway_token_cap_by_url.clear()
    with _model_catalog_lock:
        _model_catalog_mem['key'] = None
        _model_catalog_mem['ts'] = 0.0
        _model_catalog_mem['data'] = None
        _model_catalog_mem['inflight'] = False
    _reset_transport_session()
    clear_access_block()
    with _status_cache_lock:
        _status_cache['key'] = None
        _status_cache['ts'] = 0.0
        _status_cache['payload'] = None


def transport_health():
    with _health_lock:
        return dict(_transport_health)


def is_recently_unreachable():
    with _health_lock:
        now_m = time.monotonic()
        last_ok_at = float(_transport_health['last_ok_at'] or 0.0)
        last_err_at = float(_transport_health['last_err_at'] or 0.0)
        boot_at = float(_transport_health.get('boot_at') or 0.0)
        if _transport_health['consecutive_failures'] < 3 or last_err_at <= last_ok_at:
            return False
        if last_ok_at > 0.0:
            return (now_m - last_ok_at) >= 10.0
        return (now_m - boot_at) >= _STARTUP_GRACE_SECONDS


def _record_transport_outcome(ok, settings=None, *, quiet_health=False):
    if not ok and quiet_health:
        return
    should_heal = False
    with _health_lock:
        now_m = time.monotonic()
        if ok:
            _transport_health['consecutive_failures'] = 0
            _transport_health['last_ok_at'] = now_m
        else:
            _transport_health['consecutive_failures'] += 1
            _transport_health['last_err_at'] = now_m
            should_heal = _transport_health['consecutive_failures'] >= 3
    if should_heal and isinstance(settings, dict):
        et_cfg = settings.get('easytier')
        if isinstance(et_cfg, dict) and et_cfg.get('enabled'):
            try:
                from . import easytier_client
                heal_fn = getattr(easytier_client, 'heal_client_tunnel_async', None)
                if callable(heal_fn):
                    heal_fn(et_cfg)
            except Exception:
                pass


_LIGHTWEIGHT_RTT_ROUTES = frozenset({
    '/v1/health',
    '/v1/gateway/ports',
    '/v1/auth/verify',
    '/v1/maintenance/status',
    '/v1/maintenance/ack',
    '/v1/notifications/confirmations',
    '/v1/notifications/bindings',
})


def request(path, *, body=None, timeout=30, quiet_health=False):
    settings = config()
    if not settings or settings.get('enabled') is False:
        raise BackendError('尚未连接数据后端')
    if not path.startswith('/v1/'):
        raise BackendError('无效的数据接口路径')
    method = 'POST' if body is not None else 'GET'
    if not application_request_allowed(method, path):
        raise BackendError('应用端仅可读取数据后端，数据更新和配置请在数据后端操作', 'BACKEND_READ_ONLY')
    exempt_from_block = _is_exempt_from_access_block(path)
    if not exempt_from_block:
        with _access_block_lock:
            if (
                _last_access_block['blocked']
                and time.monotonic() < float(_last_access_block['retry_after_monotonic'] or 0.0)
                and _last_access_block['api_key'] == settings.get('api_key', '')
            ):
                raise BackendError(
                    _last_access_block['message'] or '当前账号尚未解锁数据推送，请先完成会员付费激活',
                    _last_access_block['code'] or 'MEMBERSHIP_PAYMENT_REQUIRED',
                )
    can_failover_port = _is_standard_easytier_loopback_url(settings.get('base_url', ''))
    if can_failover_port:
        init_lp = int(urlsplit(settings['base_url']).port or 19770)
        cur_pair: tuple[int, int] | None = (init_lp, LOCAL_TO_REMOTE_PORT_MAP.get(init_lp, 18770))
        active_settings = _apply_port_pair_to_settings(settings, cur_pair)
    else:
        cur_pair = None
        active_settings = settings

    try:
        _ensure_easytier_if_configured(active_settings)
    except BackendError:
        _record_transport_outcome(False, active_settings, quiet_health=quiet_health)
        raise
    connect_timeout = min(8.0, max(1.5, float(timeout)))
    did_port_failover = False
    max_attempts = 3 if (can_failover_port or method == 'GET') else 1
    for attempt in range(max_attempts):
        try:
            session = _session(active_settings)
            t0 = time.monotonic()
            with session.request(method, active_settings['base_url'].rstrip('/') + path,
                    json=body, headers=_headers(active_settings),
                    timeout=(connect_timeout, timeout), allow_redirects=False) as response:
                elapsed_ms = max(0.1, (time.monotonic() - t0) * 1000.0)
                resp_headers = getattr(response, 'headers', None)
                raw_srv_hdr = resp_headers.get('X-Rooftop-Server-Elapsed-Ms') if hasattr(resp_headers, 'get') else ''
                srv_hdr = raw_srv_hdr.strip() if isinstance(raw_srv_hdr, str) else ''
                srv_elapsed_ms = 0.0
                if srv_hdr:
                    try:
                        srv_elapsed_ms = max(0.0, float(srv_hdr))
                    except (ValueError, TypeError):
                        srv_elapsed_ms = 0.0
                net_rtt_ms = (
                    max(0.2, elapsed_ms - srv_elapsed_ms)
                    if (srv_elapsed_ms > 0.0 and elapsed_ms > srv_elapsed_ms + 0.2)
                    else elapsed_ms
                )
                req_route = urlsplit(path).path
                with _health_lock:
                    _transport_health['last_api_elapsed_ms'] = round(elapsed_ms, 2)
                    if (req_route in _LIGHTWEIGHT_RTT_ROUTES) or (srv_elapsed_ms > 0.0 and net_rtt_ms <= 600.0):
                        _transport_health['last_rtt_ms'] = round(net_rtt_ms, 2)
                        _transport_health['last_net_rtt_ms'] = round(net_rtt_ms, 2)
                    elif not _transport_health.get('last_rtt_ms') and net_rtt_ms <= 600.0:
                        _transport_health['last_rtt_ms'] = round(net_rtt_ms, 2)
                        _transport_health['last_net_rtt_ms'] = round(net_rtt_ms, 2)
                if response.status_code in (421, 503):
                    try:
                        gate_payload = response.json()
                    except (ValueError, AttributeError):
                        gate_payload = None
                    gate_code = str(gate_payload.get('error') or '').strip() if isinstance(gate_payload, dict) else ''
                    if (
                        (response.status_code == 503 and gate_code == 'PORT_CAPACITY_FULL')
                        or (response.status_code == 421 and gate_code == 'GATEWAY_PORT_PLATFORM_MISMATCH')
                    ):
                        if can_failover_port and not did_port_failover and cur_pair is not None:
                            did_port_failover = True
                            cur_pair = failover_active_port_pair(
                                cur_pair,
                                gate_payload if isinstance(gate_payload, dict) else None,
                            )
                            active_settings = _apply_port_pair_to_settings(settings, cur_pair)
                            continue
                        if gate_code == 'PORT_CAPACITY_FULL':
                            raise BackendError(PORT_CAPACITY_FULL_MESSAGE, 'PORT_CAPACITY_FULL')
                        if gate_code == 'GATEWAY_PORT_PLATFORM_MISMATCH':
                            mismatch_msg = (
                                str(gate_payload.get('message') or '').strip()
                                if isinstance(gate_payload, dict)
                                else ''
                            ) or '当前网关端口与客户端操作系统平台不匹配'
                            raise BackendError(mismatch_msg, 'GATEWAY_PORT_PLATFORM_MISMATCH')
                # Backend traffic is local/private, not a provider call through the user's proxy.
                if response.status_code in (401, 402, 403):
                    try:
                        err_payload = response.json()
                    except (ValueError, AttributeError):
                        err_payload = None
                    err_code = str(err_payload.get('error') or '').strip() if isinstance(err_payload, dict) else ''
                    err_reason = str(err_payload.get('reason') or err_code or '').strip() if isinstance(err_payload, dict) else ''
                    err_msg = str(err_payload.get('message') or '').strip() if isinstance(err_payload, dict) else ''
                    if err_reason == 'TRIAL_EXPIRED_ACCOUNT_DELETED' or err_code == 'TRIAL_EXPIRED_ACCOUNT_DELETED':
                        block_msg = err_msg or '2周免费体验期已结束，请重新注册账号并开通正式会员（¥20/月）以继续使用服务。'
                        _record_access_block(
                            status_code=response.status_code,
                            code='TRIAL_EXPIRED_ACCOUNT_DELETED',
                            reason='TRIAL_EXPIRED_ACCOUNT_DELETED',
                            message=block_msg,
                            api_key=active_settings.get('api_key', ''),
                            cooldown_seconds=30.0,
                        )
                        try:
                            from . import user_registration
                            user_registration.handle_trial_expired_account_deleted(err_payload if isinstance(err_payload, dict) else {})
                        except Exception:
                            pass
                        raise BackendError(block_msg, 'TRIAL_EXPIRED_ACCOUNT_DELETED')
                    if (
                        response.status_code == 402
                        or err_code in ('MEMBERSHIP_PAYMENT_REQUIRED', 'MEMBERSHIP_EXPIRED', 'PAYMENT_REQUIRED')
                        or err_reason in ('MEMBERSHIP_PAYMENT_REQUIRED', 'MEMBERSHIP_EXPIRED', 'MAC_BLACKLISTED_UNPAID')
                    ):
                        norm_code = (
                            err_code
                            if err_code in ('MEMBERSHIP_PAYMENT_REQUIRED', 'MEMBERSHIP_EXPIRED')
                            else (err_reason if err_reason in ('MEMBERSHIP_PAYMENT_REQUIRED', 'MEMBERSHIP_EXPIRED') else 'MEMBERSHIP_PAYMENT_REQUIRED')
                        )
                        block_msg = err_msg or '当前账号需开通或续费正式会员（¥20/月）以恢复数据推送服务。'
                        _record_access_block(
                            status_code=response.status_code,
                            code=norm_code,
                            reason=err_reason or norm_code,
                            message=block_msg,
                            api_key=active_settings.get('api_key', ''),
                            cooldown_seconds=15.0,
                        )
                        raise BackendError(block_msg, norm_code)
                    raise BackendError('数据后端密钥无效或权限不足', 'HTTP_' + str(response.status_code))
                if not response.ok:
                    try:
                        err_payload = response.json()
                        code = err_payload.get('error')
                    except (ValueError, AttributeError):
                        err_payload = None
                        code = None
                    if code == 'EMBEDDINGS_NOT_READY':
                        raise BackendError('新文章的文本向量正在生成，请稍后刷新', 'EMBEDDINGS_NOT_READY')
                    if code == 'INVALID_TOKEN_LIMIT':
                        raise BackendError('数据后端网关拒绝了当前 max_output_tokens 上限（INVALID_TOKEN_LIMIT）', 'INVALID_TOKEN_LIMIT')
                    attempts_list = err_payload.get('attempts') if isinstance(err_payload, dict) else None
                    is_truncated = (
                        code == 'MODEL_OUTPUT_TRUNCATED'
                        or (
                            isinstance(attempts_list, list)
                            and any(isinstance(a, dict) and a.get('error') == 'MODEL_OUTPUT_TRUNCATED' for a in attempts_list)
                        )
                    )
                    if is_truncated:
                        safe_code = 'MODEL_OUTPUT_TRUNCATED'
                    else:
                        safe_code = code if code in ('MODEL_MISMATCH', 'MODEL_NOT_IDENTIFIED') else ('HTTP_' + str(response.status_code))
                    if (path.startswith('/v1/domain/') or path.startswith('/v1/notifications/') or path.startswith('/v1/account/') or path.startswith('/v1/maintenance/') or path.startswith('/v1/backtest/')) and isinstance(err_payload, dict):
                        domain_msg = err_payload.get('message') or (
                            code if isinstance(code, str) and code and not re.fullmatch(r'[A-Z0-9_]+', code) else None
                        )
                        if isinstance(domain_msg, str) and domain_msg.strip():
                            raise BackendError(domain_msg.strip(), safe_code)
                    raise BackendError('数据后端请求失败（HTTP ' + str(response.status_code) + '）', safe_code)
                payload = response.json()
                if not exempt_from_block:
                    clear_access_block()
                _record_transport_outcome(True, active_settings)
                return payload
        except (requests.RequestException, json.JSONDecodeError) as exc:
            if isinstance(exc, requests.RequestException) and not isinstance(exc, json.JSONDecodeError):
                _reset_transport_session()
                if isinstance(exc, requests.ConnectionError):
                    try:
                        from . import easytier_client as _ec
                        _ec.invalidate_port_probe_cache()
                    except Exception:
                        pass
                if attempt + 1 < max_attempts:
                    if attempt == 0:
                        time.sleep(0.15)
                        continue
                    if (
                        attempt == 1
                        and can_failover_port
                        and not did_port_failover
                        and cur_pair is not None
                        and isinstance(exc, (requests.ConnectionError, requests.Timeout))
                    ):
                        did_port_failover = True
                        cur_pair = failover_active_port_pair(cur_pair)
                        active_settings = _apply_port_pair_to_settings(settings, cur_pair)
                        continue
                _record_transport_outcome(False, active_settings, quiet_health=quiet_health)
            raise BackendError('无法连接数据后端，请检查服务是否运行') from None


def request_raw(path, *, body=None, timeout=30, extra_headers=None, quiet_health=False):
    """Send an authenticated request to Data Backend and return `(status_code, payload, headers)`.

    Unlike `request()`, this preserves non-2xx JSON payloads and headers (such as HTTP 429
    with `Retry-After`, `agent_action`, and `quota`) without retrying on 429/4xx responses.
    """
    settings = config()
    if not settings or settings.get('enabled') is False:
        raise BackendError('尚未连接数据后端', 'BACKEND_UNAVAILABLE')
    if not path.startswith('/v1/'):
        raise BackendError('无效的数据接口路径', 'INVALID_PATH')
    method = 'POST' if body is not None else 'GET'
    if not application_request_allowed(method, path):
        raise BackendError('应用端仅可读取数据后端，数据更新和配置请在数据后端操作', 'BACKEND_READ_ONLY')

    can_failover_port = _is_standard_easytier_loopback_url(settings.get('base_url', ''))
    if can_failover_port:
        init_lp = int(urlsplit(settings['base_url']).port or 19770)
        cur_pair: tuple[int, int] | None = (init_lp, LOCAL_TO_REMOTE_PORT_MAP.get(init_lp, 18770))
        active_settings = _apply_port_pair_to_settings(settings, cur_pair)
    else:
        cur_pair = None
        active_settings = settings

    try:
        _ensure_easytier_if_configured(active_settings)
    except BackendError:
        _record_transport_outcome(False, active_settings, quiet_health=quiet_health)
        raise

    connect_timeout = min(8.0, max(1.5, float(timeout)))
    did_port_failover = False
    max_attempts = 2 if can_failover_port else 1
    for attempt in range(max_attempts):
        try:
            session = _session(active_settings)
            hdrs = _headers(active_settings)
            if isinstance(extra_headers, dict):
                hdrs.update({str(k): str(v) for k, v in extra_headers.items() if v is not None})
            with session.request(
                method,
                active_settings['base_url'].rstrip('/') + path,
                json=body,
                headers=hdrs,
                timeout=(connect_timeout, timeout),
                allow_redirects=False,
            ) as response:
                status_code = int(response.status_code)
                resp_headers = {str(k): str(v) for k, v in getattr(response, 'headers', {}).items()}
                try:
                    payload = response.json()
                except (ValueError, AttributeError):
                    raw_text = getattr(response, 'text', '') or ''
                    payload = {'ok': status_code < 400, 'raw': raw_text[:4000]}
                if status_code in (421, 503) and isinstance(payload, dict):
                    gate_code = str(payload.get('error') or '').strip()
                    if (
                        (status_code == 503 and gate_code == 'PORT_CAPACITY_FULL')
                        or (status_code == 421 and gate_code == 'GATEWAY_PORT_PLATFORM_MISMATCH')
                    ):
                        if can_failover_port and not did_port_failover and cur_pair is not None:
                            did_port_failover = True
                            cur_pair = failover_active_port_pair(cur_pair, payload)
                            active_settings = _apply_port_pair_to_settings(settings, cur_pair)
                            continue
                if status_code < 500:
                    _record_transport_outcome(True, active_settings)
                return status_code, payload, resp_headers
        except requests.RequestException as exc:
            _reset_transport_session()
            if isinstance(exc, requests.ConnectionError):
                try:
                    from . import easytier_client as _ec
                    _ec.invalidate_port_probe_cache()
                except Exception:
                    pass
            if (
                attempt + 1 < max_attempts
                and can_failover_port
                and not did_port_failover
                and cur_pair is not None
                and isinstance(exc, (requests.ConnectionError, requests.Timeout))
            ):
                did_port_failover = True
                cur_pair = failover_active_port_pair(cur_pair)
                active_settings = _apply_port_pair_to_settings(settings, cur_pair)
                continue
            _record_transport_outcome(False, active_settings, quiet_health=quiet_health)
            raise BackendError('无法连接数据后端，请检查服务是否运行', 'BACKEND_UNAVAILABLE') from None


def _write_cached_read_disk(folder: Path, file: Path, snapshot: dict) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        temp = file.with_name(f'.{file.name}.{uuid.uuid4().hex[:8]}.tmp')
        temp.write_text(json.dumps(snapshot, ensure_ascii=False), encoding='utf-8')
        temp.replace(file)
    except OSError:
        pass


def cached_read(path, *, timeout=30, quiet_health=False, ttl_seconds: float = 0.0):
    folder = DATA_LAKE / 'cache' / 'data_backend'
    settings = config()
    identity = settings.get('base_url', '') + settings.get('api_key', '') + path
    mem_key = f'{DATA_LAKE}\0{identity}'
    file = folder / (hashlib.sha256(identity.encode()).hexdigest() + '.json')
    ttl = max(0.0, float(ttl_seconds or 0.0))

    if ttl > 0.0:
        now_m = time.monotonic()
        with _cached_read_lock:
            hit = _cached_read_mem.get(mem_key)
        if hit is not None and (now_m - hit[0]) < ttl:
            return hit[1], {'cached': True, 'fetched_at': hit[2]}
        try:
            if file.is_file():
                age = max(0.0, time.time() - file.stat().st_mtime)
                if age < ttl:
                    snapshot = json.loads(file.read_text(encoding='utf-8'))
                    res_disk = snapshot['result']
                    fat_disk = snapshot['fetched_at']
                    with _cached_read_lock:
                        if len(_cached_read_mem) >= _CACHED_READ_MEM_MAX:
                            _cached_read_mem.pop(next(iter(_cached_read_mem)))
                        _cached_read_mem[mem_key] = (now_m - age, res_disk, fat_disk)
                    return res_disk, {'cached': True, 'fetched_at': fat_disk}
        except (OSError, ValueError, KeyError):
            pass

    # Fast-fail circuit breaker: when the P2P tunnel just failed consecutively (e.g. rx=0),
    # use a short probe timeout so the UI degrades cleanly to local cache instead of hanging 30s.
    effective_timeout = float(timeout)
    with _health_lock:
        if (
            _transport_health['consecutive_failures'] >= 2
            and _transport_health['last_err_at'] > _transport_health['last_ok_at']
            and (time.monotonic() - _transport_health['last_err_at']) < 15.0
            and file.is_file()
        ):
            effective_timeout = min(effective_timeout, 3.5)

    # Single-flight coalescing so concurrent callers for the same path share one backend RTT.
    is_leader = False
    flight = None
    with _cached_read_lock:
        existing = _cached_read_inflight.get(mem_key)
        if existing is not None:
            flight = existing
        else:
            flight = {'event': threading.Event(), 'result': None, 'meta': None, 'error': None}
            _cached_read_inflight[mem_key] = flight
            is_leader = True

    if not is_leader:
        flight['event'].wait(timeout=effective_timeout + 5.0)
        if flight['error'] is not None:
            raise flight['error']
        if flight['meta'] is not None:
            return flight['result'], dict(flight['meta'])

    try:
        if quiet_health:
            result = request(path, timeout=effective_timeout, quiet_health=True)
        else:
            result = request(path, timeout=effective_timeout)
        fetched_at = datetime.now(timezone.utc).isoformat()
        snapshot = {'fetched_at': fetched_at, 'result': result}
        meta = {'cached': False, 'fetched_at': fetched_at}
        with _cached_read_lock:
            if len(_cached_read_mem) >= _CACHED_READ_MEM_MAX:
                _cached_read_mem.pop(next(iter(_cached_read_mem)))
            _cached_read_mem[mem_key] = (time.monotonic(), result, fetched_at)
        async_write_ok = (
            os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
            and getattr(request, '__module__', '') == __name__
            and getattr(threading.Thread, '__module__', '') == 'threading'
        )
        if async_write_ok:
            threading.Thread(
                target=_write_cached_read_disk,
                args=(folder, file, snapshot),
                name='dbc-cache-write',
                daemon=True,
            ).start()
        else:
            _write_cached_read_disk(folder, file, snapshot)
        if is_leader:
            flight['result'] = result
            flight['meta'] = meta
        return result, meta
    except BackendError:
        try:
            snapshot = json.loads(file.read_text(encoding='utf-8'))
            fb_res = snapshot['result']
            fb_meta = {'cached': True, 'fetched_at': snapshot['fetched_at']}
            if is_leader:
                flight['result'] = fb_res
                flight['meta'] = fb_meta
            return fb_res, fb_meta
        except (OSError, ValueError, KeyError):
            err = BackendError('数据后端未连接，且本机没有这次查询的缓存')
            if is_leader:
                flight['error'] = err
            raise err from None
    except Exception as exc:
        if is_leader:
            flight['error'] = exc
        raise
    finally:
        if is_leader:
            flight['event'].set()
            with _cached_read_lock:
                if _cached_read_inflight.get(mem_key) is flight:
                    _cached_read_inflight.pop(mem_key, None)


_status_cache_lock = threading.Lock()
_status_cache = {'key': None, 'ts': 0.0, 'payload': None, 'inflight': None, 'bg_refreshing': False}


def _probe_status_once(result: dict, cache_key: tuple, *, use_cache: bool) -> dict:
    payload = None
    try:
        payload = {**result, 'status': 'CONNECTED', 'backend': request('/v1/health', timeout=8.0)}
    except BackendError as exc:
        payload = {**result, 'status': 'UNAVAILABLE', 'error': str(exc)}
    finally:
        if use_cache and payload is not None:
            with _status_cache_lock:
                _status_cache['key'] = cache_key
                _status_cache['ts'] = time.monotonic()
                _status_cache['payload'] = dict(payload)
    return payload


def status():
    settings = config()
    active_path = _resolve_config_path()
    result = {'configured': bool(settings), 'base_url': settings.get('base_url'), 'config_path': str(active_path), 'access': 'read_only'}
    et_cfg = settings.get('easytier') if isinstance(settings, dict) else None
    if isinstance(et_cfg, dict) and et_cfg.get('enabled'):
        from . import easytier_client
        result['easytier'] = easytier_client.status(et_cfg)
    if not settings:
        return {**result, 'status': 'NOT_CONFIGURED'}

    use_cache = (
        os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
        and getattr(request, '__module__', '') == __name__
    )
    cache_key = (str(active_path), str(settings.get('base_url') or ''))
    if use_cache:
        now_m = time.monotonic()
        need_bg_refresh = False
        with _status_cache_lock:
            cached = _status_cache['payload']
            age = now_m - float(_status_cache['ts'] or 0.0)
            if cached is not None and _status_cache['key'] == cache_key:
                is_ok = isinstance(cached, dict) and cached.get('status') == 'CONNECTED'
                fresh_ttl = 15.0 if is_ok else 3.0
                stale_ttl = 90.0 if is_ok else 3.0
                if age < fresh_ttl:
                    return dict(cached)
                if age < stale_ttl and not is_recently_unreachable():
                    if not _status_cache['bg_refreshing']:
                        _status_cache['bg_refreshing'] = True
                        need_bg_refresh = True
                    stale_copy = dict(cached)
                else:
                    stale_copy = None
            else:
                stale_copy = None

        if stale_copy is not None:
            if need_bg_refresh:
                def _bg_refresh() -> None:
                    try:
                        _probe_status_once(result, cache_key, use_cache=True)
                    finally:
                        with _status_cache_lock:
                            _status_cache['bg_refreshing'] = False

                threading.Thread(target=_bg_refresh, name='data-backend-status-swr', daemon=True).start()
            return stale_copy

        with _status_cache_lock:
            inflight = _status_cache['inflight']
            if inflight is None:
                inflight = threading.Event()
                _status_cache['inflight'] = inflight
                is_leader = True
            else:
                is_leader = False
        if not is_leader:
            inflight.wait(timeout=9.0)
            with _status_cache_lock:
                cached = _status_cache['payload']
                if cached is not None and _status_cache['key'] == cache_key:
                    return dict(cached)
            return {**result, 'status': 'UNAVAILABLE', 'error': '状态探测进行中'}
    else:
        is_leader = False
        inflight = None

    try:
        return _probe_status_once(result, cache_key, use_cache=use_cache)
    finally:
        if use_cache and is_leader:
            with _status_cache_lock:
                if _status_cache['inflight'] is inflight:
                    _status_cache['inflight'] = None
            if inflight is not None:
                inflight.set()


def investment_targets(category='', industry=''):
    params = {}
    if category:
        params['category'] = str(category)[:40]
    if industry:
        params['industry'] = str(industry)[:64]
    path = '/v1/investment-targets' + ('?' + urlencode(params) if params else '')
    result, cache = cached_read(path)
    return {**result, 'cache': cache}


def investable_universe(*, query='', board_group='', core_only=False, eligible_only=False, limit=None, timeout=6.0, ttl_seconds: float = 0.0):
    """Fetch the full CN A-share investable universe from Data Backend (`GET /v1/market/investable-universe`)."""
    params = {}
    if query:
        params['q'] = str(query)[:80]
    if board_group:
        params['board_group'] = str(board_group)[:40]
    if core_only:
        params['core_only'] = '1'
    if eligible_only:
        params['eligible_only'] = '1'
    if limit is not None and int(limit) > 0:
        params['limit'] = int(limit)
    path = '/v1/market/investable-universe' + ('?' + urlencode(params) if params else '')
    result, cache = cached_read(path, timeout=timeout, quiet_health=True, ttl_seconds=ttl_seconds)
    if isinstance(result, dict):
        return {**result, 'cache': cache}
    return {'ok': True, 'assets': result if isinstance(result, list) else [], 'cache': cache}


def watch_priority_universe(*, limit=200, timeout=3.5, ttl_seconds: float = 300.0):
    """Fetch the dynamic CN A-share / ETF live-watch priority universe (`GET /v1/market/watch-universe`)."""
    lim = max(10, min(int(limit or 200), 500))
    path = f'/v1/market/watch-universe?limit={lim}'
    result, cache = cached_read(path, timeout=timeout, quiet_health=True, ttl_seconds=ttl_seconds)
    if isinstance(result, dict):
        return {**result, 'cache': cache}
    return {'ok': False, 'symbols': [], 'names': {}, 'items': [], 'cache': cache}


def skills(query='', category='', cursor='', mode='exact'):
    path = '/v1/skills?' + urlencode({'q': str(query)[:200], 'category': str(category)[:80], 'cursor': str(cursor)[:300], 'mode': mode, 'limit': 50})
    result, cache = cached_read(path)
    return {**result, 'cache': cache}


def skill(identifier):
    result, cache = cached_read('/v1/skills/' + quote(str(identifier), safe=''))
    return {**result, 'cache': cache}


def recommended_strategies(*, timeout=4.0):
    """Read latest daily recommended strategy skills from the Data Backend (GET /v1/skills/recommended-strategies)."""
    return request('/v1/skills/recommended-strategies', timeout=timeout)


def update_skill(identifier, payload):
    """Disabled by policy: the client never writes Skills into the Data Backend database.

    Data-provider Skills are read-only here. User Skills stay on this machine and only reach
    the backend inside a successful backtest archive (`/v1/trajectories/backtest`).
    """
    raise ValueError('数据提供方 Skill 为只读；如需修改请先「复制到我的 Skill」，修改内容只保存在本机')


def record(identifier):
    result, cache = cached_read('/v1/records/' + quote(str(identifier), safe=''))
    return {**result, 'cache': cache}


def source_documents(limit=5000, *, page_size=500):
    """Read migrated article records. None retains the local adapter before cutover."""
    global _documents, _documents_at, _documents_identity
    settings = config()
    if not settings or not settings.get('remote_documents', False):
        return None
    max_items = max(1, int(limit or 5000))
    req_limit = max(1, min(500, int(page_size or 500), max_items))
    identity = hashlib.sha256((settings['base_url'] + '\0' + settings['api_key']).encode()).hexdigest()
    with _lock:
        if _documents is not None and _documents_identity == identity and time.monotonic() - _documents_at < 15:
            if len(_documents) >= max_items:
                return _documents[:max_items]
            if max_items >= 500 and len(_documents) > 0 and getattr(_transport, 'docs_complete', False):
                return _documents
            if max_items >= 5000:
                return _documents
    output = []
    cursor = ''
    seen = set()
    from .finance_library import TYPES
    while len(output) < max_items:
        response, _ = cached_read('/v1/records?' + urlencode({'type': 'source_document', 'document_type': ','.join(TYPES), 'limit': req_limit, 'cursor': cursor}), timeout=60)
        for item in response.get('items', []):
            row = dict(item.get('payload', {}))
            if 'id' not in row:
                continue
            if not row.get('updated_at') and item.get('acquired_at'):
                row['updated_at'] = item.get('acquired_at')
            if not row.get('created_at'):
                row['created_at'] = row.get('captured_at') or item.get('acquired_at') or row.get('published_at')
            if 'metadata_json' not in row:
                row['metadata_json'] = json.dumps(row.pop('metadata', {}), ensure_ascii=False)
            output.append(row)
            if len(output) >= max_items:
                break
        cursor = response.get('next_cursor')
        if not cursor or len(output) >= max_items:
            break
        if cursor in seen:
            raise BackendError('数据后端分页游标重复')
        seen.add(cursor)
    with _lock:
        if _documents is None or _documents_identity != identity or len(output) >= len(_documents):
            _documents, _documents_at = output, time.monotonic()
            _documents_identity = identity
            _transport.docs_complete = not bool(cursor)
        return output


def invoke(task, messages, *, task_kind='llm', model=None, model_ids=None, media=None, max_output_tokens=None, reasoning_effort=None, thinking=None):
    payload = {'task': task, 'task_kind': task_kind, 'messages': messages}
    if model:
        payload['model'] = model
    if model_ids is not None:
        payload['model_ids'] = list(model_ids)
    if media:
        payload['media'] = media

    model_key = _infer_official_model_key(model, model_ids, task_kind)
    raw_eff = str(reasoning_effort or '').strip().lower()
    thinking_disabled = isinstance(thinking, dict) and str(thinking.get('type') or '').strip().lower() == 'disabled'

    if str(task_kind or 'llm').strip().lower() == 'llm':
        if raw_eff in ('off', 'disabled', 'none'):
            if model_key == 'deepseek-flash':
                payload['thinking'] = {'type': 'disabled'}
            else:
                payload['reasoning_effort'] = 'low'
        elif reasoning_effort is not None:
            if model_key in ('gemini-4-argon', 'gemini-4-carbon') and raw_eff in ('xhigh', 'max', 'enabled'):
                payload['reasoning_effort'] = 'high'
            else:
                payload['reasoning_effort'] = reasoning_effort
            if thinking is not None:
                payload['thinking'] = thinking
        elif thinking_disabled:
            payload['thinking'] = thinking
        else:
            payload['reasoning_effort'] = 'high' if model_key in ('gemini-4-argon', 'gemini-4-carbon') else 'max'
            if thinking is not None:
                payload['thinking'] = thinking
            elif model_key == 'deepseek-flash':
                payload['thinking'] = {'type': 'enabled'}
    else:
        if reasoning_effort is not None:
            payload['reasoning_effort'] = reasoning_effort
        if thinking is not None:
            payload['thinking'] = thinking

    # Apply official per-model x per-thinking-mode max_output_tokens ceiling, with automatic
    # gateway cap negotiation if a deployed gateway enforces a lower validator ceiling.
    official_tokens, hard_max, _ = _resolve_official_output_limit(
        model=model,
        model_ids=model_ids,
        task_kind=task_kind,
        reasoning_effort=payload.get('reasoning_effort'),
        thinking=payload.get('thinking'),
    )
    if max_output_tokens is None:
        desired_tokens = official_tokens
    else:
        desired_tokens = min(hard_max, max(official_tokens, int(max_output_tokens)))

    base_url_key = ''
    try:
        cfg = config()
        base_url_key = str(cfg.get('base_url') or '').rstrip('/')
    except BackendError:
        base_url_key = ''

    with _gateway_token_cap_lock:
        cached_cap = _gateway_token_cap_by_url.get(base_url_key) if base_url_key else None

    initial_tokens = min(desired_tokens, cached_cap) if cached_cap is not None else desired_tokens
    token_candidates: list[int | None] = [initial_tokens]
    for fallback_cap in (65536, 32768, 16384, 8192):
        if fallback_cap < initial_tokens and fallback_cap not in token_candidates:
            token_candidates.append(fallback_cap)
    token_candidates.append(None)

    stepped_down = False
    last_exc: BackendError | None = None
    for idx, cand_tokens in enumerate(token_candidates):
        attempt_payload = dict(payload)
        if cand_tokens is not None:
            attempt_payload['max_output_tokens'] = cand_tokens
        else:
            attempt_payload.pop('max_output_tokens', None)
        try:
            result = request('/v1/models/invoke', body=attempt_payload, timeout=610)
            if stepped_down and cand_tokens is not None and base_url_key:
                with _gateway_token_cap_lock:
                    _gateway_token_cap_by_url[base_url_key] = cand_tokens
            return result
        except BackendError as exc:
            last_exc = exc
            if exc.code == 'INVALID_TOKEN_LIMIT' and idx + 1 < len(token_candidates):
                stepped_down = True
                continue
            if stepped_down and cand_tokens is not None and base_url_key:
                with _gateway_token_cap_lock:
                    _gateway_token_cap_by_url[base_url_key] = cand_tokens
            if exc.code == 'MODEL_OUTPUT_TRUNCATED' and cand_tokens is not None:
                with _gateway_token_cap_lock:
                    negotiated_cap = _gateway_token_cap_by_url.get(base_url_key) if base_url_key else None
                upper_cap = min(hard_max, negotiated_cap) if negotiated_cap is not None else hard_max
                if cand_tokens < upper_cap:
                    retry_payload = dict(attempt_payload)
                    retry_payload['max_output_tokens'] = upper_cap
                    try:
                        return request('/v1/models/invoke', body=retry_payload, timeout=610)
                    except BackendError as retry_exc:
                        if retry_exc.code != 'INVALID_TOKEN_LIMIT':
                            raise
            raise
    if last_exc is not None:
        raise last_exc
    raise BackendError('模型中转请求失败')


def _local_config_model_catalog_fallback():
    try:
        settings = config()
    except BackendError:
        return None
    models_raw = settings.get('models') if isinstance(settings, dict) else None
    if not isinstance(models_raw, list) or not models_raw:
        return None
    items = [dict(m) for m in models_raw if isinstance(m, dict) and m.get('id') and m.get('model')]
    if not items:
        return None
    routes = settings.get('routes') if isinstance(settings.get('routes'), dict) else None
    if not routes:
        chat_ids = [
            m['id']
            for m in items
            if str(m.get('category') or 'llm').lower() in ('llm', 'vlm', 'chat')
        ] or [items[0]['id']]
        routes = {'chat': chat_ids}
    return {'models': items, 'routes': dict(routes), 'cached': True, 'local_fallback': True}


_model_catalog_lock = threading.RLock()
_model_catalog_mem: dict = {'key': None, 'ts': 0.0, 'data': None, 'inflight': False}


def _refresh_model_catalog_async(cache_key: tuple) -> None:
    if getattr(threading.Thread, '__module__', '') != 'threading':
        return
    with _model_catalog_lock:
        if _model_catalog_mem.get('inflight'):
            return
        _model_catalog_mem['inflight'] = True

    def _bg() -> None:
        try:
            res, _ = cached_read('/v1/models', timeout=4, quiet_health=True)
            if isinstance(res, dict):
                with _model_catalog_lock:
                    _model_catalog_mem['key'] = cache_key
                    _model_catalog_mem['ts'] = time.monotonic()
                    _model_catalog_mem['data'] = res
        except Exception:
            pass
        finally:
            with _model_catalog_lock:
                _model_catalog_mem['inflight'] = False

    threading.Thread(target=_bg, name='model-catalog-swr', daemon=True).start()


def model_catalog():
    is_real_request = (
        getattr(request, '__module__', '') == __name__
        and getattr(cached_read, '__module__', '') == __name__
        and getattr(config, '__module__', '') == __name__
        and getattr(threading.Thread, '__module__', '') == 'threading'
        and os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
    )
    if is_real_request:
        try:
            settings = config()
            ident = settings.get('base_url', '') + settings.get('api_key', '') + '/v1/models'
            cache_key = (str(DATA_LAKE), str(CONFIG_PATH), ident)
            now_m = time.monotonic()
            with _model_catalog_lock:
                if _model_catalog_mem['data'] is not None and _model_catalog_mem['key'] == cache_key:
                    if now_m - float(_model_catalog_mem['ts']) < 120.0:
                        return _model_catalog_mem['data']
                    _refresh_model_catalog_async(cache_key)
                    return _model_catalog_mem['data']
            file = DATA_LAKE / 'cache' / 'data_backend' / (hashlib.sha256(ident.encode()).hexdigest() + '.json')
            if file.is_file():
                snap = json.loads(file.read_text(encoding='utf-8'))
                res = snap.get('result') if isinstance(snap, dict) else None
                if isinstance(res, dict):
                    age = max(0.0, time.time() - file.stat().st_mtime)
                    with _model_catalog_lock:
                        _model_catalog_mem['key'] = cache_key
                        _model_catalog_mem['ts'] = now_m - age
                        _model_catalog_mem['data'] = res
                    if age >= 120.0:
                        _refresh_model_catalog_async(cache_key)
                    return res
            fallback = _local_config_model_catalog_fallback()
            if fallback is not None:
                with _model_catalog_lock:
                    _model_catalog_mem['key'] = cache_key
                    _model_catalog_mem['ts'] = now_m - 105.0
                    _model_catalog_mem['data'] = fallback
                _refresh_model_catalog_async(cache_key)
                return fallback
        except Exception:
            pass
    has_local_model_fallback = is_real_request and (_local_config_model_catalog_fallback() is not None)
    try:
        if has_local_model_fallback:
            result, _meta = cached_read('/v1/models', timeout=3, quiet_health=True)
        else:
            result, _meta = cached_read('/v1/models', timeout=3)
        if isinstance(result, dict):
            if is_real_request:
                try:
                    settings = config()
                    ident = settings.get('base_url', '') + settings.get('api_key', '') + '/v1/models'
                    with _model_catalog_lock:
                        _model_catalog_mem['key'] = (str(DATA_LAKE), str(CONFIG_PATH), ident)
                        _model_catalog_mem['ts'] = time.monotonic()
                        _model_catalog_mem['data'] = result
                except Exception:
                    pass
            return result
    except BackendError:
        fallback = _local_config_model_catalog_fallback()
        if fallback is not None:
            if is_real_request:
                try:
                    settings = config()
                    ident = settings.get('base_url', '') + settings.get('api_key', '') + '/v1/models'
                    with _model_catalog_lock:
                        _model_catalog_mem['key'] = (str(DATA_LAKE), str(CONFIG_PATH), ident)
                        _model_catalog_mem['ts'] = time.monotonic() - 105.0
                        _model_catalog_mem['data'] = fallback
                except Exception:
                    pass
            return fallback
        raise
    return request('/v1/models')


def model_preflight(model):
    return request('/v1/models/preflight', body={'model': model})


def article_projection(record_ids):
    return request('/v1/embeddings/project', body={'record_ids': record_ids, 'allow_partial': True}, timeout=610)


def embedding_status():
    return request('/v1/embeddings/status', timeout=15)


def embedding_search(query, record_ids=None, limit=60):
    body = {'query': str(query or '')[:500], 'limit': int(limit or 60)}
    if record_ids is not None:
        body['record_ids'] = list(record_ids)
    return request('/v1/embeddings/search', body=body, timeout=30)


def embedding_vectors(record_ids):
    return request('/v1/embeddings/vectors', body={'record_ids': list(record_ids)}, timeout=30)


def submit_operator(operator, inputs, idempotency_key):
    return request('/v1/operator-jobs', body={'operator': operator, 'input': inputs,
                   'idempotency_key': idempotency_key})


def operator_job(job_id):
    return request('/v1/operator-jobs/' + quote(str(job_id), safe=''))


def article_record(document_id):
    settings = config()
    if not settings or not settings.get('remote_documents', False):
        return None
    result = request('/v1/records/' + quote('source-document:' + str(int(document_id)), safe=''))
    envelope = result.get('item') or result
    row = dict(envelope.get('payload', {}))
    if not row:
        raise BackendError('数据后端没有这篇文章')
    if not row.get('updated_at') and envelope.get('acquired_at'):
        row['updated_at'] = envelope.get('acquired_at')
    if not row.get('created_at'):
        row['created_at'] = row.get('captured_at') or envelope.get('acquired_at') or row.get('published_at')
    row['metadata_json'] = json.dumps(row.pop('metadata', {}), ensure_ascii=False)
    return row


def artifact(document_id, name):
    import re
    if not re.fullmatch(r'article\.html|(?:charts/)?(?:figure|image|chart)-[0-9-]+\.(?:jpg|jpeg|png|webp)', name):
        raise BackendError('无效的文章附件')
    settings = config()
    if not settings or not settings.get('remote_documents', False):
        return None
    row = article_record(document_id)
    metadata = json.loads(row.get('metadata_json', '{}'))
    artifact_id = metadata.get('artifact_id', 'source-document-' + str(int(document_id)))
    if not re.fullmatch(r'source-document-[0-9]+(?:-(?:[a-f0-9]+|chart[0-9]{8}))?', artifact_id):
        raise BackendError('无效的文章附件编号')
    identity = hashlib.sha256((settings['base_url'] + settings['api_key']).encode()).hexdigest()[:20]
    folder = DATA_LAKE / 'cache' / 'data_backend' / 'artifacts' / identity / artifact_id
    path = folder / name
    try:
        _ensure_easytier_if_configured(settings)
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(settings['base_url'].rstrip('/') + '/v1/artifacts/' + artifact_id + '/' + name,
                headers=_headers(settings), timeout=(8, 30), allow_redirects=False, stream=True)
            if response.status_code != 200:
                raise BackendError('文章附件未取回')
            content = bytearray()
            for chunk in response.iter_content(65536):
                content.extend(chunk)
                if len(content) > 20_000_000:
                    raise BackendError('文章附件超过大小限制')
            path.parent.mkdir(parents=True, exist_ok=True)
            with _lock:
                temporary = path.with_suffix(path.suffix + '.tmp')
                temporary.write_bytes(content)
                temporary.replace(path)
            return path
    except (requests.RequestException, BackendError):
        if path.is_file():
            return path
        raise BackendError('无法读取远端文章附件，且本机没有缓存') from None


def domain_event_graphs(*, timeout=20):
    return request('/v1/domain/event-graphs', timeout=timeout)


def domain_event_graph(graph_id, *, timeout=30):
    return request('/v1/domain/event-graphs/' + quote(str(graph_id), safe=''), timeout=timeout)


def domain_save_event_graph(payload, *, timeout=30):
    return request('/v1/domain/event-graphs', body=payload, timeout=timeout)


def domain_event_simulations(*, graph_id=None, timeout=20):
    suffix = ('?' + urlencode({'graph_id': int(graph_id)})) if graph_id is not None else ''
    return request('/v1/domain/event-simulations' + suffix, timeout=timeout)


def domain_event_simulation(run_id, *, timeout=25):
    return request('/v1/domain/event-simulations/' + quote(str(run_id), safe=''), timeout=timeout)


def domain_save_event_simulation(payload, *, timeout=30):
    raise PermissionError('应用端禁止直接写入事件推演数据，请调用数据后端算子 /v1/domain/event-simulations/submit')


def domain_preview_event_simulation(payload: dict, *, timeout=30):
    if not isinstance(payload, dict):
        raise ValueError('事件推演预览参数格式无效')
    return request('/v1/domain/event-simulations/preview', body=dict(payload), timeout=timeout)


def domain_submit_event_simulation(payload: dict, *, timeout=60):
    if not isinstance(payload, dict):
        raise ValueError('事件推演提交参数格式无效')
    return request('/v1/domain/event-simulations/submit', body=dict(payload), timeout=timeout)


def domain_cancel_event_simulation(run_id: str, *, timeout=25):
    clean_id = str(run_id or '').strip()
    if not clean_id:
        raise ValueError('模拟任务编号不能为空')
    return request('/v1/domain/event-simulations/cancel', body={'id': clean_id}, timeout=timeout)


def domain_report_event_simulation(run_id: str, *, timeout=60):
    clean_id = str(run_id or '').strip()
    if not clean_id:
        raise ValueError('模拟任务编号不能为空')
    return request('/v1/domain/event-simulations/report', body={'id': clean_id}, timeout=timeout)


def domain_event_predictions(*, timeout=20):
    return request('/v1/domain/event-predictions', timeout=timeout)


def domain_save_event_prediction(payload, *, timeout=20):
    raise PermissionError('应用端禁止直接写入事件预测数据，请调用数据后端算子 /v1/domain/event-predictions/submit')


def domain_submit_event_prediction_pipeline(kind: str = 'network', *, timeout=45):
    return request('/v1/domain/event-predictions/submit', body={'kind': str(kind or 'network')}, timeout=timeout)


def domain_historical_cases(*, case_key=None, timeout=25):
    suffix = ('?' + urlencode({'case': str(case_key)})) if case_key else ''
    return request('/v1/domain/historical-cases' + suffix, timeout=timeout)


def domain_source_documents_index(*, limit=5000, since: str = '', stratified: bool = True, timeout=30):
    params: dict[str, object] = {'limit': max(1, int(limit or 5000))}
    clean_since = str(since or '').strip()
    if clean_since:
        params['since'] = clean_since
    if stratified is not None:
        params['stratified'] = '1' if stratified else '0'
    return request('/v1/domain/source-documents/index?' + urlencode(params), timeout=timeout)


def domain_etf_portfolio_research(*, experiment_id=None, run_id=None, timeout=30):
    params = {}
    if experiment_id is not None:
        params['experiment_id'] = int(experiment_id)
    if run_id is not None:
        params['run_id'] = int(run_id)
    suffix = ('?' + urlencode(params)) if params else ''
    try:
        return request('/v1/domain/etf-portfolio-research' + suffix, timeout=timeout)
    except BackendError as exc:
        if exc.code == 'HTTP_404':
            return request('/v1/domain/etf-lab' + suffix, timeout=timeout)
        raise


domain_etf_lab = domain_etf_portfolio_research


def domain_strategy_catalog(*, timeout=30):
    try:
        return request('/v1/domain/strategy-catalog', timeout=timeout)
    except BackendError as exc:
        if exc.code == 'HTTP_404':
            return request('/v1/domain/strategy-lab', timeout=timeout)
        raise


domain_strategy_lab = domain_strategy_catalog


def domain_market_fundamentals(kind='market_basics', *, symbols=None, timeout=45):
    raw_kind = str(kind or 'market_basics').strip()
    if raw_kind in ('', 'market_basics', 'bootstrap'):
        canonical_kind, legacy_kind = 'market_basics', 'bootstrap'
    elif raw_kind in ('backtest_history', 'backtest_audit'):
        canonical_kind, legacy_kind = 'backtest_history', 'backtest_audit'
    else:
        canonical_kind, legacy_kind = raw_kind, raw_kind

    sym_str = ''
    if symbols:
        sym_str = (
            ','.join(str(s).strip() for s in symbols if str(s).strip())
            if isinstance(symbols, (list, tuple, set))
            else str(symbols).strip()
        )

    canonical_params = {'kind': canonical_kind}
    legacy_params = {'kind': legacy_kind}
    if sym_str:
        canonical_params['symbols'] = sym_str
        legacy_params['symbols'] = sym_str

    try:
        return request('/v1/domain/market-fundamentals?' + urlencode(canonical_params), timeout=timeout)
    except BackendError as exc:
        if exc.code == 'HTTP_404':
            return request('/v1/domain/market-reference?' + urlencode(legacy_params), timeout=timeout)
        raise


domain_market_reference = domain_market_fundamentals


def account_overview(*, range_key='7d', model_filter='all', timeout=4.0):
    params = {'range': str(range_key or '7d'), 'model': str(model_filter or 'all')}
    return request('/v1/account/overview?' + urlencode(params), timeout=timeout)


def account_sync_usage(payload: dict, *, timeout=6.0):
    return request('/v1/account/usage', body=dict(payload), timeout=timeout)


def account_update_profile(payload: dict, *, timeout=6.0):
    return request('/v1/account/profile', body=dict(payload), timeout=timeout)


def account_tickets(*, timeout=4.0):
    return request('/v1/account/tickets', timeout=timeout)


def account_post_ticket(payload: dict, *, timeout=6.0):
    return request('/v1/account/tickets', body=dict(payload), timeout=timeout)


def account_pay_membership(months: int = 1, *, mac_address: str = '', timeout=12.0):
    primary_mac, all_macs = get_device_mac_addresses()
    chosen_mac = normalize_mac_address(mac_address) or primary_mac
    res = request(
        '/v1/account/membership/pay',
        body={'months': max(1, int(months or 1)), 'mac_address': chosen_mac, 'mac_addresses': all_macs},
        timeout=timeout,
    )
    clear_access_block()
    return res
