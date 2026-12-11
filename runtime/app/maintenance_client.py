"""Client-side maintenance broadcast polling, auto-ACK, and reboot resilience.

Polls ``GET /v1/maintenance/status`` from the Data Backend, immediately sends
telemetry-enriched acknowledgments to ``POST /v1/maintenance/ack`` for both
12-hour advance notices and active maintenance windows, and preserves the
``mode = "maintenance"`` state across Data Backend reboots via
``data_lake/cache/maintenance_status.json``.
"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from . import data_backend_client, db, on_demand_remote

TZ_CN = timezone(timedelta(hours=8))
CACHE_TTL_SECONDS = 2.0
DEFAULT_POLL_INTERVAL_SECONDS = 5.0

_lock = threading.RLock()
_last_lake: str = ""
_last_poll_mono: float = 0.0
_last_result: dict[str, Any] | None = None
_persisted_state: dict[str, Any] | None = None

_last_acked_maint_id: str = ""
_last_acked_maint_at: str = ""
_last_acked_notice_key: tuple[str, int] | None = None
_last_acked_notice_at: str = ""

_poller_lock = threading.Lock()
_poller_thread: threading.Thread | None = None
_poller_stop = threading.Event()


def _now_utc() -> datetime:
    return datetime.fromtimestamp(time.time(), tz=timezone.utc)


def _now_iso() -> str:
    return _now_utc().astimezone(TZ_CN).isoformat(timespec="seconds")


def _normal_payload() -> dict[str, Any]:
    return {
        "ok": True,
        "mode": "normal",
        "active_maintenance": {"active": False},
        "scheduled_notice": {"active": False},
    }


def _status_cache_path() -> Path:
    return db.DATA_LAKE / "cache" / "maintenance_status.json"


def _is_isolated_or_disabled() -> bool:
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return True
    if not on_demand_remote.is_live_remote_enabled():
        return True
    try:
        if not data_backend_client.enabled():
            return True
    except data_backend_client.BackendError:
        return True
    return False


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=TZ_CN)
        return dt.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts <= 0:
            return None
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.isdigit():
        return _parse_timestamp(float(raw))
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_CN)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=TZ_CN)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _read_persisted_state() -> dict[str, Any] | None:
    path = _status_cache_path()
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return loaded
    except (OSError, ValueError, TypeError):
        return None
    return None


def _write_persisted_state(state_payload: dict[str, Any]) -> None:
    path = _status_cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(
            json.dumps(
                {"saved_at": _now_iso(), **state_payload},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError:
        pass


def _clear_persisted_state() -> None:
    global _persisted_state
    _persisted_state = None
    path = _status_cache_path()
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass


def reset_state() -> None:
    """Reset in-memory caches and ACK watermarks (used by unit tests)."""
    global _last_lake, _last_poll_mono, _last_result, _persisted_state
    global _last_acked_maint_id, _last_acked_maint_at, _last_acked_notice_key, _last_acked_notice_at
    with _lock:
        _last_lake = ""
        _last_poll_mono = 0.0
        _last_result = None
        _persisted_state = None
        _last_acked_maint_id = ""
        _last_acked_maint_at = ""
        _last_acked_notice_key = None
        _last_acked_notice_at = ""


def _ensure_lake_binding() -> None:
    global _last_lake, _last_poll_mono, _last_result, _persisted_state
    global _last_acked_maint_id, _last_acked_maint_at, _last_acked_notice_key, _last_acked_notice_at
    current_lake = str(db.DATA_LAKE)
    if _last_lake != current_lake:
        _last_lake = current_lake
        _last_poll_mono = 0.0
        _last_result = None
        _persisted_state = None
        _last_acked_maint_id = ""
        _last_acked_maint_at = ""
        _last_acked_notice_key = None
        _last_acked_notice_at = ""


def _send_ack(body: dict[str, Any]) -> dict[str, Any] | None:
    try:
        resp = data_backend_client.request("/v1/maintenance/ack", body=body, timeout=5)
        return resp if isinstance(resp, dict) else {"ok": True}
    except (data_backend_client.BackendError, OSError, ValueError):
        return None


def _build_offline_resilience_payload() -> dict[str, Any]:
    prev = _persisted_state if isinstance(_persisted_state, dict) else _read_persisted_state()
    if not isinstance(prev, dict):
        return _normal_payload()

    prev_maint = prev.get("active_maintenance") if isinstance(prev.get("active_maintenance"), dict) else {}
    prev_notice = prev.get("scheduled_notice") if isinstance(prev.get("scheduled_notice"), dict) else {}

    if prev_maint.get("active") is True:
        offline_maint = {
            **prev_maint,
            "active": True,
            "backend_offline_during_maintenance": True,
        }
        return {
            "ok": True,
            "mode": "maintenance",
            "active_maintenance": offline_maint,
            "scheduled_notice": dict(prev_notice) if prev_notice else {"active": False},
            "backend_offline_during_maintenance": True,
        }

    if prev_notice.get("active") is True:
        sched_raw = (
            prev_notice.get("scheduled_start_at")
            or prev_notice.get("start_at")
            or prev_notice.get("starts_at")
        )
        start_dt = _parse_timestamp(sched_raw)
        now_dt = _now_utc()
        if start_dt is not None:
            if (start_dt - timedelta(minutes=5)) <= now_dt <= (start_dt + timedelta(hours=4)):
                offline_maint = {
                    "active": True,
                    "broadcast_id": str(prev_notice.get("broadcast_id") or prev_notice.get("notice_id") or ""),
                    "title": prev_notice.get("title") or "后台服务维护中",
                    "message": prev_notice.get("message") or "服务端正在按计划执行重启维护，恢复后自动重连。",
                    "started_at": sched_raw,
                    "scheduled_start_at": sched_raw,
                    "estimated_end_at": (
                        prev_notice.get("estimated_end_at")
                        or prev_notice.get("estimated_recovery_at")
                        or ""
                    ),
                    "client_acked": bool(prev_notice.get("client_acked")),
                    "acked_at": prev_notice.get("acked_at") or "",
                    "backend_offline_during_maintenance": True,
                }
                return {
                    "ok": True,
                    "mode": "maintenance",
                    "active_maintenance": offline_maint,
                    "scheduled_notice": dict(prev_notice),
                    "backend_offline_during_maintenance": True,
                }
            if now_dt < (start_dt - timedelta(minutes=5)):
                return {
                    "ok": True,
                    "mode": "notice",
                    "active_maintenance": {"active": False},
                    "scheduled_notice": dict(prev_notice),
                }

    return _normal_payload()


def poll_once(force: bool = False) -> dict[str, Any]:
    """Poll Data Backend maintenance status, auto-ACK broadcasts, and handle offline resilience."""
    global _last_poll_mono, _last_result, _persisted_state
    global _last_acked_maint_id, _last_acked_maint_at, _last_acked_notice_key, _last_acked_notice_at

    if _is_isolated_or_disabled():
        return _normal_payload()

    with _lock:
        _ensure_lake_binding()
        now_m = time.monotonic()
        if not force and _last_result is not None and (now_m - _last_poll_mono) < CACHE_TTL_SECONDS:
            return copy.deepcopy(_last_result)

        try:
            raw = data_backend_client.request("/v1/maintenance/status", timeout=5)
            if not isinstance(raw, dict):
                raise data_backend_client.BackendError("维护状态响应格式无效")
        except (data_backend_client.BackendError, OSError, ValueError):
            resilient = _build_offline_resilience_payload()
            _last_result = copy.deepcopy(resilient)
            _last_poll_mono = time.monotonic()
            return resilient

        raw_maint = raw.get("active_maintenance")
        active_maint: dict[str, Any] = dict(raw_maint) if isinstance(raw_maint, dict) else {"active": False}
        active_maint["active"] = bool(active_maint.get("active"))

        raw_notice = raw.get("scheduled_notice")
        sched_notice: dict[str, Any] = dict(raw_notice) if isinstance(raw_notice, dict) else {"active": False}
        sched_notice["active"] = bool(sched_notice.get("active"))

        # 1. Auto-ACK for Active Maintenance
        if active_maint["active"]:
            broadcast_id = str(
                active_maint.get("broadcast_id")
                or active_maint.get("id")
                or "active-maintenance"
            ).strip()
            active_maint["broadcast_id"] = broadcast_id
            active_maint.pop("backend_offline_during_maintenance", None)

            need_maint_ack = (
                broadcast_id != _last_acked_maint_id
                or active_maint.get("client_acked") is False
            )
            if need_maint_ack:
                ack_body = {
                    "broadcast_id": broadcast_id,
                    "kind": "active_maintenance",
                    **data_backend_client.client_telemetry_identity(),
                }
                ack_resp = _send_ack(ack_body)
                if ack_resp is not None:
                    acked_at = str(ack_resp.get("acked_at") or _now_iso())
                    _last_acked_maint_id = broadcast_id
                    _last_acked_maint_at = acked_at
                    active_maint["client_acked"] = True
                    active_maint["acked_at"] = acked_at
            else:
                active_maint["client_acked"] = True
                if not active_maint.get("acked_at") and _last_acked_maint_at:
                    active_maint["acked_at"] = _last_acked_maint_at
        else:
            _last_acked_maint_id = ""
            _last_acked_maint_at = ""
            active_maint = {"active": False}

        # 2. Auto-ACK for 12h Scheduled Advance Notice
        if sched_notice["active"]:
            notice_id = str(
                sched_notice.get("broadcast_id")
                or sched_notice.get("notice_id")
                or sched_notice.get("id")
                or "scheduled-notice"
            ).strip()
            sched_notice["broadcast_id"] = notice_id
            try:
                round_seq = int(sched_notice.get("round_seq") if sched_notice.get("round_seq") is not None else 1)
            except (TypeError, ValueError):
                round_seq = 1
            sched_notice["round_seq"] = round_seq
            notice_key = (notice_id, round_seq)

            need_notice_ack = (
                notice_key != _last_acked_notice_key
                or sched_notice.get("client_acked") is False
                or bool(sched_notice.get("targeted_retry"))
            )
            if need_notice_ack:
                ack_body = {
                    "broadcast_id": notice_id,
                    "kind": "scheduled_notice",
                    "round_seq": round_seq,
                    **data_backend_client.client_telemetry_identity(),
                }
                ack_resp = _send_ack(ack_body)
                if ack_resp is not None:
                    acked_at = str(ack_resp.get("acked_at") or _now_iso())
                    _last_acked_notice_key = notice_key
                    _last_acked_notice_at = acked_at
                    sched_notice["client_acked"] = True
                    sched_notice["acked_at"] = acked_at
            else:
                sched_notice["client_acked"] = True
                if not sched_notice.get("acked_at") and _last_acked_notice_at:
                    sched_notice["acked_at"] = _last_acked_notice_at
        else:
            _last_acked_notice_key = None
            _last_acked_notice_at = ""
            sched_notice = {"active": False}

        if active_maint["active"]:
            mode = "maintenance"
        elif sched_notice["active"]:
            mode = "notice"
        else:
            mode = "normal"

        result: dict[str, Any] = {
            "ok": True,
            "mode": mode,
            "active_maintenance": active_maint,
            "scheduled_notice": sched_notice,
        }
        if raw.get("server_time"):
            result["server_time"] = raw["server_time"]

        if active_maint["active"] or sched_notice["active"]:
            _persisted_state = copy.deepcopy(result)
            _write_persisted_state(result)
        else:
            _clear_persisted_state()

        _last_result = copy.deepcopy(result)
        _last_poll_mono = time.monotonic()
        return result


def get_client_status(force: bool = False) -> dict[str, Any]:
    """Return current maintenance status payload for local ``GET /api/maintenance/status``."""
    return poll_once(force=force)


def start_background_poller(interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS) -> threading.Thread | None:
    """Start background daemon poller so tray-minimized clients ACK broadcasts within <=10s."""
    global _poller_thread
    if (
        os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1"
        or not on_demand_remote.is_live_remote_enabled()
        or getattr(threading.Thread, "__module__", "") != "threading"
    ):
        return None
    wait_s = max(1.0, float(interval_seconds or DEFAULT_POLL_INTERVAL_SECONDS))
    with _poller_lock:
        if _poller_thread is not None and _poller_thread.is_alive():
            return _poller_thread
        _poller_stop.clear()

        def _loop() -> None:
            while not _poller_stop.is_set():
                try:
                    if not _is_isolated_or_disabled():
                        poll_once(force=False)
                except Exception:
                    pass
                if _poller_stop.wait(wait_s):
                    break

        thread = threading.Thread(target=_loop, name="maintenance-status-poller", daemon=True)
        thread.start()
        _poller_thread = thread
        return thread


def stop_background_poller(timeout: float = 2.0) -> None:
    global _poller_thread
    with _poller_lock:
        thread = _poller_thread
        _poller_stop.set()
        _poller_thread = None
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=max(0.1, float(timeout)))
