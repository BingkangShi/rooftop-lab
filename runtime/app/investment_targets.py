# -*- coding: utf-8 -*-
"""Application-side Investment Target Analysis (投资标的分析) service.

Fetches the three core investment target analysis sections from the Data Backend
relay (`/v1/investment-targets`):
1. 债基（债券风险、利率环境与底层资产穿透 · 次级贷/次级债排查）
2. A股 ETF（行业分析 · 投赛道景气度排名与赛道内ETF优选）
3. A股个股（固定五步选股流程 · 全行业排查与综合选股排名）

Architecture — Instant-Load Stale-While-Revalidate + Startup Warmup:
- Remote `/v1/investment-targets` returns a ~2.2MB analytical payload (~3–6s cold).
- To guarantee zero blank waiting whenever the user opens「投资标的分析」(inside or
  outside the onboarding tutorial), we keep:
  1) An in-memory TTL cache (5 min full payload / 15s live bond ticker).
  2) A persistent disk warm snapshot under `DATA_LAKE/cache/investment_targets/`
     (plus fallback read from `data_backend_client`'s generic cache).
  3) Single-flight deduplication so concurrent startup warmup + UI preload + user
     click never issue duplicate upstream calls.
  4) Background warmup on server startup (`start_background_warmup()`), so the
     cache is hot before the user even finishes logging in or navigates there.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any
from urllib.parse import urlencode

from . import data_backend_client as backend

_LOCK = threading.RLock()
_MEM_CACHE: dict[tuple[str, str], dict[str, Any]] = {}
_INFLIGHT: dict[tuple[str, str], threading.Event] = {}
_WARMUP_STARTED = False

FULL_TTL_SECONDS = 300.0
BOND_LIVE_TTL_SECONDS = 15.0


def _cache_dir() -> Path:
    return backend.DATA_LAKE / "cache" / "investment_targets"


def _warm_cache_file(cat: str, ind: str) -> Path:
    key = f"{cat or 'all'}::{ind or ''}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    safe_cat = cat or "all"
    return _cache_dir() / f"targets_{safe_cat}_{digest}.json"


def _legacy_backend_cache_file(cat: str, ind: str) -> Path | None:
    try:
        settings = backend.config()
        if not settings:
            return None
        params: dict[str, str] = {}
        if cat:
            params["category"] = cat[:40]
        if ind:
            params["industry"] = ind[:64]
        path = "/v1/investment-targets" + ("?" + urlencode(params) if params else "")
        identity = settings.get("base_url", "") + settings.get("api_key", "") + path
        return backend.DATA_LAKE / "cache" / "data_backend" / (hashlib.sha256(identity.encode()).hexdigest() + ".json")
    except Exception:
        return None


def _read_disk_cache(cat: str, ind: str) -> dict[str, Any] | None:
    candidates = [_warm_cache_file(cat, ind)]
    legacy = _legacy_backend_cache_file(cat, ind)
    if legacy is not None:
        candidates.append(legacy)
    for fp in candidates:
        if not fp.is_file():
            continue
        try:
            snap = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(snap, dict) and isinstance(snap.get("result"), dict):
                return {
                    "result": snap["result"],
                    "fetched_at": snap.get("fetched_at") or "",
                    "saved_ts": float(snap.get("saved_ts") or fp.stat().st_mtime),
                }
        except Exception:
            continue
    return None


def _write_disk_cache(cat: str, ind: str, result: dict[str, Any], fetched_at: str) -> None:
    try:
        folder = _cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
        fp = _warm_cache_file(cat, ind)
        snap = {
            "fetched_at": fetched_at,
            "saved_ts": time.time(),
            "result": result,
        }
        tmp = fp.with_suffix(".tmp")
        tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        tmp.replace(fp)
    except Exception:
        pass


def _ttl_for(cat: str) -> float:
    return BOND_LIVE_TTL_SECONDS if cat == "bond" else FULL_TTL_SECONDS


def _fetch_and_store(cat: str, ind: str) -> dict[str, Any]:
    raw = backend.investment_targets(category=cat, industry=ind)
    now_ts = time.monotonic()
    fetched_at = (raw.get("cache") or {}).get("fetched_at") or datetime.now(timezone.utc).isoformat()
    clean = {k: v for k, v in raw.items() if k != "cache"}
    entry = {
        "result": clean,
        "fetched_at": fetched_at,
        "monotonic_ts": now_ts,
        "wall_ts": time.time(),
    }
    with _LOCK:
        _MEM_CACHE[(cat, ind)] = entry
        # When full payload arrives, also keep bond/etf/stock slices warm in memory
        if cat == "" and ind == "":
            for sub in ("bond", "etf", "stock"):
                if isinstance(clean.get(sub), dict):
                    sub_payload = {
                        "generated_at": clean.get("generated_at"),
                        "category": sub,
                        "summary": clean.get("summary") or {},
                        sub: clean.get(sub),
                    }
                    _MEM_CACHE.setdefault((sub, ""), {
                        "result": sub_payload,
                        "fetched_at": fetched_at,
                        "monotonic_ts": now_ts,
                        "wall_ts": time.time(),
                    })
    _write_disk_cache(cat, ind, clean, fetched_at)
    return {**clean, "cache": {"cached": False, "stale": False, "refreshing": False, "fetched_at": fetched_at}}


def _trigger_background_refresh(cat: str, ind: str) -> bool:
    key = (cat, ind)
    with _LOCK:
        if key in _INFLIGHT:
            return False
        ev = threading.Event()
        _INFLIGHT[key] = ev

    def _worker() -> None:
        try:
            _fetch_and_store(cat, ind)
        except Exception:
            pass
        finally:
            with _LOCK:
                _INFLIGHT.pop(key, None)
            ev.set()

    t = threading.Thread(target=_worker, name=f"targets-refresh-{cat or 'all'}", daemon=True)
    t.start()
    return True


def _hydrate_mem_from_disk(cat: str, ind: str) -> dict[str, Any] | None:
    disk = _read_disk_cache(cat, ind)
    if not disk:
        return None
    age = max(0.0, time.time() - float(disk.get("saved_ts") or 0.0))
    entry = {
        "result": disk["result"],
        "fetched_at": disk.get("fetched_at") or "",
        "monotonic_ts": time.monotonic() - age,
        "wall_ts": float(disk.get("saved_ts") or time.time()),
    }
    with _LOCK:
        _MEM_CACHE[(cat, ind)] = entry
    return entry


def start_background_warmup() -> None:
    """Hydrate disk cache into memory immediately and warm upstream data in background."""
    global _WARMUP_STARTED
    with _LOCK:
        if _WARMUP_STARTED:
            return
        _WARMUP_STARTED = True
    # Instant hydration from previous run's disk snapshot so first request takes <20ms
    _hydrate_mem_from_disk("", "")
    _trigger_background_refresh("", "")


def payload(category: str = "", industry: str = "", *, force: bool = False) -> dict[str, Any]:
    cat = str(category or "").strip().lower()
    if cat not in ("", "all", "bond", "etf", "stock"):
        raise ValueError("不支持的投资标的板块类型，仅支持 bond / etf / stock / all")
    norm_cat = "" if cat == "all" else cat
    ind = str(industry or "").strip()
    key = (norm_cat, ind)
    ttl = _ttl_for(norm_cat)

    if not force:
        with _LOCK:
            entry = _MEM_CACHE.get(key)
        if entry is None:
            entry = _hydrate_mem_from_disk(norm_cat, ind)
        # If asking for a single pillar and full cache is already warm, slice immediately
        if entry is None and norm_cat in ("bond", "etf", "stock") and not ind:
            with _LOCK:
                full_entry = _MEM_CACHE.get(("", ""))
            if full_entry is None:
                full_entry = _hydrate_mem_from_disk("", "")
            if full_entry and isinstance(full_entry["result"].get(norm_cat), dict):
                full_res = full_entry["result"]
                entry = {
                    "result": {
                        "generated_at": full_res.get("generated_at"),
                        "category": norm_cat,
                        "summary": full_res.get("summary") or {},
                        norm_cat: full_res.get(norm_cat),
                    },
                    "fetched_at": full_entry.get("fetched_at") or "",
                    "monotonic_ts": full_entry.get("monotonic_ts") or 0.0,
                }
        if entry is not None:
            age = time.monotonic() - float(entry.get("monotonic_ts") or 0.0)
            is_stale = age >= ttl
            refreshing = False
            if is_stale:
                _trigger_background_refresh(norm_cat, ind)
                refreshing = True
            return {
                **entry["result"],
                "cache": {
                    "cached": True,
                    "stale": is_stale,
                    "refreshing": refreshing,
                    "fetched_at": entry.get("fetched_at") or "",
                },
            }

        # Cold start with no disk cache yet: join in-flight startup warmup if running
        with _LOCK:
            inflight_ev = _INFLIGHT.get(key) or (_INFLIGHT.get(("", "")) if not ind else None)
        if inflight_ev is not None:
            inflight_ev.wait(timeout=20.0)
            with _LOCK:
                entry = _MEM_CACHE.get(key) or (_MEM_CACHE.get(("", "")) if not ind else None)
            if entry is not None:
                res = entry["result"]
                if norm_cat and norm_cat in res and key != ("", ""):
                    res = {
                        "generated_at": res.get("generated_at"),
                        "category": norm_cat,
                        "summary": res.get("summary") or {},
                        norm_cat: res.get(norm_cat),
                    }
                return {
                    **res,
                    "cache": {
                        "cached": True,
                        "stale": False,
                        "refreshing": False,
                        "fetched_at": entry.get("fetched_at") or "",
                    },
                }

    # Forced refresh or cold miss
    with _LOCK:
        existing_ev = _INFLIGHT.get(key)
        if existing_ev is None:
            ev = threading.Event()
            _INFLIGHT[key] = ev
        else:
            ev = None
    if existing_ev is not None:
        existing_ev.wait(timeout=25.0)
        with _LOCK:
            entry = _MEM_CACHE.get(key)
        if entry is not None:
            return {
                **entry["result"],
                "cache": {
                    "cached": True,
                    "stale": False,
                    "refreshing": False,
                    "fetched_at": entry.get("fetched_at") or "",
                },
            }
    try:
        return _fetch_and_store(norm_cat, ind)
    finally:
        if ev is not None:
            with _LOCK:
                _INFLIGHT.pop(key, None)
            ev.set()
