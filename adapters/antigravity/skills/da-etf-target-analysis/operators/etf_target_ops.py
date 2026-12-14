# -*- coding: utf-8 -*-
"""L2 Deterministic Operator for `da-etf-target-analysis`.

Provides 8-track A-share ETF prosperity & market breadth rankings, multi-horizon
(5d/20d/60d/120d/1y) relative strength rotation analysis, 7-dimension ETF selection,
and single-ETF deep diagnostics, backed by `app.investment_targets.payload(category="etf")`
with local SQLite fallback.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional


def _ensure_repo_on_syspath() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "app" / "investment_targets.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return parent
    return here.parents[4] if len(here.parents) > 4 else here.parent


REPO_ROOT = _ensure_repo_on_syspath()

ETF_SORT_MAP: Dict[str, str] = {
    "composite": "etf_score",
    "etf_score": "etf_score",
    "return_20d": "return_20d_pct",
    "return_20d_pct": "return_20d_pct",
    "return_60d": "return_60d_pct",
    "return_60d_pct": "return_60d_pct",
    "return_1y": "return_1y_pct",
    "return_1y_pct": "return_1y_pct",
    "sharpe": "sharpe_ratio",
    "sharpe_ratio": "sharpe_ratio",
    "amount_20d": "avg_amount_20d_yi",
    "avg_amount_20d_yi": "avg_amount_20d_yi",
    "max_drawdown": "max_drawdown_1y_pct",
    "max_drawdown_1y_pct": "max_drawdown_1y_pct",
}


def _digits_code(raw: str) -> str:
    m = re.search(r"(\d{6})", str(raw or ""))
    return m.group(1) if m else ""


def _safe_float(val: Any, default: float = -9999.0) -> float:
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _trend_status_label(item: Dict[str, Any]) -> str:
    above20 = bool(item.get("above_ma20"))
    above60 = bool(item.get("above_ma60"))
    if above20 and above60:
        return "均线多头 (站上MA20/60)"
    if above20:
        return "短线修复 (站上MA20)"
    return "均线下方蓄势"


def _classify_rotation_quadrant(tr: Dict[str, Any]) -> str:
    r5 = _safe_float(tr.get("avg_return_5d_pct"), 0.0)
    r20 = _safe_float(tr.get("avg_return_20d_pct"), 0.0)
    r60 = _safe_float(tr.get("avg_return_60d_pct"), 0.0)
    breadth = _safe_float(tr.get("breadth_above_ma20_pct"), 50.0)
    vol_exp = _safe_float(tr.get("avg_volume_expansion"), 1.0)
    accel_5_20 = r5 - (r20 / 4.0)
    if r20 > 0 and r60 > 0 and breadth >= 60.0 and vol_exp >= 1.0:
        return "主升共振加速"
    if r60 <= 0 and r5 > 0 and accel_5_20 > 0.6:
        return "底部右侧反转"
    if r60 > 4.0 and (r5 < 0 or vol_exp < 0.92):
        return "高位放缓分歧"
    if r20 > 0:
        return "温和强势轮动"
    return "弱势缩量退潮"


def _sqlite_etf_fallback() -> Dict[str, Any]:
    """Offline fallback building ETF rankings from local SQLite `assets` + `prices`."""
    from app import db

    etfs: List[Dict[str, Any]] = []
    if db.DB_PATH.is_file():
        conn = sqlite3.connect(str(db.DB_PATH))
        try:
            rows = conn.execute(
                "SELECT id, symbol, exchange_symbol, name FROM assets WHERE market='CN' AND asset_type='ETF' LIMIT 80"
            ).fetchall()
            for aid, sym, ex_sym, name in rows:
                bars = conn.execute(
                    "SELECT trade_date, close, amount FROM prices WHERE asset_id=? ORDER BY trade_date DESC LIMIT 252",
                    (aid,),
                ).fetchall()
                if len(bars) < 5:
                    continue
                bars_asc = list(reversed(bars))
                closes = [float(b[1] or 0.0) for b in bars_asc if float(b[1] or 0.0) > 0]
                amts = [float(b[2] or 0.0) for b in bars_asc]
                if len(closes) < 5:
                    continue
                latest = closes[-1]
                r1 = (latest / closes[-2] - 1.0) * 100.0 if len(closes) >= 2 else 0.0
                r5 = (latest / closes[max(0, len(closes) - 6)] - 1.0) * 100.0
                r20 = (latest / closes[max(0, len(closes) - 21)] - 1.0) * 100.0
                r60 = (latest / closes[max(0, len(closes) - 61)] - 1.0) * 100.0
                r120 = (latest / closes[max(0, len(closes) - 121)] - 1.0) * 100.0
                r1y = (latest / closes[0] - 1.0) * 100.0
                peak = closes[0]
                mdd_abs = 0.0
                rets = []
                for idx in range(1, len(closes)):
                    peak = max(peak, closes[idx])
                    mdd_abs = max(mdd_abs, (peak - closes[idx]) / max(peak, 1e-8) * 100.0)
                    rets.append(closes[idx] / closes[idx - 1] - 1.0)
                mean_r = sum(rets) / max(1, len(rets))
                vol_ann = math.sqrt(sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets))) * math.sqrt(252.0) * 100.0
                sharpe = (mean_r * 252.0 * 100.0 - 1.8) / max(vol_ann, 1.0)
                ma20 = sum(closes[-20:]) / min(20, len(closes))
                ma60 = sum(closes[-60:]) / min(60, len(closes))
                amt20_yi = (sum(amts[-20:]) / min(20, len(amts))) / 1e8 if amts else 0.0
                amt5_yi = (sum(amts[-5:]) / min(5, len(amts))) / 1e8 if amts else 0.0
                vol_ratio = amt5_yi / max(amt20_yi, 1e-4) if amt20_yi > 0 else 1.0
                etf_score = round(min(96.0, max(20.0, 55.0 + 0.7 * r20 + 0.4 * r60 + 6.0 * sharpe - 0.35 * mdd_abs)), 1)
                code6 = _digits_code(sym) or sym
                etfs.append({
                    "symbol": ex_sym or sym,
                    "code": code6,
                    "name": name,
                    "track_id": "local_core_etf",
                    "track_name": "本地核心A股ETF池",
                    "track_short_name": "核心ETF",
                    "latest_price": round(latest, 3),
                    "latest_date": bars_asc[-1][0],
                    "daily_change_pct": round(r1, 2),
                    "return_5d_pct": round(r5, 2),
                    "return_20d_pct": round(r20, 2),
                    "return_60d_pct": round(r60, 2),
                    "return_120d_pct": round(r120, 2),
                    "return_1y_pct": round(r1y, 2),
                    "annualized_volatility_pct": round(vol_ann, 2),
                    "max_drawdown_1y_pct": round(mdd_abs, 2),
                    "sharpe_ratio": round(sharpe, 2),
                    "avg_amount_5d_yi": round(amt5_yi, 2),
                    "avg_amount_20d_yi": round(amt20_yi, 2),
                    "volume_ratio_5d_20d": round(vol_ratio, 2),
                    "ma20": round(ma20, 3),
                    "ma60": round(ma60, 3),
                    "above_ma20": latest >= ma20,
                    "above_ma60": latest >= ma60,
                    "etf_score": etf_score,
                })
        finally:
            conn.close()

    etfs.sort(key=lambda x: x["etf_score"], reverse=True)
    for idx, e in enumerate(etfs, 1):
        e["global_rank"] = idx
        e["track_rank"] = idx

    breadth20 = round(sum(1 for e in etfs if e.get("above_ma20")) / max(1, len(etfs)) * 100.0, 1) if etfs else 0.0
    pos20 = round(sum(1 for e in etfs if e["return_20d_pct"] > 0) / max(1, len(etfs)) * 100.0, 1) if etfs else 0.0
    tracks = [
        {
            "rank": 1,
            "track_id": "local_core_etf",
            "track_name": "本地核心A股ETF池",
            "short_name": "核心ETF",
            "track_thesis": "本地 SQLite 离线行情池回退计算",
            "macro_driver": "基于本地已缓存日频行情无未来函数合成",
            "etf_count": len(etfs),
            "avg_return_5d_pct": round(sum(e["return_5d_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_return_20d_pct": round(sum(e["return_20d_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_return_60d_pct": round(sum(e["return_60d_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_return_120d_pct": round(sum(e["return_120d_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_return_1y_pct": round(sum(e["return_1y_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_volatility_pct": round(sum(e["annualized_volatility_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_max_drawdown_pct": round(sum(e["max_drawdown_1y_pct"] for e in etfs) / max(1, len(etfs)), 2),
            "avg_sharpe": round(sum(e["sharpe_ratio"] for e in etfs) / max(1, len(etfs)), 2),
            "total_daily_amount_5d_yi": round(sum(e["avg_amount_5d_yi"] for e in etfs), 2),
            "total_daily_amount_20d_yi": round(sum(e["avg_amount_20d_yi"] for e in etfs), 2),
            "avg_volume_expansion": 1.0,
            "breadth_above_ma20_pct": breadth20,
            "breadth_positive_20d_pct": pos20,
            "track_score": round(sum(e["etf_score"] for e in etfs) / max(1, len(etfs)), 1),
            "track_regime": "本地离线池",
            "leader_etf": etfs[0] if etfs else None,
            "etfs": etfs,
        }
    ] if etfs else []
    return {
        "summary": {
            "total_etfs": len(etfs),
            "track_count": len(tracks),
            "market_breadth_above_ma20_pct": breadth20,
            "market_breadth_positive_20d_pct": pos20,
            "top_track": tracks[0] if tracks else None,
            "top_etf": etfs[0] if etfs else None,
        },
        "ranked_tracks": tracks,
        "all_etfs_ranked": etfs,
    }


def load_etf_section(*, refresh: bool = False) -> Dict[str, Any]:
    from app import investment_targets

    try:
        raw = investment_targets.payload(category="etf", force=bool(refresh))
        sec = raw.get("etf") if isinstance(raw.get("etf"), dict) else raw
        if isinstance(sec, dict) and isinstance(sec.get("all_etfs_ranked"), list) and sec.get("all_etfs_ranked"):
            out = dict(sec)
            out["_cache"] = raw.get("cache") or {}
            out["_generated_at"] = sec.get("generated_at") or raw.get("generated_at") or ""
            out["_source"] = "investment_targets_cache_or_relay"
            return out
    except Exception:
        pass
    fb = _sqlite_etf_fallback()
    fb["_cache"] = {"cached": False, "offline_fallback": True}
    fb["_generated_at"] = ""
    fb["_source"] = "sqlite_fallback"
    return fb


def _match_track(item: Dict[str, Any], track_filter: str) -> bool:
    flt = str(track_filter or "").strip()
    if not flt or flt.upper() == "ALL":
        return True
    low = flt.lower()
    for field in ("track_id", "track_name", "short_name", "track_short_name", "group"):
        val = str(item.get(field) or "").lower()
        if val and (low == val or low in val):
            return True
    return False


def _match_etf_symbol(item: Dict[str, Any], target: str) -> bool:
    q = str(target or "").strip()
    if not q:
        return False
    ql = q.lower()
    sym = str(item.get("symbol") or "").lower()
    code = str(item.get("code") or "").lower()
    nm = str(item.get("name") or "").lower()
    if ql in (sym, code, nm):
        return True
    q_digits = _digits_code(q)
    if q_digits and q_digits in (_digits_code(sym), _digits_code(code)):
        return True
    return ql in nm or (len(ql) >= 4 and ql in sym)


def _compact_etf_row(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "global_rank": item.get("global_rank"),
        "track_rank": item.get("track_rank"),
        "symbol": item.get("symbol"),
        "code": item.get("code") or _digits_code(str(item.get("symbol") or "")),
        "name": item.get("name"),
        "track_id": item.get("track_id"),
        "track_name": item.get("track_name"),
        "etf_score": item.get("etf_score"),
        "momentum_score": item.get("momentum_score"),
        "risk_efficiency_score": item.get("risk_efficiency_score"),
        "liquidity_flow_score": item.get("liquidity_flow_score"),
        "trend_structure_score": item.get("trend_structure_score"),
        "latest_price": item.get("latest_price"),
        "latest_date": item.get("latest_date"),
        "daily_change_pct": item.get("daily_change_pct"),
        "return_5d_pct": item.get("return_5d_pct"),
        "return_20d_pct": item.get("return_20d_pct"),
        "return_60d_pct": item.get("return_60d_pct"),
        "return_120d_pct": item.get("return_120d_pct"),
        "return_1y_pct": item.get("return_1y_pct"),
        "annualized_volatility_pct": item.get("annualized_volatility_pct"),
        "max_drawdown_1y_pct": item.get("max_drawdown_1y_pct"),
        "sharpe_ratio": item.get("sharpe_ratio"),
        "calmar_ratio": item.get("calmar_ratio"),
        "avg_amount_20d_yi": item.get("avg_amount_20d_yi"),
        "volume_ratio_5d_20d": item.get("volume_ratio_5d_20d"),
        "rsi_14": item.get("rsi_14"),
        "above_ma20": item.get("above_ma20"),
        "above_ma60": item.get("above_ma60"),
        "trend_status": _trend_status_label(item),
    }


def _compact_track_row(tr: Dict[str, Any]) -> Dict[str, Any]:
    leader = tr.get("leader_etf") if isinstance(tr.get("leader_etf"), dict) else {}
    return {
        "rank": tr.get("rank"),
        "track_id": tr.get("track_id"),
        "track_name": tr.get("track_name"),
        "short_name": tr.get("short_name"),
        "track_score": tr.get("track_score"),
        "track_regime": tr.get("track_regime"),
        "rotation_quadrant": _classify_rotation_quadrant(tr),
        "track_thesis": tr.get("track_thesis"),
        "macro_driver": tr.get("macro_driver"),
        "etf_count": tr.get("etf_count"),
        "avg_return_5d_pct": tr.get("avg_return_5d_pct"),
        "avg_return_20d_pct": tr.get("avg_return_20d_pct"),
        "avg_return_60d_pct": tr.get("avg_return_60d_pct"),
        "avg_return_120d_pct": tr.get("avg_return_120d_pct"),
        "avg_return_1y_pct": tr.get("avg_return_1y_pct"),
        "avg_volatility_pct": tr.get("avg_volatility_pct"),
        "avg_max_drawdown_pct": tr.get("avg_max_drawdown_pct"),
        "avg_sharpe": tr.get("avg_sharpe"),
        "total_daily_amount_5d_yi": tr.get("total_daily_amount_5d_yi"),
        "total_daily_amount_20d_yi": tr.get("total_daily_amount_20d_yi"),
        "avg_volume_expansion": tr.get("avg_volume_expansion"),
        "breadth_above_ma20_pct": tr.get("breadth_above_ma20_pct"),
        "breadth_positive_20d_pct": tr.get("breadth_positive_20d_pct"),
        "subscores": {
            "momentum": tr.get("momentum_subscore"),
            "flow": tr.get("flow_subscore"),
            "breadth": tr.get("breadth_subscore"),
            "risk": tr.get("risk_subscore"),
        },
        "leader_etf": {
            "symbol": leader.get("symbol"),
            "code": leader.get("code"),
            "name": leader.get("name"),
            "etf_score": leader.get("etf_score"),
            "return_20d_pct": leader.get("return_20d_pct"),
            "return_60d_pct": leader.get("return_60d_pct"),
            "sharpe_ratio": leader.get("sharpe_ratio"),
            "avg_amount_20d_yi": leader.get("avg_amount_20d_yi"),
        } if leader else None,
    }


def _sort_etfs(items: List[Dict[str, Any]], sort_by: str) -> tuple[str, List[Dict[str, Any]]]:
    raw_key = str(sort_by or "composite").strip().lower()
    if raw_key not in ETF_SORT_MAP:
        valid = ", ".join(["composite", "return_20d", "return_60d", "return_1y", "sharpe", "amount_20d", "max_drawdown"])
        raise ValueError(f"不支持的 ETF 排序维度 {sort_by!r}；可选值：{valid}")
    field = ETF_SORT_MAP[raw_key]
    out = list(items)
    if field == "max_drawdown_1y_pct":
        out.sort(key=lambda x: abs(_safe_float(x.get("max_drawdown_1y_pct"), 9999.0)))
    else:
        out.sort(key=lambda x: _safe_float(x.get(field), -9999.0), reverse=True)
    return field, out


def dispatch_etf_target_analysis(
    action: str = "overview",
    *,
    track: str = "",
    query: str = "",
    sort_by: str = "composite",
    symbol: str = "",
    top: int = 20,
    refresh: bool = False,
) -> Dict[str, Any]:
    act = str(action or "overview").strip().lower()
    if act not in ("overview", "tracks", "rotation", "rank", "diagnose"):
        raise ValueError(f"未知 ETF 标的分析动作：{action!r}（支持 overview / tracks / rotation / rank / diagnose）")

    sec = load_etf_section(refresh=refresh)
    tracks: List[Dict[str, Any]] = list(sec.get("ranked_tracks") or [])
    all_etfs: List[Dict[str, Any]] = list(sec.get("all_etfs_ranked") or [])
    top_n = max(1, min(200, int(top or 20)))

    if act == "overview":
        return {
            "ok": True,
            "skill_id": "da-etf-target-analysis",
            "pillar": "etf",
            "action": "overview",
            "source": sec.get("_source"),
            "as_of_date": sec.get("as_of_date") or (sec.get("summary") or {}).get("as_of_date"),
            "generated_at": sec.get("_generated_at"),
            "cache": sec.get("_cache"),
            "summary": sec.get("summary") or {},
            "ranked_tracks": [_compact_track_row(tr) for tr in tracks],
            "top_etfs": [_compact_etf_row(e) for e in all_etfs[: min(top_n, 10)]],
        }

    if act == "tracks":
        filtered_tracks = [tr for tr in tracks if _match_track(tr, track)]
        return {
            "ok": True,
            "skill_id": "da-etf-target-analysis",
            "pillar": "etf",
            "action": "tracks",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "track_filter": track or "ALL",
            "track_count": len(filtered_tracks),
            "tracks": [_compact_track_row(tr) for tr in filtered_tracks],
        }

    if act == "rotation":
        filtered_tracks = [tr for tr in tracks if _match_track(tr, track)]
        rotation_rows: List[Dict[str, Any]] = []
        for tr in filtered_tracks:
            r5 = _safe_float(tr.get("avg_return_5d_pct"), 0.0)
            r20 = _safe_float(tr.get("avg_return_20d_pct"), 0.0)
            r60 = _safe_float(tr.get("avg_return_60d_pct"), 0.0)
            curve = tr.get("track_curve_120d") if isinstance(tr.get("track_curve_120d"), list) else []
            norms = [float(p.get("norm", 100.0)) for p in curve if isinstance(p, dict) and p.get("norm") is not None]
            peak_norm = max(norms) if norms else 100.0
            latest_norm = norms[-1] if norms else 100.0
            rotation_rows.append({
                "rank": tr.get("rank"),
                "track_id": tr.get("track_id"),
                "track_name": tr.get("track_name"),
                "track_score": tr.get("track_score"),
                "track_regime": tr.get("track_regime"),
                "rotation_quadrant": _classify_rotation_quadrant(tr),
                "horizons_pct": {
                    "5d": tr.get("avg_return_5d_pct"),
                    "20d": tr.get("avg_return_20d_pct"),
                    "60d": tr.get("avg_return_60d_pct"),
                    "120d": tr.get("avg_return_120d_pct"),
                    "1y": tr.get("avg_return_1y_pct"),
                },
                "accel_5d_vs_20d_pct": round(r5 - (r20 / 4.0), 2),
                "accel_20d_vs_60d_pct": round(r20 - (r60 / 3.0), 2),
                "avg_volume_expansion": tr.get("avg_volume_expansion"),
                "total_daily_amount_20d_yi": tr.get("total_daily_amount_20d_yi"),
                "breadth_above_ma20_pct": tr.get("breadth_above_ma20_pct"),
                "breadth_positive_20d_pct": tr.get("breadth_positive_20d_pct"),
                "curve_120d_norm": {
                    "latest": round(latest_norm, 2),
                    "high": round(peak_norm, 2),
                    "low": round(min(norms), 2) if norms else 100.0,
                    "drawdown_from_120d_high_pct": round((latest_norm / max(peak_norm, 1e-8) - 1.0) * 100.0, 2),
                },
                "leader_etf_symbol": (tr.get("leader_etf") or {}).get("symbol") if isinstance(tr.get("leader_etf"), dict) else None,
                "leader_etf_name": (tr.get("leader_etf") or {}).get("name") if isinstance(tr.get("leader_etf"), dict) else None,
            })
        return {
            "ok": True,
            "skill_id": "da-etf-target-analysis",
            "pillar": "etf",
            "action": "rotation",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "track_filter": track or "ALL",
            "track_count": len(rotation_rows),
            "rotation_matrix": rotation_rows,
        }

    if act == "rank":
        if track and track.upper() != "ALL":
            matched_tracks = [tr for tr in tracks if _match_track(tr, track)]
            if matched_tracks and all(isinstance(tr.get("etfs"), list) for tr in matched_tracks):
                seen_syms: set[str] = set()
                pool: List[Dict[str, Any]] = []
                for tr in matched_tracks:
                    for e in tr.get("etfs") or []:
                        sym_k = str(e.get("symbol") or e.get("code") or "")
                        if sym_k not in seen_syms:
                            seen_syms.add(sym_k)
                            pool.append(e)
            else:
                pool = [e for e in all_etfs if _match_track(e, track)]
        else:
            pool = list(all_etfs)

        if query:
            ql = query.strip().lower()
            pool = [
                e
                for e in pool
                if ql in f"{e.get('symbol','')} {e.get('code','')} {e.get('name','')} {e.get('track_name','')} {e.get('group','')}".lower()
            ]
        resolved_field, sorted_etfs = _sort_etfs(pool, sort_by)
        return {
            "ok": True,
            "skill_id": "da-etf-target-analysis",
            "pillar": "etf",
            "action": "rank",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "track_filter": track or "ALL",
            "query": query or "",
            "sort_by": sort_by,
            "resolved_sort_field": resolved_field,
            "supported_sort_dimensions": [
                "composite",
                "return_20d",
                "return_60d",
                "return_1y",
                "sharpe",
                "amount_20d",
                "max_drawdown",
            ],
            "matched_count": len(sorted_etfs),
            "returned_count": min(top_n, len(sorted_etfs)),
            "items": [_compact_etf_row(e) for e in sorted_etfs[:top_n]],
        }

    # act == "diagnose"
    target_sym = str(symbol or query or "").strip()
    if target_sym:
        matched_etf = next((e for e in all_etfs if _match_etf_symbol(e, target_sym)), None)
        if matched_etf is None:
            raise ValueError(f"未在 ETF 优选池中找到标的：{target_sym!r}")
    else:
        matched_etf = all_etfs[0] if all_etfs else None
        if matched_etf is None:
            raise ValueError("当前无可用 ETF 诊断数据")

    parent_track = next((tr for tr in tracks if tr.get("track_id") == matched_etf.get("track_id")), None)
    curve = matched_etf.get("curve_120d") if isinstance(matched_etf.get("curve_120d"), list) else []
    curve_summary = None
    if curve:
        norms = [float(p.get("norm", 100.0)) for p in curve if isinstance(p, dict) and p.get("norm") is not None]
        curve_summary = {
            "bars": len(curve),
            "start_date": curve[0].get("date"),
            "end_date": curve[-1].get("date"),
            "latest_norm": norms[-1] if norms else 100.0,
            "high_norm_120d": max(norms) if norms else 100.0,
            "low_norm_120d": min(norms) if norms else 100.0,
        }

    return {
        "ok": True,
        "skill_id": "da-etf-target-analysis",
        "pillar": "etf",
        "action": "diagnose",
        "source": sec.get("_source"),
        "generated_at": sec.get("_generated_at"),
        "etf": {
            **_compact_etf_row(matched_etf),
            "ma20": matched_etf.get("ma20"),
            "ma60": matched_etf.get("ma60"),
            "ma20_bias_pct": matched_etf.get("ma20_bias_pct"),
            "avg_amount_5d_yi": matched_etf.get("avg_amount_5d_yi"),
            "latest_amount_yi": matched_etf.get("latest_amount_yi"),
            "annualized_return_pct": matched_etf.get("annualized_return_pct"),
            "trading_days": matched_etf.get("trading_days"),
        },
        "parent_track": _compact_track_row(parent_track) if parent_track else None,
        "curve_120d_summary": curve_summary,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="etf_target_ops",
        description="A股ETF赛道景气度与七维优选算子 (da-etf-target-analysis)",
    )
    p.add_argument("--json", action="store_true", help="输出标准 UTF-8 JSON")
    p.add_argument(
        "action",
        nargs="?",
        default="overview",
        choices=["overview", "tracks", "rotation", "rank", "diagnose"],
        help="执行动作：overview | tracks | rotation | rank | diagnose",
    )
    p.add_argument("--track", default="", help="按赛道 ID 或赛道名称关键词筛选")
    p.add_argument("--query", "-q", default="", help="按 ETF 代码、名称或赛道关键词搜索")
    p.add_argument(
        "--sort-by",
        dest="sort_by",
        default="composite",
        help="7 维排序：composite | return_20d | return_60d | return_1y | sharpe | amount_20d | max_drawdown",
    )
    p.add_argument("--symbol", default="", help="单只 ETF 代码或名称（如 512800 / SHSE.512800）")
    p.add_argument("--top", type=int, default=20, help="返回排名条数上限（默认 20）")
    p.add_argument("--refresh", action="store_true", help="强制向数据后端刷新缓存")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    json_flag = "--json" in raw_argv
    clean_argv = [a for a in raw_argv if a != "--json"]
    args = build_arg_parser().parse_args(clean_argv)
    args.json = json_flag or args.json
    try:
        res = dispatch_etf_target_analysis(
            args.action,
            track=args.track,
            query=args.query,
            sort_by=args.sort_by,
            symbol=args.symbol,
            top=args.top,
            refresh=args.refresh,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
