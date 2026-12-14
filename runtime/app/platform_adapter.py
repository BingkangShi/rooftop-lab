# -*- coding: utf-8 -*-
"""Cross-platform (Windows + macOS / POSIX) platform adapter for RoofTop Lab.

Provides OS-specific primitives for file locking, secret storage, background
process management, EasyTier binary lifecycle, and user data directories across
both Windows (Win32 / DPAPI / msvcrt) and macOS / Linux (POSIX / fcntl / signal).
"""
from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
import platform
import secrets
import signal
import subprocess
import sys
from typing import IO

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
PLATFORM_ID = "windows" if IS_WINDOWS else ("macos" if IS_MACOS else "posix")

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes
    import msvcrt

    _CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    _DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
else:
    import fcntl  # type: ignore[import-not-found]
    _CREATE_NO_WINDOW = 0
    _DETACHED_PROCESS = 0


def _dir_is_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_probe_{os.getpid()}"
        probe.write_bytes(b"1")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def user_data_dir(app_slug: str) -> Path:
    explicit = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
    if explicit:
        return Path(explicit).resolve()
    if IS_WINDOWS:
        if getattr(sys, "frozen", False):
            install_dir = Path(sys.executable).resolve().parent
            cand = install_dir / "user_data"
            if _dir_is_writable(cand):
                return cand
        else:
            repo_root = Path(__file__).resolve().parents[1]
            sibling_rt = repo_root.parent / f".{app_slug.lower()}_runtime"
            if _dir_is_writable(sibling_rt):
                return sibling_rt
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / app_slug
    if IS_MACOS:
        return (Path.home() / "Library" / "Application Support" / app_slug).resolve()
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base_posix = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return (base_posix / app_slug).resolve()


def lock_file(handle: IO[bytes], non_blocking: bool = False) -> None:
    if IS_WINDOWS:
        mode = msvcrt.LK_NBLCK if non_blocking else msvcrt.LK_LOCK
        msvcrt.locking(handle.fileno(), mode, 1)
    else:
        flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if non_blocking else 0)
        fcntl.flock(handle.fileno(), flags)


def unlock_file(handle: IO[bytes]) -> None:
    if IS_WINDOWS:
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def popen_background_kwargs(detached: bool = False) -> dict:
    if IS_WINDOWS:
        flags = _CREATE_NO_WINDOW | (_DETACHED_PROCESS if detached else 0)
        return {"creationflags": flags}
    return {"start_new_session": True} if detached else {}


def server_allow_reuse_address() -> bool:
    return not IS_WINDOWS


def normalize_resolved_path(resolved: Path) -> Path:
    if IS_WINDOWS:
        text = str(resolved)
        if text.startswith("\\\\?\\UNC\\"):
            return Path("\\\\" + text[8:])
        if text.startswith("\\\\?\\") and text[5:7] == ":\\":
            return Path(text[4:])
    return resolved


def fsync_parent_dir(path: Path) -> None:
    if IS_WINDOWS:
        return None
    try:
        fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass
    return None


def terminate_owned_process(process, force: bool = False) -> None:
    if process is None or process.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        return
    try:
        if force:
            process.kill()
        else:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
    except OSError:
        pass


def process_identity(pid: int) -> tuple[bool | None, str | None]:
    if not pid:
        return None, None
    if IS_WINDOWS:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return (False if ctypes.get_last_error() == 87 else None), None
        try:
            code = wintypes.DWORD()
            alive = code.value == 259 if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) else None
            times = [wintypes.FILETIME() for _ in range(4)]
            identity = None
            if kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
                identity = str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
            return alive, identity
        finally:
            kernel.CloseHandle(handle)

    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False, None
    except PermissionError:
        return True, None
    except OSError:
        return None, None

    try:
        res = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "lstart="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        ident = (res.stdout or "").strip() or None
        return True, ident
    except OSError:
        return True, None


def _posix_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def local_secret_crypt(value: bytes, key_path: Path, decrypt: bool = False) -> bytes:
    if IS_WINDOWS:
        class Blob(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

        raw = ctypes.create_string_buffer(value)
        source = Blob(len(value), ctypes.cast(raw, ctypes.POINTER(ctypes.c_ubyte)))
        target = Blob()
        api = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
        if not api(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
            raise ValueError("Windows授权码加解密失败，请重新设置")
        try:
            return ctypes.string_at(target.data, target.size)
        finally:
            ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            ctypes.windll.kernel32.LocalFree(target.data)

    # macOS / POSIX user-permission-isolated authenticated stream encryption (0o600 keyfile)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if not key_path.is_file():
        if decrypt:
            raise ValueError("本地密钥文件缺失，请重新配置")
        secret_key = secrets.token_bytes(32)
        fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, secret_key)
        finally:
            os.close(fd)
    else:
        secret_key = key_path.read_bytes()
        if len(secret_key) < 32:
            raise ValueError("本地密钥文件损坏，请重新配置")
        secret_key = secret_key[:32]

    enc_key = hmac.new(secret_key, b"rooftop-lab-enc", hashlib.sha256).digest()
    mac_key = hmac.new(secret_key, b"rooftop-lab-mac", hashlib.sha256).digest()
    if not decrypt:
        nonce = secrets.token_bytes(16)
        ks = _posix_keystream(enc_key, nonce, len(value))
        ct = bytes(a ^ b for a, b in zip(value, ks))
        tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
        return b"RTL1" + nonce + tag + ct

    if len(value) < 52 or value[:4] != b"RTL1":
        raise ValueError("授权密文格式无效，请重新配置")
    nonce = value[4:20]
    tag = value[20:52]
    ct = value[52:]
    expected_tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("授权密文校验失败，请重新配置")
    ks = _posix_keystream(enc_key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


def detect_easytier_platform_key(machine: str | None = None) -> str:
    arch = (machine if machine is not None else platform.machine()).strip().lower()
    if IS_WINDOWS:
        if arch in ("x86_64", "amd64", "x64", "arm64", "aarch64", ""):
            return "windows-x86_64"
        raise ValueError(f"暂不支持当前 Windows CPU 架构: {arch}")
    if IS_MACOS:
        if arch in ("arm64", "aarch64"):
            return "darwin-arm64"
        if arch in ("x86_64", "amd64", ""):
            return "darwin-x86_64"
        raise ValueError(f"暂不支持当前 macOS CPU 架构: {arch}")
    if arch in ("arm64", "aarch64"):
        return "linux-aarch64"
    return "linux-x86_64"


def prepare_easytier_binaries(core_path: Path, cli_path: Path, target_dir: Path) -> None:
    if IS_WINDOWS:
        return None
    for bp in (core_path, cli_path):
        try:
            if bp.is_file():
                bp.chmod(0o755)
                if IS_MACOS:
                    subprocess.run(
                        ["xattr", "-d", "com.apple.quarantine", str(bp)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=3,
                        check=False,
                    )
        except OSError:
            pass
    return None


def is_pid_easytier(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    if IS_WINDOWS:
        if pid <= 4:
            return False
        try:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                check=False,
                creationflags=_CREATE_NO_WINDOW,
            )
            return "easytier" in (res.stdout or "").lower()
        except OSError:
            return False
    try:
        res = subprocess.run(
            ["ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return "easytier" in (res.stdout or "").lower()
    except OSError:
        return False


def terminate_easytier_pid(pid: int, instance_name: str = "") -> bool:
    stopped = False
    if IS_WINDOWS:
        if isinstance(pid, int) and pid > 4 and is_pid_easytier(pid):
            res = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
                creationflags=_CREATE_NO_WINDOW,
            )
            stopped = res.returncode == 0
        if instance_name:
            safe_inst = "".join(ch for ch in str(instance_name) if ch.isalnum() or ch in ("-", "_"))
            if safe_inst:
                ps_cmd = (
                    "$procs = Get-CimInstance Win32_Process -Filter \"Name = 'easytier-core.exe'\" "
                    "-ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*--instance-name*"
                    + safe_inst
                    + "*' }; "
                    "foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; Write-Output $p.ProcessId }"
                )
                try:
                    res2 = subprocess.run(
                        ["powershell", "-NoProfile", "-Command", ps_cmd],
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                        creationflags=_CREATE_NO_WINDOW,
                    )
                    if (res2.stdout or "").strip():
                        stopped = True
                except OSError:
                    pass
        return stopped

    if isinstance(pid, int) and pid > 1 and is_pid_easytier(pid):
        try:
            os.kill(pid, signal.SIGTERM)
            stopped = True
        except OSError:
            pass
    if instance_name:
        safe_inst = "".join(ch for ch in str(instance_name) if ch.isalnum() or ch in ("-", "_"))
        if safe_inst:
            try:
                res_pk = subprocess.run(
                    ["pkill", "-f", f"easytier-core.*--instance-name.*{safe_inst}"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if res_pk.returncode == 0:
                    stopped = True
            except OSError:
                pass
    return stopped


def cli_wrapper_cmd(cli_name: str = "rooftop-lab") -> str:
    name = "rooftop-lab" if cli_name in ("rooftop", "rooftop-lab", "") else cli_name
    if IS_WINDOWS:
        return f".\\CLI\\{name}.ps1"
    return f"./CLI/{name}"


def cli_code_fence_lang() -> str:
    return "powershell" if IS_WINDOWS else "bash"


def start_service_hint() -> str:
    if IS_WINDOWS:
        return "请在 DSH 中启用 RoofTop Lab 插件，或运行 python -m app.server --host 127.0.0.1 --port 18765"
    return "请在 DSH 中启用 RoofTop Lab 插件，或运行 python3 -m app.server --host 127.0.0.1 --port 18765"


def subprocess_env_allowlist() -> set[str]:
    return {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "PATHEXT",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "HOME",
        "LANG",
        "LC_ALL",
        "SSL_CERT_FILE",
    }
