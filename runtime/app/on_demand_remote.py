"""Real-time on-demand remote data loader with lightweight TTL caching.

Design principles:
1. Never bulk-download full historical markets or full article bodies into local SQLite.
2. Fetch only the requested symbol / active universe / event graph on demand from the
   remote Data Backend, using small shared TTL cache files under ``data_lake/cache/on_demand``
   so multi-process ``spawn`` workers share warm results in milliseconds.
3. Strictly disabled in isolated/offline unit tests (``ROOFTOP_HTTP_TEST_ISOLATED=1`` or
   custom ``ARGUS_DATA_LAKE`` / mocked config paths).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import base64
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import quote, urlencode
import uuid

from . import data_backend_client as backend
from . import db

ROOT = Path(__file__).resolve().parents[1]
TZ_CN = timezone(timedelta(hours=8))

_INDEX_QUAL_TO_LOCAL = {
    "SHSE.000001": "000001.SH",
    "SZSE.399001": "399001.SZ",
    "SZSE.399006": "399006.SZ",
    "SHSE.000688": "000688.SH",
    "SHSE.000300": "000300.SH",
    "BJSE.899050": "BJSE.899050",
    "HKI.HSI": "HKI.HSI",
    "HKI.HSTECH": "HKI.HSTECH",
    "USI.DJI": "USI.DJI",
    "USI.GSPC": "USI.GSPC",
    "USI.IXIC": "USI.IXIC",
    "USI.RUT": "USI.RUT",
    "USI.SOX": "USI.SOX",
    "CRYPTO.BTCUSD": "CRYPTO.BTCUSD",
    "CRYPTO.ETHUSD": "CRYPTO.ETHUSD",
}
_INDEX_LOCAL_TO_QUAL = {v: k for k, v in _INDEX_QUAL_TO_LOCAL.items()}
_INDEX_LOCAL_TO_QUAL.update({
    "^DJI": "USI.DJI",
    "^GSPC": "USI.GSPC",
    "^IXIC": "USI.IXIC",
})

_MEM_LOCK = threading.RLock()
_DAILY_MEM: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_MINUTE_MEM: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_FACTOR_MEM: dict[str, tuple[float, dict[str, list[dict[str, Any]]]]] = {}
_EVENT_GRAPH_MEM: dict[str, Any] = {"ts": 0.0, "identity": "", "items": [], "bg_fetching": False}
_DOMAIN_EVENT_GRAPH_MEM: dict[str, Any] = {
    "ts": 0.0,
    "identity": "",
    "items": None,
    "summary": None,
    "legacy_404": False,
}
_LIGHT_DOCS_MEM: dict[str, Any] = {"ts": 0.0, "identity": "", "rows": None}
_MARKET_BASICS_MEM: dict[str, Any] = {"identity": "", "done": False, "workflows": None}
_BOOTSTRAP_REF_MEM = _MARKET_BASICS_MEM
_HISTORY_HYDRATED_SYMS: dict[str, set[str]] = {}
_AUDIT_HYDRATED_SYMS = _HISTORY_HYDRATED_SYMS
_HYDRATE_LOCK = threading.RLock()
_LIVE_QUOTE_THROTTLE: dict[str, Any] = {"ts": 0.0, "ok": None, "err_at": 0.0, "bg_running": False}
_LIVE_QUOTE_LOCK = threading.Lock()
_DOMAIN_GRAPH_BG_INFLIGHT: set[str] = set()
_ONBOARD_BG_INFLIGHT: set[str] = set()
_WARMUP_STARTED = False


def reset_caches() -> None:
    with _MEM_LOCK:
        _DAILY_MEM.clear()
        _DAILY_DELTA_TS.clear()
        _MINUTE_MEM.clear()
        _FACTOR_MEM.clear()
        _EVENT_GRAPH_MEM["ts"] = 0.0
        _EVENT_GRAPH_MEM["items"] = []
        _DOMAIN_EVENT_GRAPH_MEM["ts"] = 0.0
        _DOMAIN_EVENT_GRAPH_MEM["identity"] = ""
        _DOMAIN_EVENT_GRAPH_MEM["items"] = None
        _DOMAIN_EVENT_GRAPH_MEM["summary"] = None
        _DOMAIN_EVENT_GRAPH_MEM["legacy_404"] = False
        _DOMAIN_GRAPH_BG_INFLIGHT.clear()
        _ONBOARD_BG_INFLIGHT.clear()
        _LIGHT_DOCS_MEM["ts"] = 0.0
        _LIGHT_DOCS_MEM["rows"] = None
        _MARKET_BASICS_MEM["identity"] = ""
        _MARKET_BASICS_MEM["done"] = False
        _MARKET_BASICS_MEM["workflows"] = None
        _HISTORY_HYDRATED_SYMS.clear()
        _LIVE_QUOTE_THROTTLE["ts"] = 0.0
        _LIVE_QUOTE_THROTTLE["ok"] = None
        _LIVE_QUOTE_THROTTLE["err_at"] = 0.0
        _LIVE_QUOTE_THROTTLE["bg_running"] = False
    try:
        from . import event_simulation
        if hasattr(event_simulation, "reset_remote_cache"):
            event_simulation.reset_remote_cache()
    except Exception:
        pass


def invalidate_domain_event_graphs_cache() -> None:
    with _MEM_LOCK:
        _DOMAIN_EVENT_GRAPH_MEM["ts"] = 0.0
        _DOMAIN_EVENT_GRAPH_MEM["items"] = None
        _DOMAIN_EVENT_GRAPH_MEM["summary"] = None
    idx_path = _cache_dir() / "domain_event_graphs_index.json"
    try:
        if idx_path.is_file():
            idx_path.unlink()
    except OSError:
        pass


def is_live_remote_enabled(*, need_market: bool = False, need_documents: bool = False) -> bool:
    """Return True only in real runtime (never in offline/isolated unit tests)."""
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    if os.environ.get("ARGUS_READONLY_MARKET_DB", "").strip():
        return False
    if (
        os.environ.get("ARGUS_DESKTOP_RUNTIME") != "1"
        and os.environ.get("ROOFTOP_ENDPOINT_KIND") != "agent_plugin"
    ):
        env_lake = os.environ.get("ARGUS_DATA_LAKE", "").strip()
        if env_lake and Path(env_lake).resolve() != (ROOT / "data_lake").resolve():
            return False
        if db.DATA_LAKE.resolve() != (ROOT / "data_lake").resolve():
            return False
    if backend.CONFIG_PATH not in (backend.API_CONFIG_PATH, backend.LEGACY_CLIENT_CONFIG_PATH):
        return False
    try:
        settings = backend.config()
    except backend.BackendError:
        return False
    if not settings or settings.get("enabled") is False:
        return False
    if need_market and settings.get("remote_market") is not True:
        return False
    if need_documents and not settings.get("remote_documents", False):
        return False
    return True


def _cache_dir() -> Path:
    return db.DATA_LAKE / "cache" / "on_demand"


def _legacy_backend_identities(s: dict[str, Any]) -> set[str]:
    """Return legacy port-sensitive identities (e.g. 19770..19773) so existing disk caches stay valid."""
    api_key = str(s.get("api_key") or "")
    out: set[str] = set()
    base = str(s.get("base_url") or "")
    if base:
        out.add(hashlib.sha256(f"{base}|{api_key}".encode("utf-8")).hexdigest()[:16])
    et = s.get("easytier")
    if isinstance(et, dict) and et.get("enabled"):
        ports = {19770, 19771, 19772, 19773}
        lp = et.get("local_forward_port")
        if isinstance(lp, int):
            ports.add(lp)
        for p in et.get("local_forward_ports") or []:
            if isinstance(p, int):
                ports.add(p)
        for port in ports:
            out.add(hashlib.sha256(f"http://127.0.0.1:{port}|{api_key}".encode("utf-8")).hexdigest()[:16])
    return out


def _backend_identity() -> str:
    try:
        s = backend.config()
    except backend.BackendError:
        return ""
    api_key = str(s.get("api_key") or "")
    et = s.get("easytier")
    if isinstance(et, dict) and et.get("enabled"):
        net = str(et.get("network_name") or "").strip()
        vip = str(et.get("server_virtual_ip") or "").strip()
        if net or vip:
            raw = f"easytier://{net}/{vip}|{api_key}"
            return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    raw = f"{s.get('base_url', '')}|{api_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _identity_matches(cached_identity: Any, expected_identity: str) -> bool:
    if not cached_identity:
        return False
    if cached_identity == expected_identity:
        return True
    try:
        s = backend.config()
    except backend.BackendError:
        return False
    return str(cached_identity) in _legacy_backend_identities(s)


def _read_json_cache(path: Path, ttl_seconds: float, identity: str) -> Any | None:
    if not path.is_file():
        return None
    try:
        age = time.time() - path.stat().st_mtime
        if age > ttl_seconds:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not _identity_matches(data.get("identity"), identity):
            return None
        return data.get("payload")
    except (OSError, ValueError, TypeError):
        return None


def _write_json_cache(path: Path, payload: Any, identity: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(
            json.dumps({"identity": identity, "saved_at": time.time(), "payload": payload}, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError:
        pass


@contextmanager
def _file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        from . import platform_adapter
        platform_adapter.lock_file(handle, non_blocking=False)
        try:
            yield
        finally:
            handle.seek(0)
            platform_adapter.unlock_file(handle)


def resolve_symbol_pair(symbol: str) -> tuple[str, str, bool]:
    """Return ``(qualified_symbol, local_symbol, is_index_or_global)``."""
    s = str(symbol or "").strip().upper()
    if not s:
        return "", "", False
    if s in _INDEX_LOCAL_TO_QUAL:
        q = _INDEX_LOCAL_TO_QUAL[s]
        return q, _INDEX_QUAL_TO_LOCAL.get(q, s), True
    if s in _INDEX_QUAL_TO_LOCAL:
        return s, _INDEX_QUAL_TO_LOCAL[s], True
    if s.startswith(("US.", "USI.", "HKI.", "BJSE.", "CRYPTO.", "CNGB.", "USGB.", "CSI.", "THS.")):
        return s, s, True
    if s.endswith(".SH") and len(s) == 9 and s[:6].isdigit():
        code = s[:6]
        if code in ("000001", "000300", "000688"):
            return f"SHSE.{code}", s, True
        return f"SHSE.{code}", code, False
    if s.endswith(".SZ") and len(s) == 9 and s[:6].isdigit():
        code = s[:6]
        if code in ("399001", "399006"):
            return f"SZSE.{code}", s, True
        return f"SZSE.{code}", code, False
    if s.startswith(("SHSE.", "SZSE.", "BJSE.")) and "." in s:
        exch, code = s.split(".", 1)
        if s in _INDEX_QUAL_TO_LOCAL:
            return s, _INDEX_QUAL_TO_LOCAL[s], True
        return s, code, False
    if re.fullmatch(r"[0-9]{6}", s):
        if s.startswith(("5", "6", "9")):
            return f"SHSE.{s}", s, False
        if s.startswith(("4", "8")):
            return f"BJSE.{s}", s, False
        return f"SZSE.{s}", s, False
    return s, s, False


def _envelope_to_daily_bar(env: dict[str, Any], target_qsym: str, target_lsym: str, is_index: bool) -> dict[str, Any] | None:
    p = env.get("payload") or {}
    raw_qsym = str(p.get("qualified_symbol") or "").strip().upper()
    raw_asym = str(p.get("asset_symbol") or p.get("symbol") or "").strip().upper()

    if is_index:
        if target_qsym in ("SHSE.000001", "SZSE.399001", "SZSE.399006", "SHSE.000688", "SHSE.000300"):
            if raw_qsym and raw_qsym != target_qsym:
                return None
            if not raw_qsym and raw_asym not in (target_qsym, target_lsym):
                return None
        elif target_qsym.startswith("US."):
            us_bare = target_qsym[3:]
            if raw_qsym not in ("", target_qsym, us_bare) and raw_asym not in (target_qsym, target_lsym, us_bare):
                return None
        elif raw_qsym not in ("", target_qsym) and raw_asym not in (target_qsym, target_lsym):
            return None
    else:
        # Prevent Shanghai Composite Index (SHSE.000001 ~3900) from contaminating Ping An Bank (SZSE.000001 ~12)
        if raw_qsym and raw_qsym != target_qsym:
            return None
        if raw_asym not in (target_lsym, target_qsym):
            return None

    td = str(p.get("trade_date") or env.get("event_time") or "")[:10]
    if len(td) != 10:
        return None
    o, h, l, c = p.get("open"), p.get("high"), p.get("low"), p.get("close")
    if None in (o, h, l, c):
        return None
    try:
        of, hf, lf, cf = float(o), float(h), float(l), float(c)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
        return None
    if not is_index and target_lsym == "000001" and cf > 500.0:
        return None

    adj = str(p.get("adjust_mode") or "none").lower()
    if adj not in ("qfq", "none"):
        return None
    src_name = str((env.get("source") or {}).get("name") or "emquant")
    if src_name.startswith("tdx"):
        return None
    vol = float(p.get("volume") or 0.0) if p.get("volume") is not None else 0.0
    amt = float(p.get("amount") or 0.0) if p.get("amount") is not None else 0.0
    return {
        "symbol": target_lsym,
        "trade_date": td,
        "adjust_mode": adj,
        "open": of,
        "high": hf,
        "low": lf,
        "close": cf,
        "volume": vol,
        "amount": amt,
        "source": "emquant" if src_name == "emquant" else src_name,
    }


def _dedup_daily_bars(raw_bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one authoritative record per ``(trade_date, adjust_mode)``, preferring ``emquant``."""
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for b in raw_bars:
        key = (b["trade_date"], b["adjust_mode"])
        prev = best.get(key)
        if prev is None or (prev["source"] != "emquant" and b["source"] == "emquant"):
            best[key] = b
    return [best[k] for k in sorted(best.keys())]


_DAILY_DELTA_TS: dict[str, float] = {}


def _connect_local_db():
    try:
        from . import research_pool as rpool
        if getattr(rpool, "connect", db.connect) is not db.connect:
            return rpool.connect()
    except Exception:
        pass
    target_db = db.DATA_LAKE / "db" / "market_intelligence.db"
    if getattr(db.connect, "__module__", "") == "app.db" and target_db != db.DB_PATH:
        return db.connect(target_db)
    return db.connect()


def _ensure_emquant_source_id(conn) -> int:
    src_row = (
        conn.execute("SELECT id FROM data_sources WHERE code='emquant'").fetchone()
        or conn.execute("SELECT id FROM data_sources ORDER BY priority ASC LIMIT 1").fetchone()
    )
    if src_row:
        return int(src_row[0])
    conn.execute(
        """INSERT OR IGNORE INTO data_sources(
            code, name, source_kind, access_mode, priority, enabled, license_note, homepage
        ) VALUES ('emquant','东财掘金量化终端','broker_market_data','local_terminal_sdk',1,1,'sdk','https://emquant.18.cn/')"""
    )
    row2 = conn.execute("SELECT id FROM data_sources WHERE code='emquant'").fetchone()
    return int(row2[0]) if row2 else 1


def _persist_daily_bars_to_sqlite(lsym: str, bars: list[dict[str, Any]]) -> None:
    """Persist fetched daily bars into local SQLite cache zone so subsequent reads are 100% local.

    Ensures both ``'none'`` (used by ``research_pool.coverage()``) and ``'qfq'`` (used by
    ``charting._daily_source_rows()``) rows are present in ``market_daily_bars``.
    """
    if not bars or not is_live_remote_enabled(need_market=True):
        return
    try:
        from contextlib import closing
        now_iso = datetime.now(timezone.utc).isoformat()
        present_keys = {(b["trade_date"], b["adjust_mode"]) for b in bars}
        fallback_rows: list[tuple[Any, ...]] = []
        with closing(_connect_local_db()) as conn, conn:
            sid = _ensure_emquant_source_id(conn)
            rows_to_upsert: list[tuple[Any, ...]] = []
            for b in bars:
                td = b["trade_date"]
                adj = b["adjust_mode"]
                o_f = float(b["open"])
                h_f = float(b["high"])
                l_f = float(b["low"])
                c_f = float(b["close"])
                vol_f = float(b.get("volume") or 0.0)
                amt_f = float(b.get("amount") or 0.0)
                rows_to_upsert.append(
                    (lsym, td, adj, o_f, h_f, l_f, c_f, vol_f, amt_f, sid, now_iso, "data_backend:persistent_cache")
                )
                other_adj = "qfq" if adj == "none" else "none"
                if (td, other_adj) not in present_keys:
                    present_keys.add((td, other_adj))
                    fallback_rows.append(
                        (lsym, td, other_adj, o_f, h_f, l_f, c_f, vol_f, amt_f, sid, now_iso, "data_backend:persistent_cache")
                    )
            conn.executemany(
                """INSERT OR REPLACE INTO market_daily_bars(
                    asset_symbol, trade_date, adjust_mode, open, high, low, close, volume, amount, source_id, captured_at, raw_path
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows_to_upsert,
            )
            if fallback_rows:
                conn.executemany(
                    """INSERT OR IGNORE INTO market_daily_bars(
                        asset_symbol, trade_date, adjust_mode, open, high, low, close, volume, amount, source_id, captured_at, raw_path
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    fallback_rows,
                )
    except Exception:
        pass


def _invalidate_symbol_daily_cache(symbol: str) -> None:
    qsym, lsym, _ = resolve_symbol_pair(symbol)
    if not qsym:
        return
    suffix = f":{qsym}:{lsym}"
    with _MEM_LOCK:
        for k in [k for k in _DAILY_MEM if k.endswith(suffix)]:
            _DAILY_MEM.pop(k, None)
        for k in [k for k in _DAILY_DELTA_TS if k.endswith(suffix)]:
            _DAILY_DELTA_TS.pop(k, None)
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{qsym}_full")
    disk_file = _cache_dir() / "daily_bars" / f"{safe_name}.json"
    try:
        if disk_file.is_file():
            disk_file.unlink()
    except OSError:
        pass


def _is_real_backend_transport() -> bool:
    return getattr(backend.request, "__module__", "") == "app.data_backend_client"


def _has_3y_daily_coverage(rows: list[dict[str, Any]], start_date: str) -> bool:
    if not rows:
        return False
    distinct_days = {str(b.get("trade_date") or "")[:10] for b in rows if b.get("trade_date")}
    return len(distinct_days) >= 480 and min(distinct_days) <= max(start_date[:10], "2023-12-15")


def _parse_backend_kline_daily_items(
    res: Any, target_qsym: str, target_lsym: str, is_index: bool
) -> list[dict[str, Any]]:
    if not isinstance(res, dict):
        return []
    raw_items = res.get("bars") or res.get("klines") or res.get("rows") or res.get("items") or []
    if not isinstance(raw_items, list):
        return []
    out: list[dict[str, Any]] = []
    default_src = str(res.get("source") or "emquant")
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("payload"), dict):
            b = _envelope_to_daily_bar(item, target_qsym, target_lsym, is_index)
            if b is not None:
                out.append(b)
            continue
        td = str(
            item.get("trade_date")
            or item.get("date")
            or item.get("time")
            or item.get("bar_time")
            or item.get("eob")
            or ""
        )[:10]
        if len(td) != 10:
            continue
        o, h, l, c = item.get("open"), item.get("high"), item.get("low"), item.get("close")
        if None in (o, h, l, c):
            continue
        try:
            of, hf, lf, cf = float(o), float(h), float(l), float(c)
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
            continue
        if not is_index and target_lsym == "000001" and cf > 500.0:
            continue
        adj = str(item.get("adjust_mode") or "none").lower()
        if adj not in ("qfq", "none"):
            adj = "none"
        src_raw = item.get("source")
        src_name = str(src_raw.get("name") if isinstance(src_raw, dict) else (src_raw or default_src))
        if src_name.startswith("tdx"):
            continue
        vol = float(item.get("volume") or 0.0) if item.get("volume") is not None else 0.0
        amt = float(item.get("amount") or 0.0) if item.get("amount") is not None else 0.0
        out.append(
            {
                "symbol": target_lsym,
                "trade_date": td,
                "adjust_mode": adj,
                "open": of,
                "high": hf,
                "low": lf,
                "close": cf,
                "volume": vol,
                "amount": amt,
                "source": "emquant" if src_name == "emquant" else src_name,
            }
        )
    return out


def _fetch_backend_klines_daily(
    qsym: str, lsym: str, is_index: bool, since_date: str, limit: int = 2500
) -> list[dict[str, Any]]:
    try:
        res = backend.request(
            "/v1/market/klines?"
            + urlencode({"symbol": qsym, "interval": "1d", "since": since_date[:10], "limit": limit}),
            timeout=25,
        )
    except Exception:
        return []
    return _parse_backend_kline_daily_items(res, qsym, lsym, is_index)


def _fetch_hk_public_daily_fallback(qsym: str, lsym: str, hist_since: str) -> list[dict[str, Any]]:
    """Client-side 3-year daily fallback for ``HKI.HSI`` / ``HKI.HSTECH`` when backend klines are 404/empty."""
    if qsym not in ("HKI.HSI", "HKI.HSTECH"):
        return []
    code = "HSI" if qsym == "HKI.HSI" else "HSTECH"
    s_cut = hist_since[:10] if hist_since else "2022-01-01"
    import requests

    # 1) Sina HK klc2_kl.js decoded safely via fixed hk_js_decode (never evaling downloaded script)
    try:
        import py_mini_racer
        from akshare.index.index_stock_hk import hk_js_decode

        url = f"https://finance.sina.com.cn/stock/hkstock/{code}/klc2_kl.js"
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://stock.finance.sina.com.cn/"},
            timeout=(5, 12),
        )
        if resp.status_code == 200:
            match = re.search(rf'var\s+KLC_K2_{code}\s*=\s*"([A-Za-z0-9+/=]+)"', resp.text)
            if match:
                js = py_mini_racer.MiniRacer()
                js.eval(hk_js_decode)
                records = js.call("d", match.group(1)) or []
                bars: list[dict[str, Any]] = []
                for r in records:
                    if not isinstance(r, dict):
                        continue
                    raw_d = r.get("date")
                    d = (
                        datetime.fromtimestamp(raw_d / 1000, timezone.utc).date().isoformat()
                        if isinstance(raw_d, (int, float))
                        else str(raw_d or "")[:10]
                    )
                    if len(d) != 10 or d < s_cut:
                        continue
                    try:
                        of = round(float(r["open"]), 2)
                        hf = round(float(r["high"]), 2)
                        lf = round(float(r["low"]), 2)
                        cf = round(float(r["close"]), 2)
                    except (KeyError, TypeError, ValueError):
                        continue
                    if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
                        continue
                    vol_raw = r.get("volume")
                    amt_raw = r.get("amount")
                    vol = float(vol_raw) if isinstance(vol_raw, (int, float)) and math.isfinite(vol_raw) and vol_raw >= 0 else 0.0
                    amt = float(amt_raw) if isinstance(amt_raw, (int, float)) and math.isfinite(amt_raw) and amt_raw >= 0 else 0.0
                    bars.append(
                        {
                            "symbol": lsym,
                            "trade_date": d,
                            "adjust_mode": "none",
                            "open": of,
                            "high": hf,
                            "low": lf,
                            "close": cf,
                            "volume": vol,
                            "amount": amt,
                            "source": "sina_hk",
                        }
                    )
                if len(bars) >= 60:
                    return _dedup_daily_bars(bars)
    except Exception:
        pass

    # 2) Eastmoney global HK index klines fallback (works on macOS/Windows without V8 runtime)
    try:
        secid = "100.HSI" if code == "HSI" else "124.HSTECH"
        em_resp = requests.get(
            "https://push2his.eastmoney.com/api/qt/stock/kline/get",
            params={
                "secid": secid,
                "klt": "101",
                "fqt": "0",
                "beg": s_cut.replace("-", ""),
                "end": "20500101",
                "lmt": "2500",
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
            },
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
            timeout=(5, 12),
        )
        if em_resp.status_code == 200:
            data = (em_resp.json() or {}).get("data") or {}
            if str(data.get("code") or "").upper() == code:
                bars = []
                for line in data.get("klines") or []:
                    parts = str(line).split(",")
                    if len(parts) < 6:
                        continue
                    d = parts[0][:10]
                    if len(d) != 10 or d < s_cut:
                        continue
                    try:
                        of, cf, hf, lf = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                        vol = float(parts[5]) if parts[5] else 0.0
                        amt = float(parts[6]) if len(parts) > 6 and parts[6] else 0.0
                    except (TypeError, ValueError):
                        continue
                    if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
                        continue
                    bars.append(
                        {
                            "symbol": lsym,
                            "trade_date": d,
                            "adjust_mode": "none",
                            "open": of,
                            "high": hf,
                            "low": lf,
                            "close": cf,
                            "volume": vol,
                            "amount": amt,
                            "source": "eastmoney",
                        }
                    )
                if bars:
                    return _dedup_daily_bars(bars)
    except Exception:
        pass
    return []


def fetch_symbol_daily_bars(
    symbol: str,
    *,
    start_date: str = "2022-01-01",
    end_date: str | None = None,
    ttl_seconds: float = 2592000.0,
) -> list[dict[str, Any]]:
    """Fetch multi-year daily bars (both ``qfq`` and ``none``) once and retain in local persistent cache."""
    if not is_live_remote_enabled(need_market=True):
        return []
    qsym, lsym, is_index = resolve_symbol_pair(symbol)
    if not lsym:
        return []

    ident = _backend_identity()
    cache_key = f"{ident}:{qsym}:{lsym}"
    now_m = time.monotonic()

    def _slice(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        s_cut = start_date[:10] if start_date else "1990-01-01"
        e_cut = end_date[:10] if end_date else ""
        return [
            b for b in rows
            if b["trade_date"] >= s_cut and (not e_cut or b["trade_date"] <= e_cut)
        ]

    with _MEM_LOCK:
        hit = _DAILY_MEM.get(cache_key)
        if hit and now_m - hit[0] < 600.0:
            if hit[1] and (_has_3y_daily_coverage(hit[1], start_date) or now_m - hit[0] < 300.0):
                return _slice(hit[1])

    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{qsym}_full")
    disk_file = _cache_dir() / "daily_bars" / f"{safe_name}.json"
    cached = _read_json_cache(disk_file, ttl_seconds, ident)
    if isinstance(cached, list) and cached and (
        _has_3y_daily_coverage(cached, start_date)
        or _read_json_cache(disk_file, 600.0, ident) is not None
    ):
        today_cn = datetime.now(TZ_CN).strftime("%Y-%m-%d")
        last_td = cached[-1]["trade_date"]
        last_check = _DAILY_DELTA_TS.get(cache_key, 0.0)
        if last_td < today_cn and now_m - last_check > 600.0:
            _DAILY_DELTA_TS[cache_key] = now_m
            sym_param = f"{qsym},{lsym}" if qsym != lsym else qsym
            delta: list[dict[str, Any]] = []
            try:
                res = backend.request(
                    "/v1/records?" + urlencode({"type": "daily_bar", "symbol": sym_param, "since": last_td, "limit": 80}),
                    timeout=15,
                )
                delta = [
                    b for env in (res.get("items") or [])
                    if (b := _envelope_to_daily_bar(env, qsym, lsym, is_index)) is not None
                ]
            except backend.BackendError:
                pass
            if not delta:
                delta = _fetch_backend_klines_daily(qsym, lsym, is_index, last_td, limit=120)
            if delta:
                cached = _dedup_daily_bars(cached + delta)
                _write_json_cache(disk_file, cached, ident)
                _persist_daily_bars_to_sqlite(lsym, delta)
        with _MEM_LOCK:
            _DAILY_MEM[cache_key] = (now_m, cached)
        return _slice(cached)

    # First-time full multi-year pull across parallel 500-row offset pages (covers 2022..2026+)
    hist_since = min(start_date[:10], "2022-01-01")
    sym_param = f"{qsym},{lsym}" if qsym != lsym else qsym
    offsets = [0, 500, 1000, 1500, 2000, 2500]

    def _fetch_offset_page(off: int) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"type": "daily_bar", "symbol": sym_param, "since": hist_since, "limit": 500}
        if off > 0:
            params["cursor"] = base64.urlsafe_b64encode(f"offset:{off}".encode("ascii")).decode("ascii")
        try:
            res = backend.request("/v1/records?" + urlencode(params), timeout=30)
            return res.get("items") or []
        except backend.BackendError:
            return []

    envelopes: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=len(offsets)) as pool:
        for part in pool.map(_fetch_offset_page, offsets):
            envelopes.extend(part)

    parsed = []
    for env in envelopes:
        b = _envelope_to_daily_bar(env, qsym, lsym, is_index)
        if b is not None:
            parsed.append(b)
    deduped = _dedup_daily_bars(parsed)
    distinct_days = {b["trade_date"] for b in deduped}
    stale_cutoff = (datetime.now(TZ_CN).date() - timedelta(days=3)).isoformat()
    latest_td = max(distinct_days) if distinct_days else ""
    if len(distinct_days) < 480 or latest_td < stale_cutoff:
        kline_bars = _fetch_backend_klines_daily(qsym, lsym, is_index, hist_since, limit=2500)
        if kline_bars:
            deduped = _dedup_daily_bars(deduped + kline_bars)
            distinct_days = {b["trade_date"] for b in deduped}
    if len(distinct_days) < 480 and qsym in ("HKI.HSI", "HKI.HSTECH") and _is_real_backend_transport():
        hk_fb = _fetch_hk_public_daily_fallback(qsym, lsym, hist_since)
        if hk_fb:
            deduped = _dedup_daily_bars(deduped + hk_fb)
    if deduped:
        with _MEM_LOCK:
            _DAILY_MEM[cache_key] = (time.monotonic(), deduped)
            _DAILY_DELTA_TS[cache_key] = time.monotonic()
        _write_json_cache(disk_file, deduped, ident)
        _persist_daily_bars_to_sqlite(lsym, deduped)
    return _slice(deduped)


def fetch_bars_map_for_symbols(
    symbols: list[str],
    start_date: str = "2024-05-01",
    end_date: str | None = None,
    *,
    ttl_seconds: float = 2592000.0,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch daily bars for a cross-sectional symbol universe concurrently, sharing one ~2MB on-demand cache."""
    if not is_live_remote_enabled(need_market=True) or not symbols:
        return {}
    clean_syms = list(dict.fromkeys(str(s).strip() for s in symbols if str(s).strip()))
    ident = _backend_identity()
    uni_file = _cache_dir() / "factor_universe_bars.json"
    lock_file = _cache_dir() / "factor_universe.lock"

    def _filter_map(full_map: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        for s in clean_syms:
            _, lsym, _ = resolve_symbol_pair(s)
            rows = full_map.get(lsym) or full_map.get(s) or []
            filt = [
                r for r in rows
                if r["trade_date"] >= start_date[:10] and (not end_date or r["trade_date"] <= end_date[:10])
            ]
            if filt:
                out[lsym] = filt
        return out

    with _MEM_LOCK:
        mem_hit = _FACTOR_MEM.get(ident)
        if mem_hit and time.monotonic() - mem_hit[0] < ttl_seconds:
            if all(resolve_symbol_pair(s)[1] in mem_hit[1] for s in clean_syms):
                return _filter_map(mem_hit[1])

    disk_hit = _read_json_cache(uni_file, ttl_seconds, ident)
    if isinstance(disk_hit, dict) and all(resolve_symbol_pair(s)[1] in disk_hit for s in clean_syms):
        with _MEM_LOCK:
            _FACTOR_MEM[ident] = (time.monotonic(), disk_hit)
        return _filter_map(disk_hit)

    with _file_lock(lock_file):
        disk_hit = _read_json_cache(uni_file, ttl_seconds, ident)
        merged_map: dict[str, list[dict[str, Any]]] = dict(disk_hit) if isinstance(disk_hit, dict) else {}
        missing = [s for s in clean_syms if resolve_symbol_pair(s)[1] not in merged_map]
        if missing:
            since_hist = min(start_date[:10], "2024-05-01")
            pairs = [resolve_symbol_pair(s) for s in missing]
            by_lsym_raw: dict[str, list[dict[str, Any]]] = {lsym: [] for _, lsym, _ in pairs if lsym}

            # Step 1: Fast batched pull for recent window (2026-09-20 .. today) across missing symbols
            recent_tokens: list[str] = []
            for qsym, lsym, _ in pairs:
                if qsym and qsym not in recent_tokens:
                    recent_tokens.append(qsym)
                if lsym and lsym not in recent_tokens:
                    recent_tokens.append(lsym)

            def _fetch_recent_chunk(tokens: list[str]) -> list[dict[str, Any]]:
                out_e: list[dict[str, Any]] = []
                cur = ""
                for _ in range(3):
                    params = {"type": "daily_bar", "symbol": ",".join(tokens), "since": "2026-09-20", "limit": 500}
                    if cur:
                        params["cursor"] = cur
                    try:
                        res = backend.request("/v1/records?" + urlencode(params), timeout=20)
                    except backend.BackendError:
                        break
                    items = res.get("items") or []
                    out_e.extend(items)
                    cur = res.get("next_cursor") or ""
                    if not cur or len(items) < 500:
                        break
                return out_e

            # Step 2: Parallel historical emquant qfq/none pull per symbol (fallback to local_symbol for legacy symbols)
            def _fetch_hist_one(pair: tuple[str, str, bool]) -> tuple[str, list[dict[str, Any]]]:
                qsym, lsym, is_idx = pair
                items: list[dict[str, Any]] = []
                try:
                    res = backend.request(
                        "/v1/records?" + urlencode({"type": "daily_bar", "symbol": qsym, "since": since_hist, "limit": 500}),
                        timeout=25,
                    )
                    items = res.get("items") or []
                    if len(items) < 60 and lsym and lsym != qsym:
                        res_fb = backend.request(
                            "/v1/records?" + urlencode({"type": "daily_bar", "symbol": lsym, "since": since_hist, "limit": 500}),
                            timeout=25,
                        )
                        items.extend(res_fb.get("items") or [])
                except backend.BackendError:
                    pass
                parsed_one = []
                for env in items:
                    b = _envelope_to_daily_bar(env, qsym, lsym, is_idx)
                    if b is not None:
                        parsed_one.append(b)
                return lsym, parsed_one

            recent_chunks = [recent_tokens[i : i + 24] for i in range(0, len(recent_tokens), 24)]
            with ThreadPoolExecutor(max_workers=min(14, max(4, len(pairs) + len(recent_chunks)))) as pool:
                rec_futures = [pool.submit(_fetch_recent_chunk, ch) for ch in recent_chunks]
                hist_futures = [pool.submit(_fetch_hist_one, pair) for pair in pairs if pair[0]]

                for fut in hist_futures:
                    lsym, p_list = fut.result()
                    by_lsym_raw.setdefault(lsym, []).extend(p_list)

                rec_envelopes: list[dict[str, Any]] = []
                for rfut in rec_futures:
                    rec_envelopes.extend(rfut.result())

            if rec_envelopes:
                for qsym, lsym, is_idx in pairs:
                    for env in rec_envelopes:
                        b = _envelope_to_daily_bar(env, qsym, lsym, is_idx)
                        if b is not None:
                            by_lsym_raw.setdefault(lsym, []).append(b)

            for _, lsym, _ in pairs:
                merged_map[lsym] = _dedup_daily_bars(by_lsym_raw.get(lsym) or [])

            if merged_map:
                _write_json_cache(uni_file, merged_map, ident)

        with _MEM_LOCK:
            _FACTOR_MEM[ident] = (time.monotonic(), merged_map)
        return _filter_map(merged_map)


def fetch_factor_bars_dataframe(symbols: list[str], warmup_start: str, end_date: str):
    """Return ``(df, used_syms)`` matching ``backtest_workflow._load_factor_bars_readonly`` schema & ordering."""
    import pandas as pd

    bars_map = fetch_bars_map_for_symbols(symbols, start_date=warmup_start, end_date=end_date)
    if not bars_map:
        return pd.DataFrame(), []

    records: list[dict[str, Any]] = []
    for sym in symbols:
        _, lsym, _ = resolve_symbol_pair(sym)
        rows = bars_map.get(lsym) or []
        # Sort trade_date ASC, qfq before none (exact match with Windows SQL ORDER BY)
        rows_sorted = sorted(rows, key=lambda r: (r["trade_date"], 0 if r["adjust_mode"] == "qfq" else 1))
        for r in rows_sorted:
            records.append({
                "symbol": lsym,
                "date": r["trade_date"],
                "open": r["open"],
                "high": r["high"],
                "low": r["low"],
                "close": r["close"],
                "volume": r["volume"],
                "amount": r["amount"],
                "adjust_mode": r["adjust_mode"],
            })
    if not records:
        return pd.DataFrame(), []
    df = pd.DataFrame(records)
    present = set(df["symbol"].unique())
    used_syms = [resolve_symbol_pair(s)[1] for s in symbols if resolve_symbol_pair(s)[1] in present]
    return df, used_syms


def warm_factor_universe_async() -> None:
    """Warm the 36-symbol factor universe cache once in a low-priority daemon thread on startup."""
    global _WARMUP_STARTED
    if _WARMUP_STARTED or not is_live_remote_enabled(need_market=True):
        return
    _WARMUP_STARTED = True

    def _bg():
        try:
            ensure_market_basics_hydrated()
            from . import research_pool as rpool
            pool = rpool.items()
            elig = [
                str(it.get("local_symbol") or "")
                for it in pool
                if it.get("asset_type") in ("EQUITY", "ETF")
                and it.get("provider") == "emquant"
                and not (it.get("asset_type") == "EQUITY" and str(it.get("local_symbol") or "").startswith(("688", "689", "4", "8", "92")))
            ][:36]
            if elig:
                for extra_s in ("512400", "562500", "518880", "002167", "000737", "603663"):
                    if extra_s not in elig:
                        elig.append(extra_s)
                fetch_bars_map_for_symbols(elig, start_date="2024-05-01")
            list_remote_event_graphs()
        except Exception:
            pass

    threading.Thread(target=_bg, name="on-demand-remote-warmup", daemon=True).start()


def _persist_minute_bars_to_sqlite(lsym: str, interval_minutes: int, bars: list[dict[str, Any]]) -> None:
    """Persist fetched OHLC minute bars into local SQLite ``minute_bars`` across all granularities."""
    if not lsym or not bars or not is_live_remote_enabled(need_market=True):
        return
    try:
        from contextlib import closing
        iv = int(interval_minutes or 1)
        now_iso = datetime.now(timezone.utc).isoformat()
        with closing(_connect_local_db()) as conn, conn:
            sid = _ensure_emquant_source_id(conn)
            rows_to_upsert = [
                (
                    lsym,
                    str(b["bar_time"]),
                    iv,
                    float(b["open"]),
                    float(b["high"]),
                    float(b["low"]),
                    float(b["close"]),
                    float(b["volume"]) if b.get("volume") is not None else None,
                    float(b["amount"]) if b.get("amount") is not None else None,
                    str(b.get("bar_kind") or "OHLC"),
                    sid,
                    str(b.get("captured_at") or now_iso),
                    "data_backend:persistent_cache",
                )
                for b in bars
            ]
            conn.executemany(
                """INSERT OR REPLACE INTO minute_bars(
                    asset_symbol, bar_time, interval_minutes, open, high, low, close, volume, amount, bar_kind, source_id, captured_at, raw_path
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows_to_upsert,
            )
            if iv == 60:
                agg_120: list[tuple[Any, ...]] = []
                if lsym.startswith(("HKI.", "HK.", "HKEX.", "USI.", "US.", "CRYPTO.", "FX.", "COM.")):
                    from .charting import aggregate_intraday
                    for m120 in aggregate_intraday(bars, 120, source_minutes=60, symbol=lsym):
                        agg_120.append(
                            (
                                lsym,
                                str(m120["time"]),
                                120,
                                float(m120["open"]),
                                float(m120["high"]),
                                float(m120["low"]),
                                float(m120["close"]),
                                float(m120["volume"]) if m120.get("volume") is not None else None,
                                float(m120["amount"]) if m120.get("amount") is not None else None,
                                "AGGREGATED_OHLC",
                                sid,
                                now_iso,
                                "data_backend:persistent_cache_120m",
                            )
                        )
                else:
                    buckets: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
                    for row in bars:
                        try:
                            when = datetime.fromisoformat(str(row["bar_time"]))
                        except ValueError:
                            continue
                        clock = when.hour * 60 + when.minute
                        session_start = 570 if 570 < clock <= 690 else (780 if 780 < clock <= 900 else None)
                        if session_start is None:
                            continue
                        slot = (clock - session_start - 1) // 120
                        buckets.setdefault((when.date().isoformat(), session_start, slot), []).append(row)
                    for grp in buckets.values():
                        grp.sort(key=lambda item: str(item["bar_time"]))
                        if len(grp) != 2:
                            continue
                        try:
                            t0 = datetime.fromisoformat(str(grp[0]["bar_time"]))
                            t1 = datetime.fromisoformat(str(grp[1]["bar_time"]))
                        except ValueError:
                            continue
                        if (t1 - t0).total_seconds() != 3600:
                            continue
                        vol_120 = (
                            sum(float(r["volume"]) for r in grp)
                            if all(r.get("volume") is not None for r in grp)
                            else None
                        )
                        amt_120 = (
                            sum(float(r["amount"]) for r in grp)
                            if all(r.get("amount") is not None for r in grp)
                            else None
                        )
                        agg_120.append(
                            (
                                lsym,
                                str(grp[-1]["bar_time"]),
                                120,
                                float(grp[0]["open"]),
                                max(float(r["high"]) for r in grp),
                                min(float(r["low"]) for r in grp),
                                float(grp[-1]["close"]),
                                vol_120,
                                amt_120,
                                "AGGREGATED_OHLC",
                                sid,
                                now_iso,
                                "data_backend:persistent_cache_120m",
                            )
                        )
                if agg_120:
                    conn.executemany(
                        """INSERT OR REPLACE INTO minute_bars(
                            asset_symbol, bar_time, interval_minutes, open, high, low, close, volume, amount, bar_kind, source_id, captured_at, raw_path
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        agg_120,
                    )
    except Exception:
        pass


def _normalize_cn_bar_time(raw_stamp: Any) -> str | None:
    if isinstance(raw_stamp, (int, float)) and math.isfinite(raw_stamp) and raw_stamp > 0:
        ts = float(raw_stamp) / 1000.0 if raw_stamp > 1e11 else float(raw_stamp)
        return datetime.fromtimestamp(ts, TZ_CN).isoformat()
    s = str(raw_stamp or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", s):
        s = s.replace(" ", "T") + ":00+08:00"
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", s):
        s = s.replace(" ", "T") + "+08:00"
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_CN)
        else:
            dt = dt.astimezone(TZ_CN)
        return dt.isoformat()
    except ValueError:
        return None


def _fetch_backend_klines_minute(
    qsym: str, lsym: str, iv: int, limit: int, is_index: bool
) -> list[dict[str, Any]]:
    try:
        res = backend.request(
            "/v1/market/klines?" + urlencode({"symbol": qsym, "interval": f"{iv}m", "limit": limit}),
            timeout=20,
        )
    except Exception:
        return []
    if not isinstance(res, dict):
        return []
    raw_items = res.get("bars") or res.get("klines") or res.get("rows") or res.get("items") or []
    if not isinstance(raw_items, list):
        return []
    default_src = str(res.get("source") or "emquant")
    now_iso = datetime.now(TZ_CN).isoformat()
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        p = item.get("payload") if isinstance(item.get("payload"), dict) else item
        dt_cn = _normalize_cn_bar_time(
            p.get("bar_time") or p.get("time") or p.get("eob") or p.get("datetime") or item.get("event_time")
        )
        if not dt_cn:
            continue
        o, h, l, c = p.get("open"), p.get("high"), p.get("low"), p.get("close")
        if None in (o, h, l, c):
            continue
        try:
            of, hf, lf, cf = float(o), float(h), float(l), float(c)
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
            continue
        if not is_index and lsym == "000001" and cf > 500.0:
            continue
        src_raw = item.get("source") or p.get("source")
        src_name = str(src_raw.get("name") if isinstance(src_raw, dict) else (src_raw or default_src))
        out.append(
            {
                "bar_time": dt_cn,
                "interval_minutes": iv,
                "open": of,
                "high": hf,
                "low": lf,
                "close": cf,
                "volume": float(p["volume"]) if p.get("volume") is not None else None,
                "amount": float(p["amount"]) if p.get("amount") is not None else None,
                "bar_kind": "OHLC",
                "source": "emquant" if src_name == "emquant" else src_name,
                "captured_at": str(item.get("acquired_at") or p.get("captured_at") or now_iso),
            }
        )
    return out


def _fetch_public_minute_fallback(qsym: str, lsym: str, iv: int, limit: int) -> list[dict[str, Any]]:
    """Fallback public minute bars when Data Backend ``/v1/market/klines`` is 404/unavailable."""
    import requests
    now_iso = datetime.now(TZ_CN).isoformat()
    em_secids = {
        "HKI.HSI": "100.HSI",
        "HKI.HSTECH": "124.HSTECH",
        "BJSE.899050": "0.899050",
        "USI.DJI": "100.DJIA",
        "USI.GSPC": "100.SPX",
        "USI.IXIC": "100.NDX",
        "SHSE.000001": "1.000001",
        "SZSE.399001": "0.399001",
        "SZSE.399006": "0.399006",
        "SHSE.000688": "1.000688",
        "SHSE.000300": "1.000300",
    }
    secid = em_secids.get(qsym)
    if not secid and re.fullmatch(r"SHSE\.[0-9]{6}", qsym):
        secid = f"1.{qsym.split('.')[1]}"
    elif not secid and re.fullmatch(r"(?:SZSE|BJSE)\.[0-9]{6}", qsym):
        secid = f"0.{qsym.split('.')[1]}"

    # 1) Coinbase Exchange public candles for CRYPTO.*
    if qsym in ("CRYPTO.BTCUSD", "CRYPTO.ETHUSD"):
        product = "BTC-USD" if qsym == "CRYPTO.BTCUSD" else "ETH-USD"
        gran_map = {1: 60, 5: 300, 15: 900, 60: 3600}
        src_iv = iv if iv in gran_map else (15 if iv == 30 else 60)
        gran = gran_map.get(src_iv, 300)
        try:
            cb_resp = requests.get(
                f"https://api.exchange.coinbase.com/products/{product}/candles",
                params={"granularity": gran},
                headers={"User-Agent": "RoofTop/1.0"},
                timeout=(5, 10),
            )
            if cb_resp.status_code == 200 and isinstance(cb_resp.json(), list):
                raw_cb: list[dict[str, Any]] = []
                for row in cb_resp.json():
                    if not isinstance(row, list) or len(row) < 6:
                        continue
                    dt_cn = datetime.fromtimestamp(float(row[0]) + gran, TZ_CN).isoformat()
                    raw_cb.append(
                        {
                            "bar_time": dt_cn,
                            "interval_minutes": src_iv,
                            "open": float(row[3]),
                            "high": float(row[2]),
                            "low": float(row[1]),
                            "close": float(row[4]),
                            "volume": float(row[5]),
                            "amount": None,
                            "bar_kind": "OHLC",
                            "source": "pool_coinbase",
                            "captured_at": now_iso,
                        }
                    )
                raw_cb.sort(key=lambda r: r["bar_time"])
                if src_iv != iv and raw_cb:
                    from .charting import aggregate_intraday
                    agg = aggregate_intraday(raw_cb, iv, source_minutes=src_iv, symbol=lsym)
                    return [
                        {**m, "bar_time": m["time"], "interval_minutes": iv, "bar_kind": "AGGREGATED_OHLC", "source": "pool_coinbase", "captured_at": now_iso}
                        for m in agg
                    ][-limit:]
                if raw_cb:
                    return raw_cb[-limit:]
        except Exception:
            pass

    # 2) Eastmoney kline/trends2 public intraday feed for HK / CN / US indices & equities
    if secid:
        try:
            if iv == 1:
                tr_resp = requests.get(
                    "https://push2his.eastmoney.com/api/qt/stock/trends2/get",
                    params={
                        "secid": secid,
                        "ndays": "5",
                        "iscr": "0",
                        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8",
                        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
                    },
                    headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
                    timeout=(5, 10),
                )
                if tr_resp.status_code == 200:
                    data = (tr_resp.json() or {}).get("data") or {}
                    out_1m: list[dict[str, Any]] = []
                    for line in data.get("trends") or []:
                        parts = str(line).split(",")
                        if len(parts) < 7:
                            continue
                        dt_cn = _normalize_cn_bar_time(parts[0])
                        if not dt_cn:
                            continue
                        try:
                            of, cf, hf, lf = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                            vol = float(parts[5]) if parts[5] else None
                            amt = float(parts[6]) if parts[6] else None
                        except (TypeError, ValueError):
                            continue
                        if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
                            continue
                        out_1m.append(
                            {
                                "bar_time": dt_cn,
                                "interval_minutes": 1,
                                "open": of,
                                "high": hf,
                                "low": lf,
                                "close": cf,
                                "volume": vol,
                                "amount": amt,
                                "bar_kind": "OHLC",
                                "source": "eastmoney",
                                "captured_at": now_iso,
                            }
                        )
                    if out_1m:
                        return out_1m[-limit:]
            elif iv in (5, 15, 30, 60):
                kl_resp = requests.get(
                    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
                    params={
                        "secid": secid,
                        "klt": str(iv),
                        "fqt": "0",
                        "beg": "0",
                        "end": "20500101",
                        "lmt": str(min(max(limit, 500), 2500)),
                        "fields1": "f1,f2,f3,f4,f5,f6",
                        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
                    },
                    headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
                    timeout=(5, 10),
                )
                if kl_resp.status_code == 200:
                    data = (kl_resp.json() or {}).get("data") or {}
                    out_km: list[dict[str, Any]] = []
                    for line in data.get("klines") or []:
                        parts = str(line).split(",")
                        if len(parts) < 6:
                            continue
                        dt_cn = _normalize_cn_bar_time(parts[0])
                        if not dt_cn:
                            continue
                        try:
                            of, cf, hf, lf = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                            vol = float(parts[5]) if parts[5] else None
                            amt = float(parts[6]) if len(parts) > 6 and parts[6] else None
                        except (TypeError, ValueError):
                            continue
                        if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
                            continue
                        out_km.append(
                            {
                                "bar_time": dt_cn,
                                "interval_minutes": iv,
                                "open": of,
                                "high": hf,
                                "low": lf,
                                "close": cf,
                                "volume": vol,
                                "amount": amt,
                                "bar_kind": "OHLC",
                                "source": "eastmoney",
                                "captured_at": now_iso,
                            }
                        )
                    if out_km:
                        return out_km[-limit:]
        except Exception:
            pass
    return []


def fetch_symbol_minute_bars(
    symbol: str,
    *,
    interval_minutes: int = 1,
    limit: int = 1500,
    ttl_seconds: float = 15.0,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Fetch recent multi-granularity minute bars (1m/5m/15m/30m/60m) on demand and persist locally."""
    if not is_live_remote_enabled(need_market=True):
        return []
    iv = int(interval_minutes or 1)
    qsym, lsym, is_index = resolve_symbol_pair(symbol)
    if not qsym:
        return []

    ident = _backend_identity()
    cache_key = f"{ident}:{qsym}:m{iv}"
    now_m = time.monotonic()
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", qsym)
    disk_file = _cache_dir() / "minute_bars" / f"{safe_name}_{iv}m.json"

    if not force:
        with _MEM_LOCK:
            hit = _MINUTE_MEM.get(cache_key)
            if hit and now_m - hit[0] < ttl_seconds:
                return hit[1][-limit:]

        cached = _read_json_cache(disk_file, ttl_seconds, ident)
        if isinstance(cached, list) and cached:
            with _MEM_LOCK:
                _MINUTE_MEM[cache_key] = (now_m, cached)
            return cached[-limit:]

    by_time: dict[str, dict[str, Any]] = {}
    sym_param = f"{qsym},{lsym}" if qsym != lsym else qsym
    offsets = [0, 500, 1000, 1500, 2000] if limit > 500 else [0]

    def _fetch_minute_offset_page(off: int) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "type": "minute_bar",
            "symbol": sym_param,
            "interval_minutes": str(iv),
            "limit": 500,
        }
        if off > 0:
            params["cursor"] = base64.urlsafe_b64encode(f"offset:{off}".encode("ascii")).decode("ascii")
        try:
            res = backend.request("/v1/records?" + urlencode(params), timeout=20)
            return res.get("items") or []
        except Exception:
            return []

    # 1) Multi-page minute_bar records from /v1/records
    envelopes: list[dict[str, Any]] = []
    if len(offsets) == 1:
        envelopes.extend(_fetch_minute_offset_page(0))
    else:
        with ThreadPoolExecutor(max_workers=len(offsets)) as pool:
            for part in pool.map(_fetch_minute_offset_page, offsets):
                envelopes.extend(part)

    for env in envelopes:
        p = env.get("payload") or {}
        raw_qsym = str(p.get("qualified_symbol") or "").strip().upper()
        raw_asym = str(p.get("asset_symbol") or p.get("symbol") or "").strip().upper()
        if raw_qsym and raw_qsym != qsym:
            if not (qsym.startswith("US.") and raw_qsym == qsym[3:]):
                continue
        elif not raw_qsym and raw_asym and raw_asym not in (qsym, lsym, qsym[3:] if qsym.startswith("US.") else ""):
            continue
        if p.get("interval_minutes") is not None:
            try:
                if int(p["interval_minutes"]) != iv:
                    continue
            except (TypeError, ValueError):
                continue
        raw_stamp = str(p.get("bar_time") or p.get("eob") or env.get("event_time") or "")
        dt_cn = _normalize_cn_bar_time(raw_stamp)
        if not dt_cn:
            continue
        o, h, l, c = p.get("open"), p.get("high"), p.get("low"), p.get("close")
        if None in (o, h, l, c):
            continue
        try:
            of, hf, lf, cf = float(o), float(h), float(l), float(c)
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) and x > 0 for x in (of, hf, lf, cf)):
            continue
        if not is_index and lsym == "000001" and cf > 500.0:
            continue
        src_name = str((env.get("source") or {}).get("name") or "emquant")
        by_time[dt_cn] = {
            "bar_time": dt_cn,
            "interval_minutes": iv,
            "open": of,
            "high": hf,
            "low": lf,
            "close": cf,
            "volume": float(p["volume"]) if p.get("volume") is not None else None,
            "amount": float(p["amount"]) if p.get("amount") is not None else None,
            "bar_kind": "OHLC",
            "source": "emquant" if src_name == "emquant" else src_name,
            "captured_at": str(env.get("acquired_at") or dt_cn),
        }

    # 2) Live intraday 1-minute stream for SHSE/SZSE/BJSE instruments
    if iv == 1 and re.fullmatch(r"(?:SHSE|SZSE|BJSE)\.[0-9]{6}", qsym):
        now_cn = datetime.now(TZ_CN)
        start_cn = now_cn - timedelta(days=5)
        try:
            live_res = backend.request(
                "/v1/market/live?"
                + urlencode({
                    "symbols": qsym,
                    "kind": "minutes",
                    "start": start_cn.isoformat(),
                    "end": now_cn.isoformat(),
                }),
                timeout=10,
            )
            for row in live_res.get("rows") or []:
                raw_eob = str(row.get("eob") or row.get("bar_time") or "")
                dt_cn = _normalize_cn_bar_time(raw_eob)
                if not dt_cn:
                    continue
                by_time[dt_cn] = {
                    "bar_time": dt_cn,
                    "interval_minutes": 1,
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]) if row.get("volume") is not None else None,
                    "amount": float(row["amount"]) if row.get("amount") is not None else None,
                    "bar_kind": "OHLC",
                    "source": "emquant",
                    "captured_at": now_cn.isoformat(),
                }
        except Exception:
            pass

    # 3) Data Backend /v1/market/klines multi-granularity endpoint (HKI.*, USI.*, US.*, CRYPTO.*, BJSE.*, CN)
    stale_min_cutoff = (datetime.now(TZ_CN).date() - timedelta(days=2)).isoformat()
    latest_bt_date = max(by_time.keys())[:10] if by_time else ""
    if len(by_time) < 60 or latest_bt_date < stale_min_cutoff:
        for kb in _fetch_backend_klines_minute(qsym, lsym, iv, limit, is_index):
            by_time[kb["bar_time"]] = kb

    # 4) Client-side public intraday fallback when /v1/market/klines is 404/empty on older backends
    if len(by_time) < 30 and _is_real_backend_transport():
        for pb in _fetch_public_minute_fallback(qsym, lsym, iv, limit):
            by_time.setdefault(pb["bar_time"], pb)

    sorted_bars = [by_time[k] for k in sorted(by_time.keys())]
    if sorted_bars:
        with _MEM_LOCK:
            _MINUTE_MEM[cache_key] = (time.monotonic(), sorted_bars)
        _write_json_cache(disk_file, sorted_bars, ident)
        _persist_minute_bars_to_sqlite(lsym, iv, sorted_bars)
    return sorted_bars[-limit:]


def _three_years_ago_iso() -> str:
    from .data_requirements import local_today, start_date
    return start_date("daily", local_today()).isoformat()


def _hydrate_fund_nav_from_backend(symbol: str, *, start_date: str | None = None) -> int:
    """Fetch up to 3 pages of ``fund_nav`` records from the Data Backend and persist to ``fund_nav_observations``."""
    if not is_live_remote_enabled(need_market=True):
        return 0
    sym = str(symbol or "").strip().upper()
    if not sym:
        return 0
    since_cut = (start_date or _three_years_ago_iso())[:10]
    now_iso = datetime.now(timezone.utc).isoformat()
    parsed_by_date: dict[str, tuple[float, float | None, str]] = {}
    cur = ""
    for page_idx in range(3):
        params: dict[str, Any] = {
            "type": "fund_nav",
            "symbol": sym,
            "since": since_cut,
            "limit": 500,
        }
        if cur:
            params["cursor"] = cur
        try:
            res = backend.request("/v1/records?" + urlencode(params), timeout=20)
        except backend.BackendError:
            break
        items = res.get("items") or []
        for env in items:
            p = env.get("payload") or {}
            nav_date = str(
                p.get("nav_date")
                or p.get("trade_date")
                or p.get("净值日期")
                or env.get("event_time")
                or ""
            )[:10]
            if len(nav_date) != 10:
                continue
            raw_unit = (
                p.get("unit_nav")
                if p.get("unit_nav") is not None
                else (p.get("value") if p.get("value") is not None else p.get("单位净值"))
            )
            if raw_unit is None:
                continue
            try:
                unit_nav = float(raw_unit)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(unit_nav) or unit_nav <= 0:
                continue
            raw_accum = p.get("accum_nav") if p.get("accum_nav") is not None else p.get("累计净值")
            accum_nav: float | None = None
            if raw_accum is not None:
                try:
                    af = float(raw_accum)
                    if math.isfinite(af):
                        accum_nav = af
                except (TypeError, ValueError):
                    pass
            obs_at = str(env.get("acquired_at") or p.get("observed_at") or now_iso)
            parsed_by_date[nav_date] = (unit_nav, accum_nav, obs_at)
        next_cur = str(res.get("next_cursor") or "")
        if next_cur and next_cur != cur:
            cur = next_cur
        elif len(items) >= 500:
            cur = base64.urlsafe_b64encode(f"offset:{(page_idx + 1) * 500}".encode("ascii")).decode("ascii")
        else:
            break

    if not parsed_by_date:
        return 0

    try:
        from contextlib import closing
        with closing(_connect_local_db()) as conn, conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS fund_nav_observations (
                  symbol TEXT NOT NULL, nav_date TEXT NOT NULL,
                  unit_nav REAL NOT NULL, accum_nav REAL,
                  source_id INTEGER NOT NULL DEFAULT 1,
                  observed_at TEXT NOT NULL DEFAULT '',
                  raw_path TEXT NOT NULL DEFAULT 'data_backend:fund_nav',
                  PRIMARY KEY(symbol, nav_date, source_id)
                )"""
            )
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(fund_nav_observations)").fetchall()}
            if "accum_nav" in cols and "source_id" in cols:
                sid = _ensure_emquant_source_id(conn)
                conn.executemany(
                    """INSERT OR REPLACE INTO fund_nav_observations(
                        symbol, nav_date, unit_nav, accum_nav, source_id, observed_at, raw_path
                    ) VALUES (?,?,?,?,?,?,?)""",
                    [
                        (sym, nd, u_val, a_val, sid, obs_at, "data_backend:fund_nav")
                        for nd, (u_val, a_val, obs_at) in sorted(parsed_by_date.items())
                    ],
                )
            else:
                conn.executemany(
                    """INSERT OR REPLACE INTO fund_nav_observations(
                        symbol, nav_date, unit_nav, observed_at, raw_path
                    ) VALUES (?,?,?,?,?)""",
                    [
                        (sym, nd, u_val, obs_at, "data_backend:fund_nav")
                        for nd, (u_val, _a_val, obs_at) in sorted(parsed_by_date.items())
                    ],
                )
    except Exception:
        return 0
    return len(parsed_by_date)


def _hydrate_symbol_intraday_granularities_bg(
    symbol: str,
    local_symbol: str,
    *,
    poll_interval_seconds: float = 3.0,
    timeout_seconds: float = 180.0,
) -> dict[str, Any]:
    """Poll ``GET /v1/domain/research-pool/status`` until backfill finishes, then warm 60m/30m/15m/5m/1m."""
    if not is_live_remote_enabled(need_market=True):
        return {"hydrated": False, "reason": "offline_or_isolated"}
    sym = str(symbol or "").strip().upper()
    lsym = str(local_symbol or sym).strip()
    deadline = time.monotonic() + max(0.0, float(timeout_seconds))
    last_job_status = ""
    attempt = 0
    try:
        while is_live_remote_enabled(need_market=True):
            try:
                status_res = backend.request(
                    "/v1/domain/research-pool/status?" + urlencode({"symbol": sym}),
                    timeout=15,
                )
            except backend.BackendError as exc:
                if getattr(exc, "code", "") == "HTTP_404":
                    break
                status_res = {}
            except Exception:
                status_res = {}

            job = status_res.get("job") if isinstance(status_res, dict) else None
            if isinstance(job, dict):
                last_job_status = str(job.get("status") or "").strip().lower()
                if last_job_status in ("succeeded", "partial", "completed", "ready"):
                    break
                if last_job_status in ("failed", "cancelled", "timed_out", "interrupted"):
                    break
            elif isinstance(status_res, dict) and status_res:
                top_st = str(status_res.get("status") or "").strip().lower()
                last_job_status = top_st or "ready"
                if status_res.get("ready") is True or top_st in ("succeeded", "partial", "completed", "ready", "idle", "ok") or job is None:
                    break

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            attempt += 1
            if poll_interval_seconds > 0:
                time.sleep(min(poll_interval_seconds, remaining))

        if not is_live_remote_enabled(need_market=True):
            return {"hydrated": False, "reason": "offline_or_isolated"}

        # Ensure daily bars are also refreshed if initial synchronous fetch ran before backfill finished
        try:
            from contextlib import closing
            with closing(_connect_local_db()) as conn:
                daily_cnt = int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT trade_date) FROM market_daily_bars WHERE asset_symbol=? AND adjust_mode='none'",
                        (lsym,),
                    ).fetchone()[0]
                )
            if daily_cnt < 60:
                _invalidate_symbol_daily_cache(sym)
                fetch_symbol_daily_bars(sym, start_date=_three_years_ago_iso())
        except Exception:
            pass

        warmed: dict[int, int] = {}
        for iv in (60, 30, 15, 5, 1):
            if not is_live_remote_enabled(need_market=True):
                break
            rows = fetch_symbol_minute_bars(sym, interval_minutes=iv, limit=2500, force=True)
            warmed[iv] = len(rows)

        try:
            from . import coverage_audit, data_sync
            data_sync.invalidate_status_cache()
            coverage_audit.invalidate_audit_cache()
        except Exception:
            pass
        return {"hydrated": True, "job_status": last_job_status, "warmed": warmed}
    finally:
        with _MEM_LOCK:
            _ONBOARD_BG_INFLIGHT.discard(sym)


def onboard_research_pool_item(row: dict[str, Any]) -> dict[str, Any]:
    """Ensure ``row`` is supported in the Data Backend and hydrate 3-year multi-granularity data locally."""
    if not is_live_remote_enabled(need_market=True):
        return {"onboarded": False, "reason": "offline_or_isolated"}

    symbol = str(row.get("symbol") or "").strip().upper()
    local_symbol = str(row.get("local_symbol") or symbol).strip()
    asset_type = str(row.get("asset_type") or "EQUITY").strip().upper()
    provider = str(row.get("provider") or "").strip()
    group = str(row.get("group") or "").strip()
    cur_name = str(row.get("name") or "").strip()

    ensure_res = backend.request(
        "/v1/domain/research-pool/ensure",
        body={
            "symbol": symbol,
            "local_symbol": local_symbol,
            "name": cur_name,
            "asset_type": asset_type,
            "provider": provider,
            "group": group,
        },
        timeout=90,
    )
    if not isinstance(ensure_res, dict):
        ensure_res = {}

    # Update local research_pool.item_json and assets.name if backend resolved a real display name
    resolved_item = ensure_res.get("item") if isinstance(ensure_res.get("item"), dict) else {}
    resolved_name = str(resolved_item.get("name") or ensure_res.get("name") or "").strip()[:100]
    bare_tail = symbol.split(".", 1)[-1].upper()
    placeholder_names = {"", symbol.upper(), local_symbol.upper(), bare_tail}
    if resolved_name and resolved_name.upper() not in placeholder_names and cur_name.upper() in placeholder_names:
        row["name"] = resolved_name
        cur_name = resolved_name
        try:
            from contextlib import closing
            with closing(_connect_local_db()) as conn, conn:
                rp_row = conn.execute("SELECT item_json FROM research_pool WHERE symbol=?", (symbol,)).fetchone()
                if rp_row and rp_row[0]:
                    item_dict = json.loads(rp_row[0])
                    if isinstance(item_dict, dict):
                        item_dict["name"] = resolved_name
                        conn.execute(
                            "UPDATE research_pool SET item_json=? WHERE symbol=?",
                            (json.dumps(item_dict, ensure_ascii=False), symbol),
                        )
                conn.execute("UPDATE assets SET name=? WHERE symbol=?", (resolved_name, local_symbol))
                conn.execute(
                    "UPDATE market_watchlist SET name=? WHERE symbol=? AND UPPER(name) IN (?, ?, ?)",
                    (resolved_name, symbol, symbol.upper(), local_symbol.upper(), bare_tail),
                )
        except Exception:
            pass

    # Immediately hydrate 3-year daily / fund NAV series into local SQLite
    three_years_ago = _three_years_ago_iso()
    daily_rows_hydrated = 0
    if asset_type == "FUND" or provider == "fund_nav" or symbol.startswith("FUND."):
        daily_rows_hydrated = _hydrate_fund_nav_from_backend(symbol, start_date=three_years_ago)
    elif asset_type in ("EQUITY", "ETF", "INDEX", "BOND") or symbol.startswith("US."):
        _invalidate_symbol_daily_cache(symbol)
        bars = fetch_symbol_daily_bars(symbol, start_date=three_years_ago)
        daily_rows_hydrated = len({b["trade_date"] for b in bars})

    # Spawn background daemon thread to poll status & warm 60m/30m/15m/5m/1m minute bars
    intraday_scheduled = False
    if asset_type != "FUND" and provider != "fund_nav" and not symbol.startswith("FUND.") and _can_spawn_bg_thread():
        should_spawn = False
        with _MEM_LOCK:
            if symbol not in _ONBOARD_BG_INFLIGHT:
                _ONBOARD_BG_INFLIGHT.add(symbol)
                should_spawn = True
        if should_spawn:
            intraday_scheduled = True
            threading.Thread(
                target=_hydrate_symbol_intraday_granularities_bg,
                args=(symbol, local_symbol),
                name=f"onboard-intraday-{local_symbol}",
                daemon=True,
            ).start()

    try:
        from . import coverage_audit, data_sync
        data_sync.invalidate_status_cache()
        coverage_audit.invalidate_audit_cache()
    except Exception:
        pass

    added_to_universe = bool(ensure_res["added_to_universe"]) if "added_to_universe" in ensure_res else True
    backfill_started = (
        bool(ensure_res["backfill_started"])
        if "backfill_started" in ensure_res
        else bool(ensure_res.get("job_id") or ensure_res.get("job") or intraday_scheduled)
    )
    out: dict[str, Any] = {
        k: v for k, v in ensure_res.items() if k not in ("item",)
    }
    out.update({
        "onboarded": True,
        "symbol": symbol,
        "local_symbol": local_symbol,
        "name": cur_name,
        "added_to_universe": added_to_universe,
        "backfill_started": backfill_started,
        "daily_rows_hydrated": daily_rows_hydrated,
        "intraday_hydration_scheduled": intraday_scheduled,
    })
    return out


def refresh_live_quotes_throttled(ttl_seconds: float = 4.0, failure_backoff_seconds: float = 4.0) -> None:
    """Refresh live quotes into SQLite ``quote_snapshots`` at most once per ``ttl_seconds``."""
    if not is_live_remote_enabled(need_market=True):
        return
    now_m = time.monotonic()
    if now_m - float(_LIVE_QUOTE_THROTTLE["ts"]) < ttl_seconds:
        return
    if not _LIVE_QUOTE_LOCK.acquire(blocking=False):
        return
    try:
        if time.monotonic() - float(_LIVE_QUOTE_THROTTLE["ts"]) < ttl_seconds:
            return
        from .remote_market import refresh_live_quotes
        try:
            refresh_live_quotes(timeout=12.0, overview_only=True)
        except TypeError:
            refresh_live_quotes(timeout=12.0)
        _LIVE_QUOTE_THROTTLE["ts"] = time.monotonic()
        _LIVE_QUOTE_THROTTLE["ok"] = True
    except Exception:
        err_m = time.monotonic()
        _LIVE_QUOTE_THROTTLE["err_at"] = err_m
        _LIVE_QUOTE_THROTTLE["ok"] = False
        _LIVE_QUOTE_THROTTLE["ts"] = err_m - ttl_seconds + max(ttl_seconds, failure_backoff_seconds)
    finally:
        _LIVE_QUOTE_LOCK.release()


def _can_spawn_bg_thread() -> bool:
    return getattr(threading.Thread, "__module__", "") == "threading"


def refresh_live_quotes_async(ttl_seconds: float = 4.0, failure_backoff_seconds: float = 4.0) -> None:
    """Trigger ``refresh_live_quotes_throttled`` in a background thread without blocking HTTP readers."""
    if not _can_spawn_bg_thread() or not is_live_remote_enabled(need_market=True):
        return
    if time.monotonic() - float(_LIVE_QUOTE_THROTTLE["ts"]) < ttl_seconds:
        return
    with _MEM_LOCK:
        if _LIVE_QUOTE_THROTTLE.get("bg_running"):
            return
        _LIVE_QUOTE_THROTTLE["bg_running"] = True

    def _bg() -> None:
        try:
            refresh_live_quotes_throttled(ttl_seconds=ttl_seconds, failure_backoff_seconds=failure_backoff_seconds)
        finally:
            with _MEM_LOCK:
                _LIVE_QUOTE_THROTTLE["bg_running"] = False

    threading.Thread(target=_bg, name="live-quotes-async", daemon=True).start()


def remote_live_status_warning() -> tuple[str | None, bool]:
    """Return ``(warning_text, remote_offline)`` when live remote market mode is enabled."""
    if not is_live_remote_enabled(need_market=True):
        return None, False
    unreachable = bool(hasattr(backend, "is_recently_unreachable") and backend.is_recently_unreachable())
    if unreachable:
        return "远端数据后端暂不可达（后台正自动重连 P2P 隧道），当前显示本地缓存行情快照。", True
    return "", False


def _normalize_remote_event_graph_envelope(env: dict[str, Any], index_offset: int) -> dict[str, Any] | None:
    p = env.get("payload") or {}
    if not isinstance(p, dict):
        return None
    raw_graph = p.get("graph") if isinstance(p.get("graph"), dict) else p
    graph_key = str(raw_graph.get("graph_key") or p.get("graph_key") or "").strip()
    title = str(raw_graph.get("title") or p.get("title") or graph_key).strip()
    if not graph_key or not title:
        return None

    pub = p.get("application_publication") if isinstance(p.get("application_publication"), dict) else {}
    pub_id = pub.get("graph_id")
    if isinstance(pub_id, int) and 1 <= pub_id < 9000:
        virtual_id = 10000 + pub_id
    else:
        digest_num = int(hashlib.sha256(graph_key.encode("utf-8")).hexdigest()[:6], 16) % 8000
        virtual_id = 11000 + digest_num + index_offset

    acq = str(env.get("acquired_at") or env.get("event_time") or datetime.now(timezone.utc).isoformat())
    forecast_as_of = str(raw_graph.get("forecast_as_of") or p.get("forecast_as_of") or acq)
    status_val = str(
        raw_graph.get("status")
        or p.get("status")
        or raw_graph.get("forecast_status")
        or p.get("forecast_status")
        or "CONDITIONAL_FORECAST"
    )

    graph_meta: dict[str, Any] = {
        "id": virtual_id,
        "pub_id": pub_id if isinstance(pub_id, int) else None,
        "graph_key": graph_key,
        "title": title,
        "thesis": str(raw_graph.get("thesis") or p.get("thesis") or ""),
        "status": status_val,
        "created_at": forecast_as_of,
        "updated_at": acq,
        "record_id": env.get("record_id"),
        "storage": "remote_on_demand",
    }
    for extra_key in (
        "mode",
        "forecast_as_of",
        "horizon_end",
        "coverage",
        "scenario_count",
        "forecast_status",
        "typed_model_count",
        "typed_domain_counts",
        "typed_models",
        "projection_scope",
        "verification_status",
        "methodology_record_id",
        "developer_review",
        "publication_current_coverage",
        "publication_mode",
        "published_at",
        "theater_labels",
        "theater_descriptions",
        "impact_labels",
        "price_curves",
    ):
        val = raw_graph.get(extra_key) if extra_key in raw_graph else p.get(extra_key)
        if val is not None:
            graph_meta[extra_key] = val

    raw_nodes = p.get("nodes") if isinstance(p.get("nodes"), list) else []
    raw_edges = p.get("edges") if isinstance(p.get("edges"), list) else []

    nodes_out: list[dict[str, Any]] = []
    node_key_to_id: dict[str, int] = {}
    loaded_count = 0
    for idx, n in enumerate(raw_nodes, start=1):
        if not isinstance(n, dict):
            continue
        n_key = str(n.get("node_key") or f"node-{idx}").strip()
        n_id = idx
        node_key_to_id[n_key] = n_id
        props = n.get("properties") if isinstance(n.get("properties"), dict) else {}
        if not props and isinstance(n.get("properties_json"), str):
            try:
                props = json.loads(n["properties_json"])
            except ValueError:
                props = {}
        body_text = str(props.get("body") or props.get("summary") or props.get("quote") or "").strip()
        node_obj: dict[str, Any] = {
            "id": n_id,
            "graph_id": virtual_id,
            "node_key": n_key,
            "node_type": str(n.get("node_type") or "EVENT"),
            "label": str(n.get("label") or n_key),
            "fact_opinion": str(n.get("fact_opinion") or "待验证假设"),
            "properties_json": json.dumps(props, ensure_ascii=False, sort_keys=True),
            "relational_ref": n.get("relational_ref"),
            "source_url": n.get("source_url"),
            "observed_at": n.get("observed_at") or forecast_as_of,
        }
        if body_text:
            node_obj["content"] = body_text
            node_obj["publisher"] = props.get("source_name")
            node_obj["published_at"] = props.get("published_at") or n.get("observed_at")
            node_obj["source_content_status"] = "backend"
            loaded_count += 1
        nodes_out.append(node_obj)

    edges_out: list[dict[str, Any]] = []
    for e_idx, e in enumerate(raw_edges, start=1):
        if not isinstance(e, dict):
            continue
        from_id = e.get("from_node_id")
        to_id = e.get("to_node_id")
        if from_id is None:
            from_id = node_key_to_id.get(str(e.get("from") or ""))
        if to_id is None:
            to_id = node_key_to_id.get(str(e.get("to") or ""))
        if from_id is None or to_id is None:
            continue
        e_props = e.get("properties") if isinstance(e.get("properties"), dict) else {}
        if not e_props and isinstance(e.get("properties_json"), str):
            try:
                e_props = json.loads(e["properties_json"])
            except ValueError:
                e_props = {}
        edges_out.append({
            "id": e_idx,
            "graph_id": virtual_id,
            "from_node_id": int(from_id),
            "to_node_id": int(to_id),
            "relation_type": str(e.get("relation_type") or "RELATES_TO"),
            "confidence": float(e.get("confidence", 0.5)),
            "properties_json": json.dumps(e_props, ensure_ascii=False, sort_keys=True),
        })

    graph_meta["source_content"] = {
        "backend_loaded": loaded_count,
        "unavailable": 0,
        "changed": 0,
    }
    return {"graph": graph_meta, "nodes": nodes_out, "edges": edges_out}


_EVENT_GRAPH_SHARD_BOUNDS = sorted(
    [""]
    + [f"event-graph:{c}" for c in "123456789abcdefg"]
    + [f"event-graph:{sub}" for sub in ("1a", "24b", "25", "28", "38", "69", "6a")]
) + ["~"]


def _event_graph_item_path(graph_id: int) -> Path:
    return _cache_dir() / "event_graph_items" / f"{int(graph_id)}.json.gz"


def _write_gzip_bundle(graph_id: int, bundle: dict[str, Any], identity: str) -> None:
    path = _event_graph_item_path(graph_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
        raw = json.dumps(
            {"identity": identity, "saved_at": time.time(), "payload": bundle},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        tmp.write_bytes(gzip.compress(raw, compresslevel=6))
        os.replace(tmp, path)
    except OSError:
        pass


def _read_gzip_bundle(graph_id: int, max_age_seconds: float, identity: str) -> dict[str, Any] | None:
    path = _event_graph_item_path(graph_id)
    try:
        if not path.is_file():
            return None
        data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        if not _identity_matches(data.get("identity"), identity):
            return None
        if time.time() - float(data.get("saved_at", 0.0)) > max_age_seconds:
            return None
        payload = data.get("payload")
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, TypeError, EOFError):
        return None


def _bundle_to_index_entry(bundle: dict[str, Any]) -> dict[str, Any]:
    g = bundle["graph"]
    return {
        "id": int(g["id"]),
        "pub_id": g.get("pub_id"),
        "record_id": g.get("record_id"),
        "graph_key": g["graph_key"],
        "title": g["title"],
        "thesis": g.get("thesis", ""),
        "status": g.get("status", "CONDITIONAL_FORECAST"),
        "created_at": g.get("created_at"),
        "updated_at": g.get("updated_at"),
        "forecast_as_of": g.get("forecast_as_of"),
        "horizon_end": g.get("horizon_end"),
        "mode": g.get("mode"),
        "node_count": len(bundle.get("nodes") or []),
        "edge_count": len(bundle.get("edges") or []),
    }


def _sort_event_graph_index(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _rank(item: dict[str, Any]) -> tuple[int, int, str]:
        gid = int(item.get("id") or 0)
        pub = int(item.get("pub_id") or 0)
        if gid == 10029:
            return (0, -999999, "")
        if gid == 10030:
            return (0, -999998, "")
        return (1, -pub if pub else -gid, str(item.get("updated_at") or ""))

    dedup: dict[str, dict[str, Any]] = {}
    for e in entries:
        key = str(e.get("graph_key") or e.get("record_id") or e.get("id") or "")
        if key:
            dedup[key] = e
    return sorted(dedup.values(), key=_rank)


_EVENT_GRAPH_WAITERS: list[threading.Event] = []


def _signal_event_graph_waiters() -> None:
    with _MEM_LOCK:
        waiters = list(_EVENT_GRAPH_WAITERS)
        _EVENT_GRAPH_WAITERS.clear()
    for ev in waiters:
        ev.set()


def _start_event_graph_shard_scan(ident: str, ready_event: threading.Event | None = None, *, force: bool = False) -> None:
    with _MEM_LOCK:
        if ready_event is not None:
            _EVENT_GRAPH_WAITERS.append(ready_event)
        if _EVENT_GRAPH_MEM.get("bg_fetching"):
            return
        _EVENT_GRAPH_MEM["bg_fetching"] = True

    def _runner() -> None:
        index_file = _cache_dir() / "event_graphs_index.json"
        scan_lock = _cache_dir() / "event_graphs_scan.lock"
        try:
            with _file_lock(scan_lock):
                if not force:
                    fresh = _read_json_cache(index_file, 600.0, ident)
                    if isinstance(fresh, list) and len(fresh) >= 14:
                        with _MEM_LOCK:
                            _EVENT_GRAPH_MEM.update(ts=time.monotonic(), identity=ident, items=fresh)
                        _signal_event_graph_waiters()
                        return

                existing = _read_json_cache(index_file, 30 * 86400.0, ident)
                by_key: dict[str, dict[str, Any]] = {}
                if isinstance(existing, list):
                    for row in existing:
                        if isinstance(row, dict) and row.get("graph_key"):
                            by_key[str(row["graph_key"])] = row

                def _scan_one_shard(shard_idx: int) -> int:
                    lo = _EVENT_GRAPH_SHARD_BOUNDS[shard_idx]
                    hi = _EVENT_GRAPH_SHARD_BOUNDS[shard_idx + 1]
                    cur = base64.urlsafe_b64encode(lo.encode("utf-8")).decode("ascii") if lo else ""
                    count = 0
                    while True:
                        params: dict[str, Any] = {"type": "event_graph", "limit": 1}
                        if cur:
                            params["cursor"] = cur
                        try:
                            res = backend.request("/v1/records?" + urlencode(params), timeout=180)
                        except backend.BackendError:
                            break
                        items = res.get("items") or []
                        if not items:
                            break
                        env = items[0]
                        rid = str(env.get("record_id") or "")
                        if hi != "~" and rid >= hi:
                            break
                        norm = _normalize_remote_event_graph_envelope(env, shard_idx * 10 + count)
                        if norm is not None:
                            gid = int(norm["graph"]["id"])
                            _write_gzip_bundle(gid, norm, ident)
                            entry = _bundle_to_index_entry(norm)
                            with _MEM_LOCK:
                                by_key[entry["graph_key"]] = entry
                                ordered = _sort_event_graph_index(list(by_key.values()))
                                _EVENT_GRAPH_MEM.update(ts=time.monotonic(), identity=ident, items=ordered)
                            _write_json_cache(index_file, ordered, ident)
                            if len(by_key) >= 14:
                                _signal_event_graph_waiters()
                        count += 1
                        nxt = res.get("next_cursor") or ""
                        if not nxt:
                            break
                        try:
                            nxt_id = base64.urlsafe_b64decode(nxt.encode("ascii")).decode("utf-8")
                        except Exception:
                            break
                        if hi != "~" and nxt_id >= hi:
                            break
                        cur = nxt
                    return count

                with ThreadPoolExecutor(max_workers=min(6, max(1, len(_EVENT_GRAPH_SHARD_BOUNDS) - 1))) as pool:
                    futures = [pool.submit(_scan_one_shard, i) for i in range(len(_EVENT_GRAPH_SHARD_BOUNDS) - 1)]
                    for fut in as_completed(futures):
                        try:
                            fut.result()
                        except Exception:
                            pass
        finally:
            with _MEM_LOCK:
                _EVENT_GRAPH_MEM["bg_fetching"] = False
            _signal_event_graph_waiters()

    threading.Thread(target=_runner, name="event-graph-shard-scanner", daemon=True).start()


def is_event_graph_scan_running() -> bool:
    with _MEM_LOCK:
        return bool(_EVENT_GRAPH_MEM.get("bg_fetching"))


def _ensure_event_graph_index(ttl_seconds: float = 600.0, *, non_blocking: bool = False) -> list[dict[str, Any]]:
    if not is_live_remote_enabled():
        return []
    ident = _backend_identity()
    now_m = time.monotonic()
    index_file = _cache_dir() / "event_graphs_index.json"
    disk_mtime = index_file.stat().st_mtime if index_file.is_file() else 0.0
    with _MEM_LOCK:
        if (
            _EVENT_GRAPH_MEM["identity"] == ident
            and _EVENT_GRAPH_MEM["items"]
            and _EVENT_GRAPH_MEM.get("mtime") == disk_mtime
        ):
            items_mem = list(_EVENT_GRAPH_MEM["items"])
            age_m = now_m - float(_EVENT_GRAPH_MEM.get("ts") or 0.0)
            if len(items_mem) < 14 or age_m >= ttl_seconds:
                _start_event_graph_shard_scan(ident)
            if len(items_mem) >= 12 or non_blocking:
                return items_mem

    fresh_disk = _read_json_cache(index_file, ttl_seconds, ident)
    if isinstance(fresh_disk, list) and fresh_disk:
        ordered = _sort_event_graph_index(fresh_disk)
        with _MEM_LOCK:
            _EVENT_GRAPH_MEM.update(ts=now_m, identity=ident, items=ordered, mtime=disk_mtime)
        if len(ordered) < 14:
            _start_event_graph_shard_scan(ident)
        if len(ordered) >= 12 or non_blocking:
            return ordered

    # Stale-while-revalidate up to 30 days so dropdown never drops back to empty
    stale_disk = _read_json_cache(index_file, 30 * 86400.0, ident)
    if isinstance(stale_disk, list) and stale_disk:
        ordered = _sort_event_graph_index(stale_disk)
        with _MEM_LOCK:
            _EVENT_GRAPH_MEM.update(ts=now_m - ttl_seconds - 1.0, identity=ident, items=ordered, mtime=disk_mtime)
        _start_event_graph_shard_scan(ident)
        if len(ordered) >= 12 or non_blocking:
            return ordered

    if non_blocking:
        _start_event_graph_shard_scan(ident)
        return []

    # Cold or partial index: wait up to 14s for parallel 6-worker shard scan to populate full remote catalog
    ready = threading.Event()
    _start_event_graph_shard_scan(ident, ready_event=ready)
    ready.wait(timeout=14.0)
    with _MEM_LOCK:
        if _EVENT_GRAPH_MEM["identity"] == ident and _EVENT_GRAPH_MEM["items"]:
            return list(_EVENT_GRAPH_MEM["items"])
    disk_after = _read_json_cache(index_file, 30 * 86400.0, ident)
    return _sort_event_graph_index(disk_after) if isinstance(disk_after, list) else []


def _normalize_domain_event_graph_index_item(raw: dict[str, Any], idx: int) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    graph_key = str(raw.get("graph_key") or "").strip()
    title = str(raw.get("title") or graph_key).strip()
    if not graph_key or not title:
        return None
    raw_id = raw.get("id")
    if raw_id is None:
        raw_id = raw.get("graph_id")
    try:
        gid = int(raw_id) if raw_id is not None else (1000 + idx)
    except (TypeError, ValueError):
        gid = 1000 + idx
    node_count = int(raw.get("node_count") if raw.get("node_count") is not None else (raw.get("nodes_count") if raw.get("nodes_count") is not None else (raw.get("nodes") if isinstance(raw.get("nodes"), int) else 0)))
    edge_count = int(raw.get("edge_count") if raw.get("edge_count") is not None else (raw.get("edges_count") if raw.get("edges_count") is not None else (raw.get("edges") if isinstance(raw.get("edges"), int) else 0)))
    created_at = raw.get("created_at") or raw.get("forecast_as_of") or raw.get("updated_at")
    updated_at = raw.get("updated_at") or raw.get("forecast_as_of") or created_at
    return {
        "id": gid,
        "pub_id": raw.get("pub_id") if isinstance(raw.get("pub_id"), int) else gid,
        "record_id": raw.get("record_id"),
        "graph_key": graph_key,
        "title": title,
        "thesis": str(raw.get("thesis") or ""),
        "status": str(raw.get("status") or "CONDITIONAL_FORECAST"),
        "created_at": created_at,
        "updated_at": updated_at,
        "forecast_as_of": raw.get("forecast_as_of") or updated_at,
        "horizon_end": raw.get("horizon_end"),
        "mode": raw.get("mode"),
        "scenario_count": raw.get("scenario_count"),
        "has_price_curves": bool(raw.get("has_price_curves") or raw.get("price_curves")),
        "node_count": node_count,
        "edge_count": edge_count,
    }


def _order_domain_event_graphs(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dedup: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in items:
        key = str(it.get("graph_key") or it.get("id") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        dedup.append(it)
    rtx_top = [g for g in dedup if g.get("graph_key") == "rtx-5080-5090-gpu-price-surge-forecast-2026"]
    if rtx_top:
        rest = [g for g in dedup if g.get("graph_key") != "rtx-5080-5090-gpu-price-surge-forecast-2026"]
        return rtx_top + rest
    return dedup


def _fetch_and_store_domain_event_graph_index(ident: str, index_file: Path) -> tuple[list[dict[str, Any]] | None, dict[str, int] | None]:
    res = backend.domain_event_graphs(timeout=20)
    raw_items = res.get("items") if isinstance(res, dict) else None
    if not isinstance(raw_items, list):
        raw_items = (res.get("graphs") if isinstance(res, dict) else None) or []
    parsed = []
    for idx, r in enumerate(raw_items, start=1):
        norm = _normalize_domain_event_graph_index_item(r, idx)
        if norm is not None:
            parsed.append(norm)
    ordered = _order_domain_event_graphs(parsed)
    raw_sum = res.get("summary") if isinstance(res, dict) and isinstance(res.get("summary"), dict) else {}
    summary = {
        "graphs": int(raw_sum.get("graphs") if raw_sum.get("graphs") is not None else len(ordered)),
        "nodes": int(raw_sum.get("nodes") if raw_sum.get("nodes") is not None else sum(int(e.get("node_count") or 0) for e in ordered)),
        "edges": int(raw_sum.get("edges") if raw_sum.get("edges") is not None else sum(int(e.get("edge_count") or 0) for e in ordered)),
    }
    _write_json_cache(index_file, {"items": ordered, "summary": summary}, ident)
    with _MEM_LOCK:
        _DOMAIN_EVENT_GRAPH_MEM.update(ts=time.monotonic(), identity=ident, items=ordered, summary=summary, legacy_404=False)
    return list(ordered), dict(summary)


def _trigger_domain_event_graph_index_refresh_async(ident: str, index_file: Path) -> None:
    if not _can_spawn_bg_thread():
        return
    key = f"idx:{index_file}:{ident}"
    with _MEM_LOCK:
        if key in _DOMAIN_GRAPH_BG_INFLIGHT:
            return
        _DOMAIN_GRAPH_BG_INFLIGHT.add(key)

    def _worker() -> None:
        try:
            _fetch_and_store_domain_event_graph_index(ident, index_file)
        except Exception:
            pass
        finally:
            with _MEM_LOCK:
                _DOMAIN_GRAPH_BG_INFLIGHT.discard(key)

    threading.Thread(target=_worker, name="domain-event-graphs-swr", daemon=True).start()


def _ensure_domain_event_graph_index(
    ttl_seconds: float = 300.0,
    *,
    non_blocking: bool = False,
) -> tuple[list[dict[str, Any]] | None, dict[str, int] | None]:
    """Fetch event-graph index from ``GET /v1/domain/event-graphs`` with Stale-While-Revalidate.

    Returns ``(None, None)`` ONLY when the backend returns HTTP 404 so callers
    fall back to the legacy ``/v1/records?type=event_graph`` shard scan.
    """
    if not is_live_remote_enabled():
        return [], {"graphs": 0, "nodes": 0, "edges": 0}
    ident = _backend_identity()
    now_m = time.monotonic()
    index_file = _cache_dir() / "domain_event_graphs_index.json"

    with _MEM_LOCK:
        if _DOMAIN_EVENT_GRAPH_MEM["identity"] == ident:
            age_m = now_m - float(_DOMAIN_EVENT_GRAPH_MEM["ts"] or 0.0)
            if _DOMAIN_EVENT_GRAPH_MEM["legacy_404"] and age_m < ttl_seconds:
                return None, None
            if _DOMAIN_EVENT_GRAPH_MEM["items"] is not None:
                if age_m < ttl_seconds:
                    return list(_DOMAIN_EVENT_GRAPH_MEM["items"]), dict(_DOMAIN_EVENT_GRAPH_MEM["summary"] or {})
                if non_blocking or _DOMAIN_EVENT_GRAPH_MEM["items"]:
                    _trigger_domain_event_graph_index_refresh_async(ident, index_file)
                    return list(_DOMAIN_EVENT_GRAPH_MEM["items"]), dict(_DOMAIN_EVENT_GRAPH_MEM["summary"] or {})

    cached = _read_json_cache(index_file, ttl_seconds, ident)
    if isinstance(cached, dict) and isinstance(cached.get("items"), list) and cached["items"]:
        ordered = _order_domain_event_graphs(cached["items"])
        summary = cached.get("summary") if isinstance(cached.get("summary"), dict) else {
            "graphs": len(ordered),
            "nodes": sum(int(e.get("node_count") or 0) for e in ordered),
            "edges": sum(int(e.get("edge_count") or 0) for e in ordered),
        }
        with _MEM_LOCK:
            _DOMAIN_EVENT_GRAPH_MEM.update(ts=now_m, identity=ident, items=ordered, summary=summary, legacy_404=False)
        return list(ordered), dict(summary)

    # Stale-While-Revalidate on post-restart warm disk snapshot (up to 30 days)
    stale_disk = _read_json_cache(index_file, 30 * 86400.0, ident)
    if isinstance(stale_disk, dict) and isinstance(stale_disk.get("items"), list) and stale_disk["items"]:
        ordered = _order_domain_event_graphs(stale_disk["items"])
        summary = stale_disk.get("summary") if isinstance(stale_disk.get("summary"), dict) else {
            "graphs": len(ordered),
            "nodes": sum(int(e.get("node_count") or 0) for e in ordered),
            "edges": sum(int(e.get("edge_count") or 0) for e in ordered),
        }
        with _MEM_LOCK:
            _DOMAIN_EVENT_GRAPH_MEM.update(ts=now_m - ttl_seconds - 1.0, identity=ident, items=ordered, summary=summary, legacy_404=False)
        _trigger_domain_event_graph_index_refresh_async(ident, index_file)
        return list(ordered), dict(summary)

    if non_blocking:
        _trigger_domain_event_graph_index_refresh_async(ident, index_file)
        return [], {"graphs": 0, "nodes": 0, "edges": 0}

    try:
        return _fetch_and_store_domain_event_graph_index(ident, index_file)
    except backend.BackendError as exc:
        if exc.code == "HTTP_404":
            with _MEM_LOCK:
                _DOMAIN_EVENT_GRAPH_MEM.update(ts=time.monotonic(), identity=ident, items=None, summary=None, legacy_404=True)
            return None, None
        return [], {"graphs": 0, "nodes": 0, "edges": 0}


def _normalize_domain_event_graph_bundle(res: dict[str, Any], requested_id: int) -> dict[str, Any] | None:
    if not isinstance(res, dict):
        return None
    raw_graph = res.get("graph")
    if not isinstance(raw_graph, dict):
        return None
    graph_meta = dict(raw_graph)
    graph_key = str(graph_meta.get("graph_key") or "").strip()
    title = str(graph_meta.get("title") or graph_key).strip()
    if not graph_key or not title:
        return None

    snapshots = res.get("snapshots") if isinstance(res.get("snapshots"), list) else []
    if snapshots:
        # Merge rich fields from the latest snapshot if missing on top-level graph
        latest_snap = snapshots[-1]
        for cand in snapshots:
            if isinstance(cand, dict) and int(cand.get("id") or 0) >= int(latest_snap.get("id") or 0):
                latest_snap = cand
        snap_payload: dict[str, Any] = {}
        if isinstance(latest_snap, dict):
            if isinstance(latest_snap.get("payload"), dict):
                snap_payload = latest_snap["payload"]
            elif isinstance(latest_snap.get("payload_json"), str):
                try:
                    snap_payload = json.loads(latest_snap["payload_json"])
                except ValueError:
                    snap_payload = {}
            elif isinstance(latest_snap.get("graph"), dict):
                snap_payload = latest_snap
        snap_graph = snap_payload.get("graph") if isinstance(snap_payload.get("graph"), dict) else snap_payload
        if isinstance(snap_graph, dict):
            for extra_key in (
                "mode",
                "forecast_as_of",
                "horizon_end",
                "coverage",
                "scenario_count",
                "forecast_status",
                "typed_model_count",
                "typed_domain_counts",
                "typed_models",
                "projection_scope",
                "verification_status",
                "methodology_record_id",
                "developer_review",
                "publication_current_coverage",
                "publication_mode",
                "published_at",
                "theater_labels",
                "theater_descriptions",
                "impact_labels",
                "price_curves",
            ):
                if graph_meta.get(extra_key) is None and snap_graph.get(extra_key) is not None:
                    graph_meta[extra_key] = snap_graph[extra_key]

    graph_meta["id"] = int(requested_id)
    graph_meta["title"] = title
    graph_meta.setdefault("thesis", "")
    graph_meta.setdefault("status", "CONDITIONAL_FORECAST")
    forecast_as_of = graph_meta.get("forecast_as_of") or graph_meta.get("updated_at") or graph_meta.get("created_at")
    if forecast_as_of:
        graph_meta.setdefault("forecast_as_of", forecast_as_of)

    raw_nodes = res.get("nodes") if isinstance(res.get("nodes"), list) else []
    raw_edges = res.get("edges") if isinstance(res.get("edges"), list) else []
    nodes_out: list[dict[str, Any]] = []
    node_key_to_id: dict[str, int] = {}
    loaded_count = 0

    for idx, n in enumerate(raw_nodes, start=1):
        if not isinstance(n, dict):
            continue
        n_key = str(n.get("node_key") or f"node-{idx}").strip()
        try:
            n_id = int(n["id"]) if n.get("id") is not None else idx
        except (TypeError, ValueError):
            n_id = idx
        node_key_to_id[n_key] = n_id
        props = n.get("properties") if isinstance(n.get("properties"), dict) else None
        props_json = n.get("properties_json")
        if props is None:
            if isinstance(props_json, str) and props_json.strip():
                try:
                    parsed_p = json.loads(props_json)
                    props = parsed_p if isinstance(parsed_p, dict) else {}
                except ValueError:
                    props = {}
            else:
                props = {}
        if not isinstance(props_json, str) or not props_json.strip():
            props_json = json.dumps(props, ensure_ascii=False, sort_keys=True)

        node_obj: dict[str, Any] = {
            "id": n_id,
            "graph_id": int(requested_id),
            "node_key": n_key,
            "node_type": str(n.get("node_type") or "EVENT"),
            "label": str(n.get("label") or n_key),
            "fact_opinion": str(n.get("fact_opinion") or "待验证假设"),
            "properties_json": props_json,
            "relational_ref": n.get("relational_ref"),
            "source_url": n.get("source_url"),
            "observed_at": n.get("observed_at") or forecast_as_of,
        }
        content_txt = str(
            n.get("content")
            or props.get("body")
            or props.get("summary")
            or props.get("quote")
            or ""
        ).strip()
        if content_txt:
            node_obj["content"] = content_txt
            node_obj["publisher"] = n.get("publisher") or props.get("source_name")
            node_obj["published_at"] = n.get("published_at") or props.get("published_at") or n.get("observed_at")
            node_obj["source_content_status"] = str(n.get("source_content_status") or "backend")
            loaded_count += 1
        elif n.get("source_content_status"):
            node_obj["source_content_status"] = n["source_content_status"]
        nodes_out.append(node_obj)

    edges_out: list[dict[str, Any]] = []
    for e_idx, e in enumerate(raw_edges, start=1):
        if not isinstance(e, dict):
            continue
        from_id = e.get("from_node_id")
        to_id = e.get("to_node_id")
        if from_id is None:
            from_id = node_key_to_id.get(str(e.get("from") or ""))
        if to_id is None:
            to_id = node_key_to_id.get(str(e.get("to") or ""))
        if from_id is None or to_id is None:
            continue
        try:
            e_id = int(e["id"]) if e.get("id") is not None else e_idx
            f_int = int(from_id)
            t_int = int(to_id)
        except (TypeError, ValueError):
            continue
        e_props_json = e.get("properties_json")
        if not isinstance(e_props_json, str) or not e_props_json.strip():
            e_props = e.get("properties") if isinstance(e.get("properties"), dict) else {}
            e_props_json = json.dumps(e_props, ensure_ascii=False, sort_keys=True)
        edges_out.append({
            "id": e_id,
            "graph_id": int(requested_id),
            "from_node_id": f_int,
            "to_node_id": t_int,
            "relation_type": str(e.get("relation_type") or "RELATES_TO"),
            "confidence": float(e.get("confidence", 0.5)),
            "properties_json": e_props_json,
        })

    if not isinstance(graph_meta.get("source_content"), dict):
        graph_meta["source_content"] = {
            "backend_loaded": loaded_count,
            "unavailable": 0,
            "changed": 0,
        }
    return {"graph": graph_meta, "nodes": nodes_out, "edges": edges_out}


def _resolve_raw_domain_graph_id(graph_id: int) -> int:
    gid = int(graph_id)
    if 10000 < gid < 19000:
        return gid - 10000
    return gid


def domain_graph_key_for_id(graph_id: int) -> str | None:
    """Return the remote domain ``graph_key`` if ``graph_id`` (or ``10000 + id``) exists on the Data Backend."""
    if not is_live_remote_enabled():
        return None
    domain_items, _ = _ensure_domain_event_graph_index()
    if not domain_items:
        return None
    raw_id = _resolve_raw_domain_graph_id(int(graph_id))
    for item in domain_items:
        if int(item.get("id") or 0) in (int(graph_id), raw_id):
            return str(item.get("graph_key") or "") or None
    return None


def list_remote_event_graphs(ttl_seconds: float = 300.0, *, non_blocking: bool = False) -> list[dict[str, Any]]:
    """Return lightweight ``event_graphs`` summary rows from ``GET /v1/domain/event-graphs``
    (falling back to ``/v1/records?type=event_graph`` when the domain endpoint returns 404 or empty).
    """
    domain_items, _ = _ensure_domain_event_graph_index(ttl_seconds=min(ttl_seconds, 300.0), non_blocking=non_blocking)
    if domain_items:
        entries = domain_items
    else:
        entries = _ensure_event_graph_index(ttl_seconds=min(ttl_seconds, 600.0), non_blocking=non_blocking)

    title_counts: dict[str, int] = {}
    for e in entries:
        t = str(e.get("title") or "")
        title_counts[t] = title_counts.get(t, 0) + 1

    out = []
    for e in entries:
        base_title = str(e.get("title") or "")
        display_title = base_title
        if title_counts.get(base_title, 0) > 1:
            tag_num = e.get("pub_id") or e.get("id")
            ncnt = e.get("node_count") or 0
            display_title = f"{base_title}（快照 #{tag_num} · {ncnt}节点）"
        out.append({
            "id": int(e["id"]),
            "graph_key": e["graph_key"],
            "title": display_title,
            "thesis": e.get("thesis", ""),
            "status": e.get("status", "CONDITIONAL_FORECAST"),
            "created_at": e.get("created_at"),
            "updated_at": e.get("updated_at"),
            "forecast_as_of": e.get("forecast_as_of"),
            "horizon_end": e.get("horizon_end"),
            "mode": e.get("mode"),
        })
    return out


def _domain_graph_item_cache_path(raw_id: int) -> Path:
    return _cache_dir() / "domain_event_graph_items" / f"{int(raw_id)}.json.gz"


def _write_domain_gzip_bundle(raw_id: int, bundle: dict[str, Any], identity: str) -> None:
    path = _domain_graph_item_cache_path(raw_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
        raw = json.dumps(
            {"identity": identity, "saved_at": time.time(), "payload": bundle},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        tmp.write_bytes(gzip.compress(raw, compresslevel=6))
        os.replace(tmp, path)
    except OSError:
        pass


def _read_domain_gzip_bundle(raw_id: int, max_age_seconds: float, identity: str) -> dict[str, Any] | None:
    path = _domain_graph_item_cache_path(raw_id)
    try:
        if not path.is_file():
            return None
        data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        if not _identity_matches(data.get("identity"), identity):
            return None
        if time.time() - float(data.get("saved_at", 0.0)) > max_age_seconds:
            return None
        payload = data.get("payload")
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, TypeError, EOFError):
        return None


def _rebind_bundle_id(bundle: dict[str, Any], requested_id: int) -> dict[str, Any]:
    if int(bundle.get("graph", {}).get("id") or 0) == int(requested_id):
        return bundle
    rebound_graph = {**bundle["graph"], "id": int(requested_id)}
    rebound_nodes = [{**n, "graph_id": int(requested_id)} for n in (bundle.get("nodes") or [])]
    rebound_edges = [{**e, "graph_id": int(requested_id)} for e in (bundle.get("edges") or [])]
    return {"graph": rebound_graph, "nodes": rebound_nodes, "edges": rebound_edges}


def _refresh_domain_graph_bundle_async(raw_id: int, ident: str) -> None:
    key = f"item:{raw_id}:{ident}"
    with _MEM_LOCK:
        if key in _DOMAIN_GRAPH_BG_INFLIGHT:
            return
        _DOMAIN_GRAPH_BG_INFLIGHT.add(key)

    def _worker() -> None:
        try:
            res = backend.domain_event_graph(raw_id, timeout=30)
            norm = _normalize_domain_event_graph_bundle(res, requested_id=raw_id)
            if norm is not None:
                _write_domain_gzip_bundle(raw_id, norm, ident)
        except Exception:
            pass
        finally:
            with _MEM_LOCK:
                _DOMAIN_GRAPH_BG_INFLIGHT.discard(key)

    threading.Thread(target=_worker, name=f"domain-graph-{raw_id}-swr", daemon=True).start()


def _cache_remote_graph_baseline_safe(bundle: dict[str, Any] | None) -> dict[str, Any] | None:
    if bundle is None:
        return None
    try:
        from . import event_forecast_cache
        event_forecast_cache.cache_graph_baseline(bundle)
    except Exception:
        pass
    return bundle


def get_remote_event_graph_payload(graph_id: int) -> dict[str, Any] | None:
    """Return full ``{graph, nodes, edges}`` payload for either raw ``id`` (e.g. ``31``)
    or virtual ``10031`` on demand via ``GET /v1/domain/event-graphs/<id>``."""
    if not is_live_remote_enabled():
        return None
    req_id = int(graph_id)
    raw_id = _resolve_raw_domain_graph_id(req_id)
    ident = _backend_identity()

    cached_domain = _read_domain_gzip_bundle(raw_id, 1800.0, ident)
    if cached_domain is not None:
        return _cache_remote_graph_baseline_safe(_rebind_bundle_id(cached_domain, req_id))

    stale_domain = _read_domain_gzip_bundle(raw_id, 30 * 86400.0, ident)
    if stale_domain is not None:
        _refresh_domain_graph_bundle_async(raw_id, ident)
        return _cache_remote_graph_baseline_safe(_rebind_bundle_id(stale_domain, req_id))

    candidate_ids = [raw_id] if raw_id == req_id else [raw_id, req_id]
    saw_404 = False
    for cid in candidate_ids:
        try:
            res = backend.domain_event_graph(cid, timeout=30)
            norm = _normalize_domain_event_graph_bundle(res, requested_id=cid)
            if norm is not None:
                _write_domain_gzip_bundle(raw_id, norm, ident)
                return _cache_remote_graph_baseline_safe(_rebind_bundle_id(norm, req_id))
        except backend.BackendError as exc:
            if exc.code == "HTTP_404":
                saw_404 = True
                continue
            return None

    if not saw_404:
        return None

    # Fallback on 404 (or when domain index is empty) to legacy /v1/records/<record_id>
    legacy_id = req_id if req_id >= 10000 else (10000 + req_id)
    cached_bundle = _read_gzip_bundle(legacy_id, 30 * 86400.0, ident)
    if cached_bundle is not None:
        return _cache_remote_graph_baseline_safe(_rebind_bundle_id(cached_bundle, req_id))

    domain_items, _ = _ensure_domain_event_graph_index()
    if domain_items:
        # Domain endpoint has live graphs, so this specific graph_id simply does not exist
        return None

    entries = _ensure_event_graph_index()
    target_entry = next((e for e in entries if int(e.get("id") or 0) in (req_id, legacy_id)), None)
    record_id = str((target_entry or {}).get("record_id") or "").strip()
    if not record_id:
        return None

    try:
        env = backend.request("/v1/records/" + quote(record_id, safe=""), timeout=180)
    except backend.BackendError:
        return None
    norm = _normalize_remote_event_graph_envelope(env, 0)
    if norm is not None:
        _write_gzip_bundle(legacy_id, norm, ident)
        return _cache_remote_graph_baseline_safe(_rebind_bundle_id(norm, req_id))
    return None


def remote_event_graph_summary(*, non_blocking: bool = False) -> dict[str, int]:
    """Return ``{graphs, nodes, edges}`` count across remote on-demand event graphs."""
    domain_items, domain_sum = _ensure_domain_event_graph_index(non_blocking=non_blocking)
    if domain_items and domain_sum is not None:
        return domain_sum
    entries = _ensure_event_graph_index(non_blocking=non_blocking)
    return {
        "graphs": len(entries),
        "nodes": sum(int(e.get("node_count") or 0) for e in entries),
        "edges": sum(int(e.get("edge_count") or 0) for e in entries),
    }


def warm_event_graphs_async(max_bundles: int = 3, *, force: bool = False) -> None:
    """Hydrate remote event graph index and pre-cache top forecast bundles on app start or periodic sync."""
    if not is_live_remote_enabled():
        return

    def _worker() -> None:
        try:
            if force:
                invalidate_domain_event_graphs_cache()
                _start_event_graph_shard_scan(_backend_identity(), force=True)
            items = list_remote_event_graphs(ttl_seconds=0.0 if force else 300.0)
            forecasts = [g for g in items if g.get("status") == "CONDITIONAL_FORECAST"] or items
            for g in forecasts[:max(1, max_bundles)]:
                gid = g.get("id")
                if gid is not None:
                    get_remote_event_graph_payload(int(gid))
        except Exception:
            pass

    threading.Thread(target=_worker, name="event-graphs-warmup", daemon=True).start()


def _normalize_light_doc_row(item: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(item, dict) or item.get("id") is None:
        return None
    try:
        doc_id = int(item["id"])
    except (TypeError, ValueError):
        return None
    preview = str(item.get("body") or item.get("summary") or item.get("preview") or item.get("excerpt") or "")
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else None
    meta_json = item.get("metadata_json")
    if not isinstance(meta_json, str) or not meta_json.strip():
        meta_json = json.dumps(meta or {}, ensure_ascii=False)
    title = str(item.get("title") or "")
    pub = item.get("published_at")
    cap = item.get("captured_at") or item.get("created_at") or item.get("observed_at") or pub
    chash = str(item.get("content_hash") or hashlib.sha256((title + "\n" + preview).encode("utf-8")).hexdigest())
    return {
        "id": doc_id,
        "document_type": str(item.get("document_type") or ""),
        "title": title,
        "body": preview,
        "summary": str(item.get("summary") or preview[:240]),
        "source_url": item.get("source_url"),
        "source_name": str(item.get("source_name") or item.get("author") or ""),
        "author": str(item.get("author") or ""),
        "published_at": pub,
        "observed_at": item.get("observed_at") or pub,
        "captured_at": cap,
        "created_at": item.get("created_at") or cap,
        "content_hash": chash,
        "metadata_json": meta_json,
        "_remote_backend": True,
    }


def lightweight_source_documents(*, live_limit: int = 80, ttl_seconds: float = 600.0) -> list[dict[str, Any]] | None:
    """Return fast lightweight document list for ``/api/reports/library`` and ``/api/search``
    without downloading 5,000 full-text bodies over P2P.
    """
    if not is_live_remote_enabled(need_documents=True):
        return backend.source_documents()

    ident = _backend_identity()
    now_m = time.monotonic()
    with _MEM_LOCK:
        if _LIGHT_DOCS_MEM["identity"] == ident and _LIGHT_DOCS_MEM["rows"] is not None and now_m - _LIGHT_DOCS_MEM["ts"] < ttl_seconds:
            return list(_LIGHT_DOCS_MEM["rows"])

    disk_idx = _cache_dir() / "domain_source_documents_index.json"
    cached_rows = _read_json_cache(disk_idx, ttl_seconds, ident)
    if isinstance(cached_rows, list) and cached_rows:
        with _MEM_LOCK:
            _LIGHT_DOCS_MEM.update(ts=now_m, identity=ident, rows=cached_rows)
        return list(cached_rows)

    # 1. Primary path: fast <100ms GET /v1/domain/source-documents/index?limit=5000 (cached for 10 min)
    try:
        res = backend.domain_source_documents_index(limit=5000, timeout=30)
        raw_list = (
            (res.get("items") if isinstance(res, dict) else None)
            or (res.get("documents") if isinstance(res, dict) else None)
            or (res.get("rows") if isinstance(res, dict) else None)
            or []
        )
        by_doc_id: dict[int, dict[str, Any]] = {}
        for item in raw_list:
            norm = _normalize_light_doc_row(item)
            if norm is not None:
                by_doc_id[norm["id"]] = norm
        if by_doc_id:
            merged_idx = sorted(
                by_doc_id.values(),
                key=lambda r: (str(r.get("published_at") or r.get("captured_at") or ""), int(r.get("id") or 0)),
                reverse=True,
            )
            _write_json_cache(disk_idx, merged_idx, ident)
            with _MEM_LOCK:
                _LIGHT_DOCS_MEM.update(ts=time.monotonic(), identity=ident, rows=merged_idx)
            return merged_idx
    except backend.BackendError:
        stale_rows = _read_json_cache(disk_idx, 7 * 86400.0, ident)
        if isinstance(stale_rows, list) and stale_rows:
            with _MEM_LOCK:
                _LIGHT_DOCS_MEM.update(ts=time.monotonic(), identity=ident, rows=stale_rows)
            return list(stale_rows)

    by_id: dict[int, dict[str, Any]] = {}

    # 2. Fallback: Load pre-indexed lightweight metadata from scatter_cache/scatter_plot.json
    scatter_file = ROOT / "scatter_cache" / "scatter_plot.json"
    if scatter_file.is_file():
        try:
            scatter = json.loads(scatter_file.read_text(encoding="utf-8"))
            for n in scatter.get("nodes") or []:
                if not isinstance(n, dict) or "id" not in n:
                    continue
                doc_id = int(n["id"])
                preview = str(n.get("preview") or "")
                by_id[doc_id] = {
                    "id": doc_id,
                    "document_type": str(n.get("document_type") or ""),
                    "title": str(n.get("title") or ""),
                    "body": preview,
                    "summary": preview[:240],
                    "source_url": n.get("source_url"),
                    "source_name": str(n.get("source_name") or n.get("author") or ""),
                    "author": str(n.get("author") or ""),
                    "published_at": n.get("published_at"),
                    "captured_at": n.get("captured_at") or n.get("created_at") or n.get("published_at"),
                    "created_at": n.get("created_at") or n.get("published_at"),
                    "metadata_json": "{}",
                }
        except Exception:
            pass

    if by_id:
        if not _LIGHT_DOCS_MEM.get("bg_refreshing"):
            _LIGHT_DOCS_MEM["bg_refreshing"] = True

            def _bg_latest():
                try:
                    live_rows = backend.source_documents(limit=6, page_size=6)
                    if live_rows:
                        with _MEM_LOCK:
                            cur_rows = {int(r["id"]): r for r in (_LIGHT_DOCS_MEM.get("rows") or []) if "id" in r}
                            for lr in live_rows:
                                if "id" in lr:
                                    cur_rows[int(lr["id"])] = dict(lr)
                            if cur_rows:
                                _LIGHT_DOCS_MEM["rows"] = sorted(
                                    cur_rows.values(),
                                    key=lambda r: (str(r.get("published_at") or r.get("captured_at") or ""), int(r.get("id") or 0)),
                                    reverse=True,
                                )
                                _LIGHT_DOCS_MEM["ts"] = time.monotonic()
                except Exception:
                    pass
                finally:
                    _LIGHT_DOCS_MEM["bg_refreshing"] = False

            threading.Thread(target=_bg_latest, name="light-docs-delta", daemon=True).start()
    else:
        try:
            live_rows = backend.source_documents(limit=10, page_size=10)
            if live_rows:
                for r in live_rows:
                    if "id" in r:
                        by_id[int(r["id"])] = dict(r)
        except Exception:
            return None

    if not by_id:
        return []

    merged = sorted(
        by_id.values(),
        key=lambda r: (str(r.get("published_at") or r.get("captured_at") or ""), int(r.get("id") or 0)),
        reverse=True,
    )
    with _MEM_LOCK:
        _LIGHT_DOCS_MEM.update(ts=time.monotonic(), identity=ident, rows=merged)
    return merged


_MARKET_BASICS_DDL = """
CREATE TABLE IF NOT EXISTS trading_calendar (
  trade_date TEXT NOT NULL, market TEXT NOT NULL DEFAULT 'CN',
  is_open INTEGER NOT NULL, source TEXT NOT NULL DEFAULT 'data_backend',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(trade_date, market)
);
CREATE TABLE IF NOT EXISTS market_watchlist (
  symbol TEXT PRIMARY KEY, local_symbol TEXT NOT NULL,
  name TEXT NOT NULL, asset_type TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_pool (
  symbol TEXT PRIMARY KEY, item_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_pool_meta (
  id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS a_share_universe_assets (
  symbol TEXT PRIMARY KEY, name TEXT NOT NULL, exchange TEXT NOT NULL,
  industry_code TEXT, source TEXT NOT NULL, source_asof TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS a_share_sector_memberships (
  symbol TEXT NOT NULL, sector_code TEXT NOT NULL, sector_name TEXT NOT NULL,
  sector_level INTEGER NOT NULL, source TEXT NOT NULL, source_asof TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(symbol, sector_code, source)
);
CREATE TABLE IF NOT EXISTS sentiment_daily (
  symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
  score REAL NOT NULL, confidence REAL NOT NULL,
  document_count INTEGER NOT NULL DEFAULT 0,
  positive_count INTEGER NOT NULL DEFAULT 0,
  negative_count INTEGER NOT NULL DEFAULT 0,
  source_breakdown_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY(symbol, trade_date)
);
CREATE TABLE IF NOT EXISTS research_source_watchlist (
  source_key TEXT PRIMARY KEY, added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prediction_model_versions (
  id INTEGER PRIMARY KEY, version_key TEXT NOT NULL UNIQUE,
  parent_version TEXT, status TEXT NOT NULL,
  feature_schema_json TEXT NOT NULL, coefficients_json TEXT NOT NULL,
  training_start TEXT, training_end TEXT,
  metrics_json TEXT NOT NULL DEFAULT '{}', gate_json TEXT NOT NULL DEFAULT '{}',
  reason TEXT NOT NULL, created_at TEXT NOT NULL, activated_at TEXT
);
CREATE TABLE IF NOT EXISTS daily_predictions (
  id INTEGER PRIMARY KEY, prediction_key TEXT NOT NULL UNIQUE,
  cycle_id INTEGER,
  model_version TEXT NOT NULL, symbol TEXT NOT NULL,
  signal_date TEXT NOT NULL, target_date TEXT NOT NULL, phase TEXT NOT NULL,
  probability_up REAL NOT NULL, predicted_return REAL NOT NULL,
  confidence REAL NOT NULL, features_json TEXT NOT NULL,
  rationale_json TEXT NOT NULL DEFAULT '{}', actual_return REAL,
  actual_direction INTEGER, direction_correct INTEGER, brier_score REAL,
  absolute_error REAL, status TEXT NOT NULL DEFAULT 'PENDING',
  created_at TEXT NOT NULL, scored_at TEXT
);
CREATE TABLE IF NOT EXISTS prediction_evaluations (
  id INTEGER PRIMARY KEY, cycle_id INTEGER,
  baseline_version TEXT NOT NULL, candidate_version TEXT NOT NULL,
  eval_start TEXT NOT NULL, eval_end TEXT NOT NULL, sample_count INTEGER NOT NULL,
  baseline_metrics_json TEXT NOT NULL, candidate_metrics_json TEXT NOT NULL,
  gate_json TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_model_definitions (
  id INTEGER PRIMARY KEY, model_key TEXT NOT NULL, model_kind TEXT NOT NULL,
  name TEXT NOT NULL, description TEXT NOT NULL, profile TEXT,
  version TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT',
  specification_json TEXT NOT NULL, checksum TEXT NOT NULL,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, activated_at TEXT,
  UNIQUE(model_key, version)
);
CREATE TABLE IF NOT EXISTS research_model_assignments (
  id INTEGER PRIMARY KEY,
  model_id INTEGER NOT NULL,
  model_kind TEXT NOT NULL, scope_type TEXT NOT NULL, scope_value TEXT NOT NULL,
  profile TEXT, status TEXT NOT NULL DEFAULT 'ACTIVE',
  approved_by TEXT NOT NULL, created_at TEXT NOT NULL, activated_at TEXT NOT NULL
);
"""
_REFERENCE_CACHE_DDL = _MARKET_BASICS_DDL

_BACKTEST_HISTORY_DDL = """
CREATE TABLE IF NOT EXISTS fundamental_reports (
  id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, report_date TEXT NOT NULL,
  notice_date TEXT NOT NULL, report_type TEXT, source_code TEXT NOT NULL,
  observed_at TEXT NOT NULL, revenue REAL, net_profit REAL,
  deduct_net_profit REAL, revenue_yoy_pct REAL, net_profit_yoy_pct REAL,
  deduct_net_profit_yoy_pct REAL, roe_pct REAL, roic_pct REAL,
  gross_margin_pct REAL, net_margin_pct REAL, current_ratio REAL,
  quick_ratio REAL, cash_ratio REAL, debt_ratio_pct REAL,
  interest_debt_ratio_pct REAL, cashflow_to_profit REAL, fcff REAL,
  raw_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE(symbol, report_date, source_code)
);
CREATE TABLE IF NOT EXISTS fundamental_valuations (
  id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, asof_date TEXT NOT NULL,
  source_code TEXT NOT NULL, observed_at TEXT NOT NULL,
  market_cap REAL, pe_ttm REAL, pe_dynamic REAL, pb REAL, roe_pct REAL,
  raw_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE(symbol, asof_date, source_code)
);
CREATE TABLE IF NOT EXISTS daily_fundamental_observations (
  source_document_id INTEGER NOT NULL,
  symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
  pe_ttm REAL, pb_mrq REAL, dividend_yield_ttm_percent REAL,
  observed_at TEXT NOT NULL, available_at TEXT NOT NULL,
  historical_vintage_verified INTEGER NOT NULL DEFAULT 0,
  raw_path TEXT NOT NULL DEFAULT 'data_backend:history',
  details_json TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY(source_document_id, symbol, trade_date)
);
CREATE TABLE IF NOT EXISTS stock_corporate_observations (
  source_document_id INTEGER NOT NULL,
  symbol TEXT NOT NULL, method TEXT NOT NULL, event_date TEXT NOT NULL,
  observation_key TEXT NOT NULL, published_date TEXT,
  observed_at TEXT NOT NULL, available_at TEXT NOT NULL,
  historical_vintage_verified INTEGER NOT NULL DEFAULT 0,
  execution_ready INTEGER NOT NULL DEFAULT 0,
  raw_path TEXT NOT NULL DEFAULT 'data_backend:history',
  details_json TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY(source_document_id, observation_key)
);
CREATE TABLE IF NOT EXISTS historical_execution_observations (
  source_document_id INTEGER NOT NULL, symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
  is_suspended INTEGER, is_st INTEGER, pre_close REAL, upper_limit REAL, lower_limit REAL,
  price_tick REAL, trade_n INTEGER, sec_type1 INTEGER, sec_type2 INTEGER, board INTEGER,
  listed_date TEXT, delisted_date TEXT, observed_at TEXT NOT NULL, available_at TEXT NOT NULL,
  historical_vintage_verified INTEGER NOT NULL DEFAULT 0,
  raw_path TEXT NOT NULL DEFAULT 'data_backend:history',
  details_json TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY(source_document_id, symbol, trade_date)
);
CREATE TABLE IF NOT EXISTS fund_nav_observations (
  symbol TEXT NOT NULL, nav_date TEXT NOT NULL,
  unit_nav REAL NOT NULL, accum_nav REAL,
  source_id INTEGER NOT NULL DEFAULT 1,
  observed_at TEXT NOT NULL DEFAULT '',
  raw_path TEXT NOT NULL DEFAULT 'data_backend:history',
  PRIMARY KEY(symbol, nav_date, source_id)
);
"""
_BACKTEST_AUDIT_DDL = _BACKTEST_HISTORY_DDL


def _insert_table_rows_ignore(conn, table: str, rows: list[dict[str, Any]]) -> int:
    if not isinstance(rows, list) or not rows:
        return 0
    col_info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    if not col_info:
        return 0
    valid_cols = [str(c[1]) for c in col_info]
    valid_set = set(valid_cols)
    inserted = 0
    for raw_row in rows:
        if not isinstance(raw_row, dict):
            continue
        prepared: dict[str, Any] = {}
        for col in valid_cols:
            if col in raw_row:
                val = raw_row[col]
                if isinstance(val, (dict, list)):
                    val = json.dumps(val, ensure_ascii=False)
                prepared[col] = val
            elif col.endswith("_json"):
                alt = col[:-5]
                if alt in raw_row and raw_row[alt] is not None:
                    val = raw_row[alt]
                    prepared[col] = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
        if not prepared:
            continue
        cols = [c for c in valid_cols if c in prepared and c in valid_set]
        if not cols:
            continue
        placeholders = ",".join("?" for _ in cols)
        try:
            cur = conn.execute(
                f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({placeholders})",
                [prepared[c] for c in cols],
            )
            inserted += max(0, int(cur.rowcount or 0))
        except Exception:
            continue
    return inserted


def ensure_market_basics_hydrated(*, force: bool = False) -> dict[str, Any]:
    """One-shot per-session bootstrapper for shared market basics tables via ``GET /v1/domain/market-fundamentals?kind=market_basics``.

    Strictly preserves all personal client state (``chat_sessions``, ``chat_messages``,
    ``portfolios``, ``positions``, ``user_watch_strategies``, ``strategy_templates``,
    ``workflow_paper_accounts``, ``smtp.json``). ``market_watchlist`` is hydrated ONLY
    when the client's local ``market_watchlist`` table is empty.
    """
    if not is_live_remote_enabled():
        return {"status": "SKIPPED", "reason": "REMOTE_DISABLED"}
    ident = _backend_identity()
    with _MEM_LOCK:
        if not force and _MARKET_BASICS_MEM["identity"] == ident and _MARKET_BASICS_MEM["done"]:
            return {"status": "CACHED"}

    with _HYDRATE_LOCK:
        with _MEM_LOCK:
            if not force and _MARKET_BASICS_MEM["identity"] == ident and _MARKET_BASICS_MEM["done"]:
                return {"status": "CACHED"}

        cache_file = _cache_dir() / "domain_market_fundamentals_basics.json"
        payload = None if force else _read_json_cache(cache_file, 1800.0, ident)
        if not isinstance(payload, dict):
            try:
                payload = backend.domain_market_fundamentals("market_basics", timeout=45)
                if isinstance(payload, dict):
                    _write_json_cache(cache_file, payload, ident)
            except backend.BackendError:
                payload = _read_json_cache(cache_file, 30 * 86400.0, ident)
                if not isinstance(payload, dict):
                    return {"status": "UNAVAILABLE"}

        tables_obj = payload.get("tables") if isinstance(payload.get("tables"), dict) else payload
        wf_default = payload.get("workflows")
        if isinstance(wf_default, dict):
            _write_json_cache(_cache_dir() / "domain_market_basics_workflows.json", wf_default, ident)

        counts: dict[str, int] = {}
        db.initialize()
        conn = db.connect()
        try:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.executescript(_MARKET_BASICS_DDL)
            with conn:
                # 1. trading_calendar
                cal_rows = tables_obj.get("trading_calendar")
                if isinstance(cal_rows, list) and cal_rows:
                    now_str = datetime.now(timezone.utc).isoformat()
                    norm_cal = [
                        {
                            "trade_date": str(r.get("trade_date") or r[0] if isinstance(r, (dict, list)) else "")[:10],
                            "market": str(r.get("market") or "CN") if isinstance(r, dict) else "CN",
                            "is_open": int(r.get("is_open", 1)) if isinstance(r, dict) else int(r[1]),
                            "source": str(r.get("source") or "data_backend") if isinstance(r, dict) else "data_backend",
                            "updated_at": str(r.get("updated_at") or now_str) if isinstance(r, dict) else now_str,
                        }
                        for r in cal_rows
                        if (isinstance(r, dict) and r.get("trade_date")) or (isinstance(r, list) and len(r) >= 2)
                    ]
                    counts["trading_calendar"] = _insert_table_rows_ignore(conn, "trading_calendar", norm_cal)

                # 2. research_pool (and register symbols into assets)
                rp_rows = tables_obj.get("research_pool")
                if isinstance(rp_rows, list) and rp_rows:
                    from . import research_pool as rpool
                    norm_rp = []
                    decoded_items = []
                    for r in rp_rows:
                        if not isinstance(r, dict):
                            continue
                        if isinstance(r.get("item_json"), str):
                            sym = str(r.get("symbol") or "").strip()
                            ijson = r["item_json"]
                            try:
                                item_dict = json.loads(ijson)
                                if not sym:
                                    sym = str(item_dict.get("symbol") or "").strip()
                                decoded_items.append(item_dict)
                            except ValueError:
                                item_dict = None
                        else:
                            item_dict = r.get("item") if isinstance(r.get("item"), dict) else r
                            sym = str(item_dict.get("symbol") or "").strip()
                            ijson = json.dumps(item_dict, ensure_ascii=False)
                            decoded_items.append(item_dict)
                        if sym:
                            norm_rp.append({"symbol": sym, "item_json": ijson})
                    counts["research_pool"] = _insert_table_rows_ignore(conn, "research_pool", norm_rp)
                    conn.execute("INSERT OR IGNORE INTO research_pool_meta(id, version) VALUES (1, 1)")
                    for it in decoded_items:
                        if isinstance(it, dict) and it.get("local_symbol") and it.get("name") and it.get("asset_type"):
                            try:
                                rpool.register_asset(conn, it)
                            except Exception:
                                pass

                # 3. market_watchlist ONLY if local market_watchlist is empty!
                wl_rows = tables_obj.get("market_watchlist")
                if isinstance(wl_rows, list) and wl_rows:
                    existing_wl = int(conn.execute("SELECT COUNT(*) FROM market_watchlist").fetchone()[0])
                    if existing_wl == 0:
                        now_str = datetime.now(timezone.utc).isoformat()
                        norm_wl = []
                        for r in wl_rows:
                            if not isinstance(r, dict) or not r.get("symbol"):
                                continue
                            norm_wl.append({
                                "symbol": str(r["symbol"]),
                                "local_symbol": str(r.get("local_symbol") or r["symbol"].split(".")[-1]),
                                "name": str(r.get("name") or r.get("local_symbol") or r["symbol"]),
                                "asset_type": str(r.get("asset_type") or "EQUITY"),
                                "created_at": str(r.get("created_at") or now_str),
                            })
                        counts["market_watchlist"] = _insert_table_rows_ignore(conn, "market_watchlist", norm_wl)

                # 4. Remaining shared market basics tables (never personal state!)
                for tbl in (
                    "assets",
                    "a_share_universe_assets",
                    "a_share_sector_memberships",
                    "sentiment_daily",
                    "hypotheses",
                    "reports",
                    "sources",
                    "research_source_watchlist",
                    "prediction_model_versions",
                    "daily_predictions",
                    "prediction_evaluations",
                    "research_model_definitions",
                    "research_model_assignments",
                ):
                    t_rows = tables_obj.get(tbl)
                    if isinstance(t_rows, list) and t_rows:
                        counts[tbl] = _insert_table_rows_ignore(conn, tbl, t_rows)
        finally:
            try:
                conn.execute("PRAGMA foreign_keys = ON")
            except Exception:
                pass
            conn.close()

        with _MEM_LOCK:
            _MARKET_BASICS_MEM["identity"] = ident
            _MARKET_BASICS_MEM["done"] = True
            if isinstance(wf_default, dict):
                _MARKET_BASICS_MEM["workflows"] = wf_default
        return {"status": "OK", "inserted": counts}


ensure_domain_reference_hydrated = ensure_market_basics_hydrated


def get_remote_default_workflows() -> dict[str, Any] | None:
    """Return default ``workflows`` from ``/v1/domain/market-fundamentals?kind=market_basics`` when unconfigured locally."""
    if not is_live_remote_enabled():
        return None
    ident = _backend_identity()
    with _MEM_LOCK:
        if _MARKET_BASICS_MEM["identity"] == ident and isinstance(_MARKET_BASICS_MEM.get("workflows"), dict):
            return _MARKET_BASICS_MEM["workflows"]
    wf_disk = _read_json_cache(_cache_dir() / "domain_market_basics_workflows.json", 7 * 86400.0, ident)
    if isinstance(wf_disk, dict):
        with _MEM_LOCK:
            _MARKET_BASICS_MEM["workflows"] = wf_disk
        return wf_disk
    ensure_market_basics_hydrated()
    with _MEM_LOCK:
        wf_mem = _MARKET_BASICS_MEM.get("workflows")
        return wf_mem if isinstance(wf_mem, dict) else None


def ensure_backtest_history_hydrated(symbols: list[str]) -> dict[str, Any]:
    """Hydrate missing ``fundamental_reports``, ``stock_corporate_observations``, and
    ``historical_execution_observations`` for ``symbols`` via ``GET /v1/domain/market-fundamentals?kind=backtest_history``.
    """
    if not is_live_remote_enabled() or not symbols:
        return {"status": "SKIPPED"}
    ensure_market_basics_hydrated()

    ident = _backend_identity()
    pairs = [resolve_symbol_pair(s) for s in symbols if str(s or "").strip()]
    pairs = [(q, l, idx) for q, l, idx in pairs if l]
    if not pairs:
        return {"status": "EMPTY"}

    conn = db.connect()
    try:
        conn.executescript(_BACKTEST_HISTORY_DDL)
        with _MEM_LOCK:
            already = _HISTORY_HYDRATED_SYMS.setdefault(ident, set())
        missing_tokens: list[str] = []
        missing_lsyms: list[str] = []
        for qsym, lsym, _ in pairs:
            if lsym in already:
                continue
            has_exec = conn.execute(
                "SELECT 1 FROM historical_execution_observations WHERE symbol IN (?, ?) LIMIT 1",
                (qsym, lsym),
            ).fetchone()
            has_fund = conn.execute(
                "SELECT 1 FROM fundamental_reports WHERE symbol IN (?, ?) LIMIT 1",
                (lsym, qsym),
            ).fetchone()
            has_corp = conn.execute(
                "SELECT 1 FROM stock_corporate_observations WHERE symbol IN (?, ?) LIMIT 1",
                (qsym, lsym),
            ).fetchone()
            if not (has_exec and (has_fund or has_corp)):
                missing_lsyms.append(lsym)
                if qsym and qsym not in missing_tokens:
                    missing_tokens.append(qsym)
                if lsym and lsym not in missing_tokens:
                    missing_tokens.append(lsym)
    finally:
        conn.close()

    if not missing_tokens:
        return {"status": "CACHED"}

    try:
        res = backend.domain_market_fundamentals("backtest_history", symbols=missing_tokens, timeout=45)
    except backend.BackendError:
        return {"status": "UNAVAILABLE"}

    tables_obj = res.get("tables") if isinstance(res, dict) and isinstance(res.get("tables"), dict) else (res if isinstance(res, dict) else {})
    counts: dict[str, int] = {}
    conn = db.connect()
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript(_BACKTEST_HISTORY_DDL)
        with conn:
            for tbl in (
                "source_documents",
                "source_document_versions",
                "fundamental_reports",
                "fundamental_valuations",
                "daily_fundamental_observations",
                "stock_corporate_observations",
                "historical_execution_observations",
                "fund_nav_observations",
            ):
                rows = tables_obj.get(tbl)
                if tbl == "source_documents" and not rows and isinstance(tables_obj.get("review_documents"), list):
                    rows = tables_obj["review_documents"]
                if isinstance(rows, list) and rows:
                    counts[tbl] = _insert_table_rows_ignore(conn, tbl, rows)
    finally:
        try:
            conn.execute("PRAGMA foreign_keys = ON")
        except Exception:
            pass
        conn.close()

    with _MEM_LOCK:
        _HISTORY_HYDRATED_SYMS.setdefault(ident, set()).update(missing_lsyms)
    return {"status": "OK", "inserted": counts}


ensure_backtest_audit_hydrated = ensure_backtest_history_hydrated


def hydrate_etf_portfolio_research_from_backend(
    *,
    experiment_id: int | None = None,
    run_id: int | None = None,
) -> dict[str, Any]:
    """Hydrate A-share ETF 3-style portfolio research experiments, runs, and benchmark paper accounts
    from ``GET /v1/domain/etf-portfolio-research`` (with HTTP 404 fallback to ``/v1/domain/etf-lab``).
    """
    if not is_live_remote_enabled():
        return {"status": "SKIPPED", "reason": "REMOTE_DISABLED"}
    from contextlib import closing
    from . import etf_lab

    if etf_lab.connect is not db.connect:
        return {"status": "SKIPPED", "reason": "CUSTOM_DB_CONNECT"}

    etf_lab.ensure_schema()
    ident = _backend_identity()
    fetched = False

    with closing(etf_lab.connect()) as conn:
        exp_cnt = int(conn.execute("SELECT COUNT(*) FROM etf_lab_experiments").fetchone()[0])
        pa_cnt = int(conn.execute("SELECT COUNT(*) FROM etf_lab_paper_accounts").fetchone()[0])
    if (exp_cnt == 0 or pa_cnt == 0) and f"{ident}:root" not in etf_lab._REMOTE_ETF_LAB_SYNCED:
        etf_lab._REMOTE_ETF_LAB_SYNCED.add(f"{ident}:root")
        try:
            res = backend.domain_etf_portfolio_research()
            etf_lab._ingest_etf_lab_remote_payload(res)
            fetched = True
        except Exception:
            pass

    if experiment_id is not None:
        need_exp = False
        with closing(etf_lab.connect()) as conn:
            exp_row = conn.execute("SELECT id FROM etf_lab_experiments WHERE id=?", (int(experiment_id),)).fetchone()
            if not exp_row:
                need_exp = True
            else:
                missing_eq = conn.execute(
                    """SELECT r.id FROM etf_lab_runs r
                       WHERE r.experiment_id=? AND r.phase IN ('HOLDOUT','BENCHMARK') AND r.status='COMPLETE'
                         AND NOT EXISTS (SELECT 1 FROM etf_lab_equity eq WHERE eq.run_id=r.id)
                       LIMIT 1""",
                    (int(experiment_id),),
                ).fetchone()
                if missing_eq:
                    need_exp = True
        if need_exp and f"{ident}:exp:{int(experiment_id)}" not in etf_lab._REMOTE_ETF_LAB_SYNCED:
            etf_lab._REMOTE_ETF_LAB_SYNCED.add(f"{ident}:exp:{int(experiment_id)}")
            try:
                res_e = backend.domain_etf_portfolio_research(experiment_id=int(experiment_id))
                etf_lab._ingest_etf_lab_remote_payload(res_e)
                fetched = True
            except Exception:
                pass

    if run_id is not None:
        need_run = False
        with closing(etf_lab.connect()) as conn:
            r_row = conn.execute("SELECT id, status FROM etf_lab_runs WHERE id=?", (int(run_id),)).fetchone()
            if not r_row:
                need_run = True
            elif r_row["status"] == "COMPLETE":
                has_eq = conn.execute("SELECT 1 FROM etf_lab_equity WHERE run_id=? LIMIT 1", (int(run_id),)).fetchone()
                if not has_eq:
                    need_run = True
        if need_run and f"{ident}:run:{int(run_id)}" not in etf_lab._REMOTE_ETF_LAB_SYNCED:
            etf_lab._REMOTE_ETF_LAB_SYNCED.add(f"{ident}:run:{int(run_id)}")
            try:
                res_r = backend.domain_etf_portfolio_research(run_id=int(run_id))
                etf_lab._ingest_etf_lab_remote_payload(res_r)
                fetched = True
            except Exception:
                pass

    return {"status": "OK" if fetched else "CACHED"}


hydrate_etf_lab_from_backend = hydrate_etf_portfolio_research_from_backend


def hydrate_strategy_catalog_from_backend() -> dict[str, Any]:
    """Hydrate preset classic strategies, factor definitions, factor runs, and backtest reference runs
    from ``GET /v1/domain/strategy-catalog`` (with HTTP 404 fallback to ``/v1/domain/strategy-lab``).
    """
    if not is_live_remote_enabled():
        return {"status": "SKIPPED", "reason": "REMOTE_DISABLED"}
    from . import research

    if research.connect is not db.connect:
        return {"status": "SKIPPED", "reason": "CUSTOM_DB_CONNECT"}

    hydrated = research._hydrate_strategy_catalog_from_backend_impl()
    return {"status": "OK" if hydrated else "CACHED"}


hydrate_strategy_lab_from_backend = hydrate_strategy_catalog_from_backend
