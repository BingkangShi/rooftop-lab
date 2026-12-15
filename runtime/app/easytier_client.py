"""Cross-platform EasyTier v2.6.4 user-space (--no-tun --use-smoltcp) P2P client manager.

Provides zero-registration, zero-admin/sudo encrypted P2P dual-port forwarding from
local loopback (`127.0.0.1:19770..19771` on Windows; `127.0.0.1:19772..19773` on macOS)
to the remote Data Backend virtual IP (`10.144.70.1:18770..18773`) via the active platform adapter.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit, urlunsplit
import zipfile

import requests

from . import db

def _resolve_easytier_bundle_root() -> Path:
    local_root = Path(__file__).resolve().parents[1]
    if (local_root / "dependencies" / "easytier" / "manifest.json").is_file():
        return local_root
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle and (Path(env_bundle) / "dependencies" / "easytier" / "manifest.json").is_file():
        return Path(env_bundle).resolve()
    return local_root


REPO_ROOT = _resolve_easytier_bundle_root()
DEPS_DIR = REPO_ROOT / "dependencies" / "easytier"
MANIFEST_PATH = DEPS_DIR / "manifest.json"
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "api_config.json"

DEFAULT_INSTANCE_NAME = "rooftop-client-p2p"
CLI_PROFILE_VERSION = "v4_platform_tuned_p2p_leaf"
DEFAULT_SERVER_VIP = "10.144.70.1"
WINDOWS_PORT_PAIRS: tuple[tuple[int, int], ...] = ((19770, 18770), (19771, 18771))
MACOS_PORT_PAIRS: tuple[tuple[int, int], ...] = ((19772, 18772), (19773, 18773))
ALL_STANDARD_LOCAL_PORTS: frozenset[int] = frozenset({19770, 19771, 19772, 19773})
ALL_STANDARD_REMOTE_PORTS: frozenset[int] = frozenset({18770, 18771, 18772, 18773})
LOCAL_TO_REMOTE_PORT_MAP: dict[int, int] = {
    lp: rp for lp, rp in (*WINDOWS_PORT_PAIRS, *MACOS_PORT_PAIRS)
}
REMOTE_TO_LOCAL_PORT_MAP: dict[int, int] = {
    rp: lp for lp, rp in (*WINDOWS_PORT_PAIRS, *MACOS_PORT_PAIRS)
}
DEFAULT_REMOTE_PORT = 18770
DEFAULT_LOCAL_PORT = 19770
DEFAULT_RPC_PORTAL = "127.0.0.1:15865"


def platform_gateway_port_pairs(sys_platform: str | None = None) -> tuple[tuple[int, int], ...]:
    """Return the 2 dedicated `(local_forward_port, remote_gateway_port)` pairs for the target OS."""
    plat = str(sys_platform if sys_platform is not None else sys.platform).strip().lower()
    return MACOS_PORT_PAIRS if plat == "darwin" else WINDOWS_PORT_PAIRS


def _resolve_port_forwards(
    et_cfg: dict | None,
    *,
    sys_platform: str | None = None,
    strict: bool = False,
) -> tuple[tuple[tuple[int, int], ...], int, int]:
    cfg_obj = et_cfg if isinstance(et_cfg, dict) else {}
    raw_remote = cfg_obj.get("remote_gateway_port")
    raw_local = cfg_obj.get("local_forward_port")
    try:
        remote_val = int(raw_remote) if raw_remote not in (None, "") else 0
        local_val = int(raw_local) if raw_local not in (None, "") else 0
    except (TypeError, ValueError):
        if strict:
            raise EasyTierClientError("EasyTier 端口号必须为整数") from None
        remote_val, local_val = 0, 0

    if strict:
        if (raw_remote not in (None, "", 0, "0") and not (1 <= remote_val <= 65535)) or (
            raw_local not in (None, "", 0, "0") and not (1 <= local_val <= 65535)
        ):
            raise EasyTierClientError("EasyTier 端口超出有效范围 (1-65535)")

    os_pairs = platform_gateway_port_pairs(sys_platform)
    is_custom = (
        (remote_val != 0 and remote_val not in ALL_STANDARD_REMOTE_PORTS)
        or (local_val != 0 and local_val not in ALL_STANDARD_LOCAL_PORTS)
    )
    if is_custom:
        resolved_local = local_val if 1 <= local_val <= 65535 else os_pairs[0][0]
        resolved_remote = remote_val if 1 <= remote_val <= 65535 else os_pairs[0][1]
        return ((resolved_local, resolved_remote),), resolved_local, resolved_remote

    primary_local, primary_remote = os_pairs[0]
    for lp, rp in os_pairs:
        if local_val == lp or remote_val == rp:
            primary_local, primary_remote = lp, rp
            break
    return os_pairs, primary_local, primary_remote
DEFAULT_BOOTSTRAP_PEERS = (
    "tcp://easytier.weiai.org.cn:11010",
    "tcp://et.sumnight.top:11010",
    "tcp://et1.fuis.top:11010",
    "udp://et1.fuis.top:11010",
)
STATIC_DOMESTIC_PEER_IPS = {
    "easytier.weiai.org.cn": "101.251.179.30",
    "et.sumnight.top": "49.234.35.206",
    "et1.fuis.top": "47.103.35.100",
    "et2.fuis.top": "47.103.35.100",
    "et3.fuis.top": "47.103.35.100",
}
TCP_ONLY_DOMESTIC_HOSTS = {
    "easytier.weiai.org.cn",
    "101.251.179.30",
    "et.sumnight.top",
    "49.234.35.206",
}
OVERSEAS_PROXY_HOSTS = ("225284.xyz", "38.147.105.194")


def _canonical_peer_endpoint_key(uri: str) -> str:
    parsed = urlsplit(uri)
    if not parsed.scheme or not parsed.hostname or not parsed.port:
        return uri.lower()
    host = parsed.hostname.lower()
    canonical_host = STATIC_DOMESTIC_PEER_IPS.get(host, host)
    return f"{parsed.scheme.lower()}://{canonical_host}:{parsed.port}"


def _filter_domestic_direct_peers(peers: list[str] | tuple[str, ...]) -> list[str]:
    """Ensure only domestic China Mainland direct peers are used, stripping overseas nodes and unreachable UDP-on-TCP-only relays."""
    cleaned: list[str] = []
    seen_endpoints: set[str] = set()
    for p in peers or ():
        s = str(p or "").strip()
        if not s or any(ov in s.lower() for ov in OVERSEAS_PROXY_HOSTS):
            continue
        parsed = urlsplit(s)
        if parsed.scheme and parsed.hostname and parsed.port:
            scheme = parsed.scheme.lower()
            raw_host = parsed.hostname.lower()
            chost = STATIC_DOMESTIC_PEER_IPS.get(raw_host, raw_host)
            if scheme == "udp" and (raw_host in TCP_ONLY_DOMESTIC_HOSTS or chost in TCP_ONLY_DOMESTIC_HOSTS):
                continue
        ep_key = _canonical_peer_endpoint_key(s)
        if ep_key not in seen_endpoints:
            seen_endpoints.add(ep_key)
            cleaned.append(s)
    return cleaned or list(DEFAULT_BOOTSTRAP_PEERS)


def _merge_domestic_bootstrap_peers(peers: list[str] | tuple[str, ...] | None) -> list[str]:
    """Merge configured peers with the built-in multi-relay domestic pool so legacy single-node configs auto-heal."""
    combined = [*(peers or ()), *DEFAULT_BOOTSTRAP_PEERS]
    return _filter_domestic_direct_peers(combined)
DOH_ENDPOINTS = (
    "https://223.5.5.5/resolve",
    "https://1.12.12.12/resolve",
)
FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
MIN_ARCHIVE_BYTES = 100_000

_tunnel_lock = threading.Lock()
_heal_lock = threading.Lock()
_heal_state: dict[str, object] = {"last_ts": 0.0, "running": False}
_probe_cache_lock = threading.Lock()
_probe_cache: dict[str, object] = {"key": None, "ts": 0.0}


class EasyTierClientError(RuntimeError):
    """Raised when EasyTier binary verification, config validation, or startup fails."""


def _runtime_dir() -> Path:
    return db.DATA_LAKE / "runtime" / "easytier"


def _log_path() -> Path:
    return db.DATA_LAKE / "logs" / "easytier-client.log"


def _state_path() -> Path:
    return _runtime_dir() / "client_tunnel_state.json"


def _is_placeholder(value: object) -> bool:
    if not isinstance(value, str):
        return True
    cleaned = value.strip()
    return (
        not cleaned
        or cleaned.startswith("YOUR_")
        or cleaned.startswith("<")
        or "\r" in cleaned
        or "\n" in cleaned
    )


def detect_platform_key(machine: str | None = None) -> str:
    """Map current platform CPU architecture to the bundled EasyTier manifest key."""
    from . import platform_adapter
    try:
        return platform_adapter.detect_easytier_platform_key(machine=machine)
    except (ValueError, NotImplementedError) as exc:
        raise EasyTierClientError(str(exc)) from None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract_zip(archive_path: Path, target_dir: Path) -> None:
    resolved_root = target_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            dest = (resolved_root / member.filename).resolve()
            try:
                dest.relative_to(resolved_root)
            except ValueError:
                raise EasyTierClientError(f"EasyTier 压缩包包含越界路径: {member.filename}") from None
        zf.extractall(resolved_root)


def _download_verified_easytier_archive(
    archive_name: str,
    dest_path: Path,
    *,
    version: str,
    expected_size: int,
    expected_sha256: str,
    release_base_url: str = "",
) -> Path:
    """Download official EasyTier release archive on demand (for lightweight npm/.tgz plugin installs) and verify SHA-256."""
    base = (release_base_url or f"https://github.com/EasyTier/EasyTier/releases/download/v{version}").rstrip("/")
    primary_url = f"{base}/{archive_name}"
    candidate_urls = [
        primary_url,
        f"https://ghfast.top/{primary_url}",
    ]
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(".zip.part")
    last_err = ""

    for url in candidate_urls:
        try:
            digest = hashlib.sha256()
            written = 0
            with requests.get(url, stream=True, timeout=(8, 90)) as resp:
                resp.raise_for_status()
                with tmp_path.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=512 * 1024):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        digest.update(chunk)
                        written += len(chunk)
            if expected_size and written != expected_size:
                raise EasyTierClientError(f"下载大小不匹配 (实际 {written}, 期望 {expected_size})")
            actual_hash = digest.hexdigest().lower()
            if expected_sha256 and actual_hash != expected_sha256:
                raise EasyTierClientError("下载包 SHA-256 校验未通过")
            tmp_path.replace(dest_path)
            return dest_path
        except Exception as exc:
            last_err = f"{url}: {exc}"
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            continue

    raise EasyTierClientError(
        f"未找到内置 EasyTier 安装包 ({archive_name})，且自动按需下载失败 ({last_err})。"
    )


def ensure_easytier_extracted(
    platform_key: str | None = None,
    *,
    manifest_path: Path | None = None,
    extract_dir: Path | None = None,
    sys_platform: str | None = None,
    machine: str | None = None,
) -> dict:
    """Verify bundled or on-demand downloaded EasyTier v2.6.4 archive SHA-256 and extract into runtime/easytier/."""
    key = platform_key or detect_platform_key(machine=machine)
    mpath = manifest_path or MANIFEST_PATH
    if not mpath.is_file():
        raise EasyTierClientError(f"未找到 EasyTier 清单文件: {mpath}")

    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise EasyTierClientError(f"无法解析 EasyTier 清单文件: {exc}") from None

    spec = (manifest.get("platforms") or {}).get(key)
    if not isinstance(spec, dict):
        raise EasyTierClientError(f"EasyTier 清单未定义平台项: {key}")

    archive_name = str(spec["archive"])
    expected_size = int(spec.get("size") or 0)
    expected_sha256 = str(spec.get("sha256") or "").strip().lower()
    version = str(manifest.get("version") or "2.6.4")
    target_dir = extract_dir or _runtime_dir()

    archive_path = mpath.parent / archive_name
    cached_download = target_dir / "downloads" / archive_name
    allow_auto_download = manifest_path is None and os.environ.get("ROOFTOP_DISABLE_EASYTIER_DOWNLOAD") != "1"

    if (not archive_path.is_file() or archive_path.stat().st_size < MIN_ARCHIVE_BYTES) and cached_download.is_file():
        archive_path = cached_download

    if (not archive_path.is_file() or archive_path.stat().st_size < MIN_ARCHIVE_BYTES) and allow_auto_download:
        archive_path = _download_verified_easytier_archive(
            archive_name,
            cached_download,
            version=version,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
            release_base_url=str(manifest.get("release_base_url") or ""),
        )

    if not archive_path.is_file():
        raise EasyTierClientError(
            f"未找到内置 EasyTier 安装包 ({archive_path.name})，请在仓库根目录执行 `git lfs pull`。"
        )

    actual_size = archive_path.stat().st_size
    if actual_size < MIN_ARCHIVE_BYTES:
        raise EasyTierClientError(
            f"EasyTier 安装包 ({archive_path.name}) 大小仅为 {actual_size} 字节 (<100KB)，"
            "疑似未拉取 Git LFS 二进制对象，请在仓库根目录运行: git lfs pull"
        )

    if expected_size and actual_size != expected_size:
        raise EasyTierClientError(
            f"EasyTier 安装包大小不匹配 ({archive_path.name}: 实际 {actual_size}, 期望 {expected_size})，"
            "请执行 `git lfs pull` 重新同步。"
        )

    core_path = (target_dir / str(spec["core_entry"])).resolve()
    cli_path = (target_dir / str(spec["cli_entry"])).resolve()
    marker_path = target_dir / f".verified-{version}-{key}.json"

    already_verified = False
    if marker_path.is_file() and core_path.is_file() and cli_path.is_file():
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            if (
                marker.get("sha256") == expected_sha256
                and marker.get("size") == actual_size
                and marker.get("archive") == archive_path.name
            ):
                already_verified = True
        except (OSError, ValueError):
            already_verified = False

    if not already_verified:
        actual_sha256 = _sha256_file(archive_path).lower()
        if expected_sha256 and actual_sha256 != expected_sha256:
            raise EasyTierClientError(
                f"EasyTier 安装包 SHA-256 校验失败 ({archive_path.name})，请执行 `git lfs pull` 后重试。"
            )
        target_dir.mkdir(parents=True, exist_ok=True)
        _safe_extract_zip(archive_path, target_dir)
        if not core_path.is_file() or not cli_path.is_file():
            raise EasyTierClientError(f"EasyTier 解压后缺少核心组件: {core_path.name}")
        marker_path.write_text(
            json.dumps(
                {
                    "version": version,
                    "platform": key,
                    "archive": archive_path.name,
                    "size": actual_size,
                    "sha256": actual_sha256,
                    "extracted_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    from . import platform_adapter
    try:
        platform_adapter.prepare_easytier_binaries(core_path, cli_path, target_dir)
    except NotImplementedError:
        pass

    return {
        "version": version,
        "platform": key,
        "extract_dir": target_dir,
        "core_path": core_path,
        "cli_path": cli_path,
    }


def _is_valid_public_ipv4(text: str) -> bool:
    try:
        addr = ipaddress.IPv4Address(str(text).strip())
    except ValueError:
        return False
    if (
        addr in FAKE_IP_NETWORK
        or addr.is_loopback
        or addr.is_unspecified
        or addr.is_multicast
        or addr.is_link_local
    ):
        return False
    return True


def _resolve_host_doh(host: str, *, timeout: float = 2.5, session: requests.Session | None = None) -> str | None:
    try:
        ip = ipaddress.ip_address(host)
        if isinstance(ip, ipaddress.IPv4Address) and ip in FAKE_IP_NETWORK:
            return None
        return str(ip)
    except ValueError:
        pass

    own_session = session is None
    http = session or requests.Session()
    if own_session:
        http.trust_env = False

    try:
        for endpoint in DOH_ENDPOINTS:
            try:
                resp = http.get(
                    endpoint,
                    params={"name": host, "type": "A"},
                    headers={"Accept": "application/dns-json"},
                    timeout=timeout,
                    allow_redirects=False,
                )
                if not resp.ok:
                    continue
                payload = resp.json()
                answers = payload.get("Answer") or []
                if not isinstance(answers, list):
                    continue
                for ans in answers:
                    if not isinstance(ans, dict):
                        continue
                    if int(ans.get("type") or 0) != 1:
                        continue
                    candidate = str(ans.get("data") or "").strip()
                    if _is_valid_public_ipv4(candidate):
                        return candidate
            except (requests.RequestException, ValueError, TypeError):
                continue
    finally:
        if own_session:
            http.close()

    return STATIC_DOMESTIC_PEER_IPS.get(host.strip().lower())


def resolve_peer_uris_doh(
    peers: list[str] | tuple[str, ...],
    *,
    timeout: float = 2.5,
    session: requests.Session | None = None,
) -> list[str]:
    """Resolve peer URI hostnames via AliDNS/DNSPod DoH to bypass Clash Fake-IP (198.18.0.0/15)."""
    resolved_cache: dict[str, str | None] = {}
    output: list[str] = []
    seen: set[str] = set()

    own_session = session is None
    http = session or requests.Session()
    if own_session:
        http.trust_env = False

    try:
        for raw_uri in peers or ():
            if not isinstance(raw_uri, str) or not raw_uri.strip():
                continue
            uri = raw_uri.strip()
            parsed = urlsplit(uri)
            host = parsed.hostname
            port = parsed.port
            if not parsed.scheme or not host or not port:
                if uri not in seen:
                    seen.add(uri)
                    output.append(uri)
                continue

            key = host.lower()
            if key not in resolved_cache:
                resolved_cache[key] = _resolve_host_doh(host, timeout=timeout, session=http)

            resolved_ip = resolved_cache[key]
            if resolved_ip:
                netloc = f"[{resolved_ip}]:{port}" if ":" in resolved_ip else f"{resolved_ip}:{port}"
                rebuilt = urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
            else:
                rebuilt = uri

            if rebuilt not in seen:
                seen.add(rebuilt)
                output.append(rebuilt)
    finally:
        if own_session:
            http.close()

    return output


def normalize_client_settings(et_cfg: dict, *, sys_platform: str | None = None) -> dict:
    if not isinstance(et_cfg, dict):
        raise EasyTierClientError("easytier 配置格式必须为 JSON 对象")

    net_name = str(et_cfg.get("network_name") or "").strip()
    net_secret = str(et_cfg.get("network_secret") or "").strip()
    if _is_placeholder(net_name) or _is_placeholder(net_secret):
        raise EasyTierClientError(
            "EasyTier 配置缺少有效的 network_name 或 network_secret（请替换占位符后重试）"
        )

    server_vip = str(et_cfg.get("server_virtual_ip") or DEFAULT_SERVER_VIP).strip()
    try:
        vip_obj = ipaddress.IPv4Address(server_vip)
    except ValueError:
        raise EasyTierClientError(f"无效的 server_virtual_ip: {server_vip}") from None

    pairs, local_port, remote_port = _resolve_port_forwards(
        et_cfg, sys_platform=sys_platform, strict=True
    )
    port_forwards = [{"local_port": lp, "remote_port": rp} for lp, rp in pairs]

    rpc_portal = str(et_cfg.get("rpc_portal") or DEFAULT_RPC_PORTAL).strip()
    if not rpc_portal or "\r" in rpc_portal or "\n" in rpc_portal:
        raise EasyTierClientError("无效的 rpc_portal 配置")

    raw_peers = et_cfg.get("bootstrap_peers")
    if isinstance(raw_peers, list) and raw_peers:
        peers = _merge_domestic_bootstrap_peers([str(item).strip() for item in raw_peers if isinstance(item, str) and item.strip()])
    else:
        peers = list(DEFAULT_BOOTSTRAP_PEERS)

    if not peers:
        peers = list(DEFAULT_BOOTSTRAP_PEERS)

    return {
        "network_name": net_name,
        "network_secret": net_secret,
        "server_virtual_ip": str(vip_obj),
        "remote_gateway_port": remote_port,
        "local_forward_port": local_port,
        "port_forwards": port_forwards,
        "rpc_portal": rpc_portal,
        "bootstrap_peers": peers,
    }


def build_client_cli_args(
    et_cfg: dict,
    *,
    resolved_peers: list[str] | None = None,
    sys_platform: str | None = None,
) -> list[str]:
    """Construct user-space (--no-tun --use-smoltcp) EasyTier CLI arguments (never --private-mode)."""
    cfg = normalize_client_settings(et_cfg, sys_platform=sys_platform)
    peers = _filter_domestic_direct_peers(resolved_peers if resolved_peers is not None else cfg["bootstrap_peers"])
    peer_flags: list[str] = []
    for peer_uri in peers:
        cleaned = str(peer_uri).strip()
        if cleaned:
            peer_flags.extend(["--peers", cleaned])

    port_forward_flags: list[str] = []
    for pf in cfg["port_forwards"]:
        port_forward_flags.extend(
            [
                "--port-forward",
                f"tcp://127.0.0.1:{pf['local_port']}/{cfg['server_virtual_ip']}:{pf['remote_port']}",
            ]
        )

    raw_host = "".join(ch for ch in (socket.gethostname() or "client") if ch.isalnum() or ch in ("-", "_", "."))[:36] or "client"
    client_hostname = f"rt-client-{raw_host}"
    plat = str(sys_platform if sys_platform is not None else sys.platform).strip().lower()
    is_macos = plat == "darwin"

    # Note: EasyTier v2.6.4 on macOS aarch64 triggers a tokio worker panic in
    # `kcp-sys/src/endpoint.rs:670` under `--enable-kcp-proxy`, wedging smoltcp
    # TCP port-forwarding (`connect` succeeds, HTTP hangs with 0 bytes). Use TCP
    # transport + `--latency-first` without KCP proxy on macOS; keep KCP proxy on Windows.
    transport_flags = (
        ["--latency-first", "--default-protocol", "tcp"]
        if is_macos
        else ["--default-protocol", "udp", "--enable-kcp-proxy"]
    )

    return [
        "--instance-name",
        DEFAULT_INSTANCE_NAME,
        "--hostname",
        client_hostname,
        "--network-name",
        cfg["network_name"],
        "--network-secret",
        cfg["network_secret"],
        "--dhcp",
        "--no-tun",
        "--use-smoltcp",
        "--multi-thread",
        *transport_flags,
        "--relay-network-whitelist",
        "",
        "--disable-relay-kcp",
        "--disable-relay-quic",
        "--tcp-whitelist",
        "0",
        "--udp-whitelist",
        "0",
        "--compression",
        "none",
        "--listeners",
        "tcp://0.0.0.0:0",
        "udp://0.0.0.0:0",
        "tcp://[::]:0",
        "udp://[::]:0",
        *port_forward_flags,
        "--rpc-portal",
        cfg["rpc_portal"],
        *peer_flags,
    ]


def is_port_listening(port: int, host: str = "127.0.0.1", timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def invalidate_port_probe_cache() -> None:
    with _probe_cache_lock:
        _probe_cache["key"] = None
        _probe_cache["ts"] = 0.0


def _all_ports_listening_cached(local_ports: list[int], *, timeout: float = 0.3, ttl: float = 5.0) -> bool:
    """Avoid spamming EasyTier --use-smoltcp port-forwarders with raw TCP connect/close probes."""
    use_cache = (
        ttl > 0.0
        and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
        and not ("unittest" in sys.modules and os.environ.get("ARGUS_DESKTOP_RUNTIME") != "1")
        and getattr(is_port_listening, "__module__", "") == __name__
    )
    cache_key = (tuple(local_ports), str(_state_path()))
    if use_cache:
        now_m = time.monotonic()
        with _probe_cache_lock:
            if _probe_cache["key"] == cache_key and (now_m - float(_probe_cache["ts"] or 0.0)) < ttl:
                return True
    ok = all(is_port_listening(lp, timeout=timeout) for lp in local_ports)
    if use_cache:
        with _probe_cache_lock:
            if ok:
                _probe_cache["key"] = cache_key
                _probe_cache["ts"] = time.monotonic()
            elif _probe_cache["key"] == cache_key:
                _probe_cache["key"] = None
                _probe_cache["ts"] = 0.0
    return ok


def _write_state(payload: dict) -> None:
    state_file = _state_path()
    state_file.parent.mkdir(parents=True, exist_ok=True)
    safe_payload = {k: v for k, v in payload.items() if k not in ("network_secret", "api_key", "llm_api_key")}
    tmp = state_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(safe_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(state_file)


def _read_state() -> dict:
    state_file = _state_path()
    if not state_file.is_file():
        return {}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _needs_cli_profile_upgrade(state: dict | None = None) -> bool:
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    st = state if isinstance(state, dict) else _read_state()
    pid = st.get("pid")
    return (
        isinstance(pid, int)
        and not isinstance(pid, bool)
        and pid > 0
        and st.get("cli_profile") != CLI_PROFILE_VERSION
    )


def ensure_client_tunnel(
    et_cfg: dict,
    wait_seconds: float = 6.0,
    *,
    sys_platform: str | None = None,
) -> dict:
    """Ensure all EasyTier local port-forward listeners are up (fast <1ms check when already listening)."""
    pre_pairs, pre_local, pre_remote = _resolve_port_forwards(
        et_cfg, sys_platform=sys_platform, strict=False
    )
    pre_local_ports = [lp for lp, _ in pre_pairs]
    pre_remote_ports = [rp for _, rp in pre_pairs]

    if _all_ports_listening_cached(pre_local_ports, timeout=0.3) and not _needs_cli_profile_upgrade():
        return {
            "running": True,
            "local_forward_port": pre_local,
            "local_forward_ports": pre_local_ports,
            "remote_gateway_port": pre_remote,
            "remote_gateway_ports": pre_remote_ports,
            "started": False,
        }

    if (
        os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1"
        and getattr(subprocess.Popen, "__module__", "") == "subprocess"
    ) or (
        "unittest" in sys.modules
        and os.environ.get("ARGUS_DESKTOP_RUNTIME") != "1"
        and getattr(subprocess.Popen, "__module__", "") == "subprocess"
    ):
        return {
            "running": any(is_port_listening(lp, timeout=0.15) for lp in pre_local_ports),
            "local_forward_port": pre_local,
            "local_forward_ports": pre_local_ports,
            "remote_gateway_port": pre_remote,
            "remote_gateway_ports": pre_remote_ports,
            "started": False,
        }

    with _tunnel_lock:
        if all(is_port_listening(lp, timeout=0.3) for lp in pre_local_ports) and not _needs_cli_profile_upgrade():
            return {
                "running": True,
                "local_forward_port": pre_local,
                "local_forward_ports": pre_local_ports,
                "remote_gateway_port": pre_remote,
                "remote_gateway_ports": pre_remote_ports,
                "started": False,
            }

        cfg = normalize_client_settings(et_cfg, sys_platform=sys_platform)
        local_port = cfg["local_forward_port"]
        local_ports = [int(pf["local_port"]) for pf in cfg["port_forwards"]]
        remote_ports = [int(pf["remote_port"]) for pf in cfg["port_forwards"]]
        extracted = ensure_easytier_extracted()
        core_path = Path(extracted["core_path"])
        resolved_peers = resolve_peer_uris_doh(cfg["bootstrap_peers"], timeout=2.5)
        cli_args = build_client_cli_args(
            cfg, resolved_peers=resolved_peers, sys_platform=sys_platform
        )

        log_file = _log_path()
        log_file.parent.mkdir(parents=True, exist_ok=True)

        clean_env = dict(os.environ)
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            clean_env.pop(k, None)
        clean_env["NO_PROXY"] = "*"
        clean_env["no_proxy"] = "*"

        popen_kwargs: dict = {
            "cwd": str(core_path.parent),
            "env": clean_env,
            "stdin": subprocess.DEVNULL,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        from . import platform_adapter
        # Clean up any ghost or single-port pre-upgrade easytier-core process before spawning
        try:
            old_state = _read_state()
            old_pid = old_state.get("pid") if isinstance(old_state.get("pid"), int) else 0
            terminated = platform_adapter.terminate_easytier_pid(old_pid, DEFAULT_INSTANCE_NAME)
            if terminated:
                for _ in range(10):
                    if not any(is_port_listening(lp, timeout=0.15) for lp in local_ports):
                        break
                    time.sleep(0.1)
        except Exception:
            pass
        popen_kwargs.update(platform_adapter.popen_background_kwargs(detached=True))

        log_handle = log_file.open("ab")
        try:
            proc = subprocess.Popen(
                [str(core_path), *cli_args],
                stdout=log_handle,
                **popen_kwargs,
            )
        finally:
            log_handle.close()

        _write_state(
            {
                "pid": proc.pid,
                "cli_profile": CLI_PROFILE_VERSION,
                "instance_name": DEFAULT_INSTANCE_NAME,
                "network_name": cfg["network_name"],
                "local_forward_port": local_port,
                "local_forward_ports": local_ports,
                "server_virtual_ip": cfg["server_virtual_ip"],
                "remote_gateway_port": cfg["remote_gateway_port"],
                "remote_gateway_ports": remote_ports,
                "rpc_portal": cfg["rpc_portal"],
                "platform": extracted["platform"],
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        _heal_state["last_ts"] = time.monotonic()

        deadline = time.monotonic() + max(0.2, float(wait_seconds))
        listening = False
        while time.monotonic() < deadline:
            if all(is_port_listening(lp, timeout=0.25) for lp in local_ports):
                listening = True
                break
            if proc.poll() is not None:
                break
            time.sleep(0.15)

        if not listening and all(is_port_listening(lp, timeout=0.25) for lp in local_ports):
            listening = True

        # Wait for the newly spawned EasyTier tunnel to finish its ~2.5s DHCP & route handshake
        # before the caller sends its first HTTP request through 127.0.0.1:local_port.
        if listening and wait_seconds >= 2.0 and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
            route_deadline = max(deadline, time.monotonic() + 3.5)
            with requests.Session() as probe:
                probe.trust_env = False
                while time.monotonic() < route_deadline:
                    if proc.poll() is not None:
                        break
                    try:
                        resp = probe.get(
                            f"http://127.0.0.1:{local_port}/v1/health",
                            timeout=(1.2, 1.8),
                            allow_redirects=False,
                        )
                        if resp.status_code in (200, 401, 403, 421, 503):
                            break
                    except Exception:
                        pass
                    time.sleep(0.35)

        result = {
            "running": listening,
            "local_forward_port": local_port,
            "local_forward_ports": local_ports,
            "server_virtual_ip": cfg["server_virtual_ip"],
            "remote_gateway_port": cfg["remote_gateway_port"],
            "remote_gateway_ports": remote_ports,
            "started": True,
            "pid": proc.pid,
            "log_path": str(log_file),
        }
        if not listening:
            ports_str = ", ".join(f"127.0.0.1:{lp}" for lp in local_ports)
            result["error"] = f"EasyTier 客户端进程已启动但本地转发端口 ({ports_str}) 尚未全部就绪，请检查日志: {log_file}"
        return result


def _terminate_pid(pid: int) -> bool:
    from . import platform_adapter
    return platform_adapter.terminate_easytier_pid(pid, DEFAULT_INSTANCE_NAME)


def stop_client_tunnel(et_cfg: dict | None = None, *, sys_platform: str | None = None) -> dict:
    """Stop the background EasyTier client tunnel process safely."""
    from . import platform_adapter
    invalidate_port_probe_cache()
    state = _read_state()
    pairs, local_port, _ = _resolve_port_forwards(
        et_cfg or state, sys_platform=sys_platform, strict=False
    )
    local_ports = [lp for lp, _ in pairs]
    pid = state.get("pid")
    any_listening = any(is_port_listening(lp, timeout=0.25) for lp in local_ports)
    stopped = platform_adapter.terminate_easytier_pid(
        pid if isinstance(pid, int) else 0,
        DEFAULT_INSTANCE_NAME if any_listening else "",
    )
    for _ in range(20):
        if not any(is_port_listening(lp, timeout=0.2) for lp in local_ports):
            break
        time.sleep(0.15)
    try:
        _state_path().unlink(missing_ok=True)
    except OSError:
        pass
    still_running = any(is_port_listening(lp, timeout=0.2) for lp in local_ports)
    return {
        "stopped": stopped,
        "running": still_running,
        "local_forward_port": local_port,
        "local_forward_ports": local_ports,
    }


def heal_client_tunnel_async(et_cfg: dict | None = None, *, cooldown_seconds: float = 45.0) -> bool:
    """Recycle a wedged user-space EasyTier tunnel in the background with cooldown protection."""
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    if not isinstance(et_cfg, dict) or not et_cfg.get("enabled"):
        return False
    now_m = time.monotonic()
    with _heal_lock:
        last_ts = float(_heal_state.get("last_ts") or 0.0)
        if bool(_heal_state.get("running")) or (last_ts > 0.0 and now_m - last_ts < cooldown_seconds):
            return False
        _heal_state["running"] = True
        _heal_state["last_ts"] = now_m

    cfg_snapshot = dict(et_cfg)

    def _heal_worker() -> None:
        try:
            pairs, local_port, _ = _resolve_port_forwards(cfg_snapshot, strict=False)
            local_ports = [lp for lp, _ in pairs]
            if all(is_port_listening(lp, timeout=0.25) for lp in local_ports) and not _needs_cli_profile_upgrade():
                with requests.Session() as probe:
                    probe.trust_env = False
                    for lp in local_ports:
                        try:
                            resp = probe.get(
                                f"http://127.0.0.1:{lp}/v1/health",
                                timeout=(3.0, 5.0),
                                allow_redirects=False,
                            )
                            if resp.status_code in (200, 401, 403, 421, 503):
                                return
                        except Exception:
                            continue
            stop_client_tunnel(cfg_snapshot)
            ensure_client_tunnel(cfg_snapshot, wait_seconds=5.0)
        except Exception:
            pass
        finally:
            with _heal_lock:
                _heal_state["running"] = False

    threading.Thread(
        target=_heal_worker,
        name=f"{DEFAULT_INSTANCE_NAME}-selfheal",
        daemon=True,
    ).start()
    return True


def status(et_cfg: dict | None = None, *, sys_platform: str | None = None) -> dict:
    """Return sanitized EasyTier client tunnel status (never exposes secrets)."""
    state = _read_state()
    enabled_flag = bool(isinstance(et_cfg, dict) and et_cfg.get("enabled"))
    pairs, local_port, remote_port = _resolve_port_forwards(
        et_cfg or state, sys_platform=sys_platform, strict=False
    )
    local_ports = [lp for lp, _ in pairs]
    remote_ports = [rp for _, rp in pairs]

    server_vip = str(
        (et_cfg or {}).get("server_virtual_ip")
        or state.get("server_virtual_ip")
        or DEFAULT_SERVER_VIP
    )
    rpc_portal = str(
        (et_cfg or {}).get("rpc_portal")
        or state.get("rpc_portal")
        or DEFAULT_RPC_PORTAL
    )
    try:
        plat = detect_platform_key()
    except EasyTierClientError:
        from . import platform_adapter as _pa; plat = f"{_pa.PLATFORM_ID}-{platform.machine()}"

    running = _all_ports_listening_cached(local_ports, timeout=0.25)
    return {
        "enabled": enabled_flag,
        "running": running,
        "mode": "no-tun-smoltcp",
        "platform": plat,
        "local_forward_port": local_port,
        "local_forward_ports": local_ports,
        "server_virtual_ip": server_vip,
        "remote_gateway_port": remote_port,
        "remote_gateway_ports": remote_ports,
        "rpc_portal": rpc_portal,
        "pid": state.get("pid") if running else None,
        "log_path": str(_log_path()),
    }


def _load_et_cfg_from_disk(config_path: Path | None = None) -> dict:
    path = config_path or Path(os.environ.get("ROOFTOP_API_CONFIG", str(DEFAULT_CONFIG_PATH)))
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    et = raw.get("easytier") if isinstance(raw, dict) else None
    return et if isinstance(et, dict) else {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RoofTop Lab应用端 EasyTier P2P 加密隧道管理器")
    parser.add_argument("action", choices=("start", "stop", "status", "extract"))
    parser.add_argument("--config", default=None, help="指定 api_config.json 路径")
    parser.add_argument("--wait", type=float, default=6.0, help="启动等待秒数")
    parser.add_argument("--json", action="store_true", help="输出纯 JSON")
    args = parser.parse_args(argv)

    cfg_path = Path(args.config) if args.config else None
    et_cfg = _load_et_cfg_from_disk(cfg_path)

    try:
        if args.action == "extract":
            res = ensure_easytier_extracted()
            payload = {
                "ok": True,
                "version": res["version"],
                "platform": res["platform"],
                "core_path": str(res["core_path"]),
                "cli_path": str(res["cli_path"]),
            }
        elif args.action == "status":
            payload = status(et_cfg)
        elif args.action == "stop":
            payload = stop_client_tunnel(et_cfg)
        else:
            if not et_cfg or not et_cfg.get("enabled"):
                payload = {
                    "running": False,
                    "enabled": False,
                    "skipped": True,
                    "message": "当前 config/api_config.json 未启用 easytier.enabled，无需启动 P2P 隧道。",
                }
            else:
                payload = ensure_client_tunnel(et_cfg, wait_seconds=args.wait)
    except EasyTierClientError as exc:
        if args.json:
            print(json.dumps({"ok": False, "running": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[easytier] ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.action == "start" and et_cfg.get("enabled") and not payload.get("running"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
