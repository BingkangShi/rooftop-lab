# -*- coding: utf-8 -*-
"""L2 Deterministic Operator for `da-stock-target-analysis`.

Provides the 5-step A-share stock selection framework, 8-industry valuation benchmark
comparison, 10-dimension ranking, and single-stock 5-step deep diagnostic dossier,
backed by `app.investment_targets.payload(category="stock")` with local SQLite fallback.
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

STOCK_SORT_MAP: Dict[str, str] = {
    "composite": "composite_score",
    "composite_score": "composite_score",
    "profitability": "profitability_score",
    "profitability_score": "profitability_score",
    "safety": "safety_score",
    "safety_score": "safety_score",
    "valuation": "valuation_score",
    "valuation_score": "valuation_score",
    "return_risk": "return_risk_score",
    "return_risk_score": "return_risk_score",
    "roe": "roe_pct",
    "roe_pct": "roe_pct",
    "deduct_yoy": "deduct_net_profit_yoy_pct",
    "deduct_net_profit_yoy_pct": "deduct_net_profit_yoy_pct",
    "return_60d": "return_60d_pct",
    "return_60d_pct": "return_60d_pct",
    "sharpe": "sharpe_ratio",
    "sharpe_ratio": "sharpe_ratio",
    "max_drawdown": "max_drawdown_1y_pct",
    "max_drawdown_1y_pct": "max_drawdown_1y_pct",
}

DEFAULT_WORKFLOW_STEPS: List[Dict[str, Any]] = [
    {
        "step_id": "step1_industry",
        "step_number": 1,
        "title": "行业赛道与商业模式校准",
        "weight_pct": 0,
        "description": "将A股标的归入8大核心一级赛道，匹配行业专属估值与质量对标标尺。",
    },
    {
        "step_id": "step2_profitability",
        "step_number": 2,
        "title": "财报盈利质量与单季边际核验",
        "weight_pct": 25,
        "description": "核验最新财报ROE、ROIC、毛净利率、扣非净利同比与单季扣非环比增速。",
    },
    {
        "step_id": "step3_safety_audit",
        "step_number": 3,
        "title": "资产负债表安全与现金流排雷",
        "weight_pct": 20,
        "description": "穿透核查资产负债率、净现比、营运周转及银行不良拨备息差，输出红绿旗标签。",
    },
    {
        "step_id": "step4_valuation",
        "step_number": 4,
        "title": "估值安全边际与历史分位核验",
        "weight_pct": 20,
        "description": "核验PE-TTM、PB三年历史分位、PB-ROE性价比、PEG与股息率安全垫。",
    },
    {
        "step_id": "step5_return_risk",
        "step_number": 5,
        "title": "投资收益弹性、量价趋势与风险回撤合成",
        "weight_pct": 35,
        "description": "合成多周期收益、年化波动、最大回撤、夏普/卡玛比率与MA20/MA60趋势状态。",
    },
]


def _digits_code(raw: str) -> str:
    m = re.search(r"(\d{6})", str(raw or ""))
    return m.group(1) if m else ""


def _safe_float(val: Any, default: float = -9999.0) -> float:
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _sqlite_stock_fallback() -> Dict[str, Any]:
    """Build deterministic offline stock target snapshot from local SQLite when cache/network is cold."""
    from app import db

    rows_out: List[Dict[str, Any]] = []
    if db.DB_PATH.is_file():
        conn = sqlite3.connect(str(db.DB_PATH))
        try:
            assets = conn.execute(
                "SELECT id, symbol, exchange_symbol, name FROM assets WHERE market='CN' AND asset_type IN ('STOCK', 'EQUITY') LIMIT 80"
            ).fetchall()
            for aid, sym, ex_sym, name in assets:
                bars = conn.execute(
                    "SELECT trade_date, close, amount FROM prices WHERE asset_id=? ORDER BY trade_date DESC LIMIT 252",
                    (aid,),
                ).fetchall()
                if len(bars) < 5:
                    continue
                bars_asc = list(reversed(bars))
                closes = [float(b[1] or 0.0) for b in bars_asc if float(b[1] or 0.0) > 0]
                if len(closes) < 5:
                    continue
                latest = closes[-1]
                ret_20 = (latest / closes[max(0, len(closes) - 21)] - 1.0) * 100.0
                ret_60 = (latest / closes[max(0, len(closes) - 61)] - 1.0) * 100.0
                ret_1y = (latest / closes[0] - 1.0) * 100.0
                peak = closes[0]
                mdd = 0.0
                rets = []
                for idx in range(1, len(closes)):
                    peak = max(peak, closes[idx])
                    dd = (closes[idx] / peak - 1.0) * 100.0
                    mdd = min(mdd, dd)
                    rets.append(closes[idx] / closes[idx - 1] - 1.0)
                mean_r = sum(rets) / max(1, len(rets))
                vol_ann = math.sqrt(sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets))) * math.sqrt(252.0) * 100.0
                sharpe = (mean_r * 252.0 * 100.0 - 1.8) / max(vol_ann, 1.0)
                ma20 = sum(closes[-20:]) / min(20, len(closes))
                ma60 = sum(closes[-60:]) / min(60, len(closes))
                rr_score = round(min(96.0, max(25.0, 55.0 + 0.6 * ret_60 + 8.0 * sharpe - 0.5 * abs(mdd))), 1)
                comp_score = round(0.25 * 70.0 + 0.20 * 78.0 + 0.20 * 72.0 + 0.35 * rr_score, 1)
                tier = (
                    "核心首选 (Top Tier)"
                    if comp_score >= 76.0
                    else "重点配置 (Quality Pick)"
                    if comp_score >= 68.0
                    else "跟踪观察 (Watchlist)"
                    if comp_score >= 58.0
                    else "审慎规避 (Caution)"
                )
                code6 = _digits_code(sym) or sym
                rows_out.append({
                    "symbol": ex_sym or sym,
                    "local_symbol": code6,
                    "name": name,
                    "industry_id": "local_sqlite_pool",
                    "industry_name": "本地研究池核心A股",
                    "sector_group": "本地离线回退池",
                    "composite_score": comp_score,
                    "selection_tier": tier,
                    "selection_rationale": f"本地SQLite离线诊断：近60日收益 {ret_60:+.2f}%，最大回撤 {mdd:.2f}%，夏普 {sharpe:.2f}。",
                    "profitability_score": 70.0,
                    "safety_score": 78.0,
                    "valuation_score": 72.0,
                    "return_risk_score": rr_score,
                    "latest_price": round(latest, 2),
                    "latest_date": bars_asc[-1][0],
                    "return_20d_pct": round(ret_20, 2),
                    "return_60d_pct": round(ret_60, 2),
                    "return_1y_pct": round(ret_1y, 2),
                    "annualized_volatility_pct": round(vol_ann, 2),
                    "max_drawdown_1y_pct": round(mdd, 2),
                    "sharpe_ratio": round(sharpe, 2),
                    "ma20": round(ma20, 2),
                    "ma60": round(ma60, 2),
                    "trend_signal": "均线多头" if latest >= ma20 >= ma60 else ("短线修复" if latest >= ma20 else "震荡蓄势"),
                    "green_flags": ["本地SQLite历史日线覆盖完备"],
                    "red_flags": [],
                })
        finally:
            conn.close()

    rows_out.sort(key=lambda x: x["composite_score"], reverse=True)
    for idx, item in enumerate(rows_out, 1):
        item["global_rank"] = idx
        item["industry_rank"] = idx
    return {
        "source": "sqlite_fallback",
        "workflow_steps": DEFAULT_WORKFLOW_STEPS,
        "summary": {
            "total_universe_count": len(rows_out),
            "filtered_stock_count": len(rows_out),
            "industry_count": 1 if rows_out else 0,
            "top_overall_stock": rows_out[0] if rows_out else None,
        },
        "industries_summary": [
            {
                "industry_id": "local_sqlite_pool",
                "industry_name": "本地研究池核心A股",
                "sector_group": "本地离线回退池",
                "valuation_framework": "PE/PB + 量价风险收益比离线估算",
                "stock_count": len(rows_out),
                "avg_composite_score": round(sum(r["composite_score"] for r in rows_out) / max(1, len(rows_out)), 2),
                "top_stock": rows_out[0] if rows_out else None,
            }
        ] if rows_out else [],
        "ranked_stocks": rows_out,
    }


def load_stock_section(*, refresh: bool = False) -> Dict[str, Any]:
    from app import investment_targets

    try:
        raw = investment_targets.payload(category="stock", force=bool(refresh))
        sec = raw.get("stock") if isinstance(raw.get("stock"), dict) else raw
        if isinstance(sec, dict) and isinstance(sec.get("ranked_stocks"), list) and sec.get("ranked_stocks"):
            out = dict(sec)
            out["_cache"] = raw.get("cache") or {}
            out["_generated_at"] = sec.get("generated_at") or raw.get("generated_at") or ""
            out["_source"] = "investment_targets_cache_or_relay"
            return out
    except Exception:
        pass
    fb = _sqlite_stock_fallback()
    fb["_cache"] = {"cached": False, "offline_fallback": True}
    fb["_generated_at"] = ""
    fb["_source"] = "sqlite_fallback"
    return fb


def _compact_stock_row(item: Dict[str, Any]) -> Dict[str, Any]:
    fin = item.get("financials") if isinstance(item.get("financials"), dict) else item
    val = item.get("valuation") if isinstance(item.get("valuation"), dict) else item
    flags = item.get("audit_flags") if isinstance(item.get("audit_flags"), dict) else {}
    greens = flags.get("green_flags") if isinstance(flags.get("green_flags"), list) else (item.get("green_flags") or [])
    reds = flags.get("red_flags") if isinstance(flags.get("red_flags"), list) else (item.get("red_flags") or [])
    return {
        "global_rank": item.get("global_rank"),
        "industry_rank": item.get("industry_rank"),
        "symbol": item.get("symbol"),
        "local_symbol": item.get("local_symbol") or _digits_code(str(item.get("symbol") or "")),
        "name": item.get("name"),
        "industry_id": item.get("industry_id"),
        "industry_name": item.get("industry_name"),
        "sector_group": item.get("sector_group"),
        "selection_tier": item.get("selection_tier"),
        "composite_score": item.get("composite_score"),
        "profitability_score": item.get("profitability_score"),
        "safety_score": item.get("safety_score"),
        "valuation_score": item.get("valuation_score"),
        "return_risk_score": item.get("return_risk_score"),
        "roe_pct": fin.get("roe_pct", item.get("roe_pct")),
        "roe_annualized_pct": fin.get("roe_annualized_pct", item.get("roe_annualized_pct")),
        "deduct_net_profit_yoy_pct": fin.get("deduct_net_profit_yoy_pct", item.get("deduct_net_profit_yoy_pct")),
        "single_quarter_deduct_np_qoq_pct": fin.get(
            "single_quarter_deduct_np_qoq_pct", item.get("single_quarter_deduct_np_qoq_pct")
        ),
        "debt_ratio_pct": fin.get("debt_ratio_pct", item.get("debt_ratio_pct")),
        "cashflow_to_profit": fin.get("cashflow_to_profit", item.get("cashflow_to_profit")),
        "pe_ttm": val.get("pe_ttm", item.get("pe_ttm")),
        "pb": val.get("pb", item.get("pb")),
        "dy_ttm": val.get("dy_ttm", item.get("dy_ttm")),
        "pe_percentile": val.get("pe_percentile", item.get("pe_percentile")),
        "pb_percentile": val.get("pb_percentile", item.get("pb_percentile")),
        "valuation_status": val.get("valuation_status", item.get("valuation_status")),
        "market_cap_yi": val.get("market_cap_yi", item.get("market_cap_yi")),
        "latest_price": item.get("latest_price"),
        "latest_date": item.get("latest_date"),
        "return_20d_pct": item.get("return_20d_pct"),
        "return_60d_pct": item.get("return_60d_pct"),
        "return_1y_pct": item.get("return_1y_pct"),
        "max_drawdown_1y_pct": item.get("max_drawdown_1y_pct"),
        "annualized_volatility_pct": item.get("annualized_volatility_pct"),
        "sharpe_ratio": item.get("sharpe_ratio"),
        "calmar_ratio": item.get("calmar_ratio"),
        "avg_amount_20d_yi": item.get("avg_amount_20d_yi"),
        "trend_signal": item.get("trend_signal"),
        "green_flags": list(greens),
        "red_flags": list(reds),
        "selection_rationale": item.get("selection_rationale"),
    }


def _match_industry(item: Dict[str, Any], industry_filter: str) -> bool:
    flt = str(industry_filter or "").strip()
    if not flt or flt.upper() == "ALL":
        return True
    low = flt.lower()
    for field in ("industry_id", "industry_name", "sector_group"):
        val = str(item.get(field) or "").lower()
        if val and (low == val or low in val):
            return True
    return False


def _match_symbol(item: Dict[str, Any], target: str) -> bool:
    q = str(target or "").strip()
    if not q:
        return False
    ql = q.lower()
    sym = str(item.get("symbol") or "").lower()
    lsym = str(item.get("local_symbol") or "").lower()
    nm = str(item.get("name") or "").lower()
    if ql in (sym, lsym, nm):
        return True
    q_digits = _digits_code(q)
    if q_digits and q_digits in (_digits_code(sym), _digits_code(lsym)):
        return True
    return ql in nm or (len(ql) >= 4 and ql in sym)


def _sort_stocks(items: List[Dict[str, Any]], sort_by: str) -> tuple[str, List[Dict[str, Any]]]:
    raw_key = str(sort_by or "composite").strip().lower()
    if raw_key not in STOCK_SORT_MAP:
        valid = ", ".join(["composite", "profitability", "safety", "valuation", "return_risk", "roe", "deduct_yoy", "return_60d", "sharpe", "max_drawdown"])
        raise ValueError(f"不支持的个股排序字段 {sort_by!r}；可选值：{valid}")
    field = STOCK_SORT_MAP[raw_key]
    out = list(items)
    if field == "max_drawdown_1y_pct":
        out.sort(key=lambda x: abs(_safe_float(x.get("max_drawdown_1y_pct"), 9999.0)))
    elif field in ("roe_pct", "deduct_net_profit_yoy_pct"):
        out.sort(
            key=lambda x: _safe_float(
                (x.get("financials") or {}).get(field) if isinstance(x.get("financials"), dict) else x.get(field),
                -9999.0,
            ),
            reverse=True,
        )
    else:
        out.sort(key=lambda x: _safe_float(x.get(field), -9999.0), reverse=True)
    return field, out


def dispatch_stock_target_analysis(
    action: str = "overview",
    *,
    industry: str = "",
    query: str = "",
    sort_by: str = "composite",
    symbol: str = "",
    top: int = 20,
    refresh: bool = False,
) -> Dict[str, Any]:
    act = str(action or "overview").strip().lower()
    if act not in ("overview", "industries", "rank", "diagnose"):
        raise ValueError(f"未知个股标的分析动作：{action!r}（支持 overview / industries / rank / diagnose）")

    sec = load_stock_section(refresh=refresh)
    all_stocks: List[Dict[str, Any]] = list(sec.get("ranked_stocks") or [])
    industries: List[Dict[str, Any]] = list(sec.get("industries_summary") or [])
    steps: List[Dict[str, Any]] = list(sec.get("workflow_steps") or DEFAULT_WORKFLOW_STEPS)
    top_n = max(1, min(200, int(top or 20)))

    if act == "overview":
        tier_counts: Dict[str, int] = {}
        for s in all_stocks:
            t = str(s.get("selection_tier") or "未分层")
            tier_counts[t] = tier_counts.get(t, 0) + 1
        return {
            "ok": True,
            "skill_id": "da-stock-target-analysis",
            "pillar": "stock",
            "action": "overview",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "cache": sec.get("_cache"),
            "summary": sec.get("summary") or {},
            "tier_distribution": tier_counts,
            "workflow_steps": steps,
            "industries_overview": [
                {
                    "industry_score_rank": ind.get("industry_score_rank", idx + 1),
                    "industry_id": ind.get("industry_id"),
                    "industry_name": ind.get("industry_name"),
                    "sector_group": ind.get("sector_group"),
                    "valuation_framework": ind.get("valuation_framework"),
                    "stock_count": ind.get("stock_count"),
                    "avg_composite_score": ind.get("avg_composite_score"),
                    "avg_roe_annualized_pct": ind.get("avg_roe_annualized_pct"),
                    "avg_pe_ttm": ind.get("avg_pe_ttm"),
                    "avg_pb": ind.get("avg_pb"),
                    "top_stock": ind.get("top_stock"),
                }
                for idx, ind in enumerate(industries)
            ],
            "top_stocks": [_compact_stock_row(s) for s in all_stocks[: min(top_n, 10)]],
        }

    if act == "industries":
        filtered_inds = [ind for ind in industries if _match_industry(ind, industry)]
        return {
            "ok": True,
            "skill_id": "da-stock-target-analysis",
            "pillar": "stock",
            "action": "industries",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "industry_filter": industry or "ALL",
            "industry_count": len(filtered_inds),
            "industries": filtered_inds,
        }

    if act == "rank":
        filtered = [s for s in all_stocks if _match_industry(s, industry)]
        if query:
            ql = query.strip().lower()
            filtered = [
                s
                for s in filtered
                if ql in f"{s.get('symbol','')} {s.get('local_symbol','')} {s.get('name','')} {s.get('industry_name','')} {s.get('selection_rationale','')}".lower()
            ]
        resolved_field, sorted_list = _sort_stocks(filtered, sort_by)
        return {
            "ok": True,
            "skill_id": "da-stock-target-analysis",
            "pillar": "stock",
            "action": "rank",
            "source": sec.get("_source"),
            "generated_at": sec.get("_generated_at"),
            "industry_filter": industry or "ALL",
            "query": query or "",
            "sort_by": sort_by,
            "resolved_sort_field": resolved_field,
            "matched_count": len(sorted_list),
            "returned_count": min(top_n, len(sorted_list)),
            "items": [_compact_stock_row(s) for s in sorted_list[:top_n]],
        }

    # act == "diagnose"
    target_sym = str(symbol or query or "").strip()
    matched = None
    if target_sym:
        matched = next((s for s in all_stocks if _match_symbol(s, target_sym)), None)
        if matched is None:
            raise ValueError(f"未在A股五步选股标的池中找到个股：{target_sym!r}")
    else:
        matched = all_stocks[0] if all_stocks else None
        if matched is None:
            raise ValueError("当前无可用个股诊断数据")

    curve = matched.get("curve_120d") if isinstance(matched.get("curve_120d"), list) else []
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
    flags = matched.get("audit_flags") if isinstance(matched.get("audit_flags"), dict) else {}
    greens = flags.get("green_flags") if isinstance(flags.get("green_flags"), list) else (matched.get("green_flags") or [])
    reds = flags.get("red_flags") if isinstance(flags.get("red_flags"), list) else (matched.get("red_flags") or [])

    return {
        "ok": True,
        "skill_id": "da-stock-target-analysis",
        "pillar": "stock",
        "action": "diagnose",
        "source": sec.get("_source"),
        "generated_at": sec.get("_generated_at"),
        "symbol": matched.get("symbol"),
        "local_symbol": matched.get("local_symbol") or _digits_code(str(matched.get("symbol") or "")),
        "name": matched.get("name"),
        "global_rank": matched.get("global_rank"),
        "industry_rank": matched.get("industry_rank"),
        "selection_tier": matched.get("selection_tier"),
        "composite_score": matched.get("composite_score"),
        "selection_rationale": matched.get("selection_rationale"),
        "score_breakdown": {
            "profitability_score": matched.get("profitability_score"),
            "safety_score": matched.get("safety_score"),
            "valuation_score": matched.get("valuation_score"),
            "return_risk_score": matched.get("return_risk_score"),
            "weights": {
                "profitability": 0.25,
                "safety": 0.20,
                "valuation": 0.20,
                "return_risk": 0.35,
            },
        },
        "five_step_dossier": {
            "step1_industry": matched.get("step1_industry") or {
                "industry_id": matched.get("industry_id"),
                "industry_name": matched.get("industry_name"),
                "sector_group": matched.get("sector_group"),
            },
            "step2_profitability": matched.get("step2_profitability") or {
                "report_date": matched.get("report_date"),
                "roe_pct": matched.get("roe_pct"),
                "roe_annualized_pct": matched.get("roe_annualized_pct"),
                "roic_pct": matched.get("roic_pct"),
                "gross_margin_pct": matched.get("gross_margin_pct"),
                "net_margin_pct": matched.get("net_margin_pct"),
                "revenue_yoy_pct": matched.get("revenue_yoy_pct"),
                "deduct_net_profit_yoy_pct": matched.get("deduct_net_profit_yoy_pct"),
                "single_quarter_deduct_np_qoq_pct": matched.get("single_quarter_deduct_np_qoq_pct"),
            },
            "step3_safety_audit": matched.get("step3_safety_audit") or {
                "debt_ratio_pct": matched.get("debt_ratio_pct"),
                "cashflow_to_profit": matched.get("cashflow_to_profit"),
                "inventory_turnover_days": matched.get("inventory_turnover_days"),
                "receivable_turnover_days": matched.get("receivable_turnover_days"),
                "bank_npl_ratio": matched.get("bank_npl_ratio"),
                "bank_provision_coverage": matched.get("bank_provision_coverage"),
                "bank_nim": matched.get("bank_nim"),
            },
            "step4_valuation": matched.get("step4_valuation") or {
                "pe_ttm": matched.get("pe_ttm"),
                "pb": matched.get("pb"),
                "dy_ttm": matched.get("dy_ttm"),
                "market_cap_yi": matched.get("market_cap_yi"),
                "pe_percentile": matched.get("pe_percentile"),
                "pb_percentile": matched.get("pb_percentile"),
                "pb_roe_ratio": matched.get("pb_roe_ratio"),
                "peg_implied": matched.get("peg_implied"),
                "valuation_status": matched.get("valuation_status"),
            },
            "step5_return_risk": matched.get("step5_return_risk") or {
                "latest_price": matched.get("latest_price"),
                "latest_date": matched.get("latest_date"),
                "return_20d_pct": matched.get("return_20d_pct"),
                "return_60d_pct": matched.get("return_60d_pct"),
                "return_120d_pct": matched.get("return_120d_pct"),
                "return_1y_pct": matched.get("return_1y_pct"),
                "annualized_volatility_pct": matched.get("annualized_volatility_pct"),
                "downside_volatility_pct": matched.get("downside_volatility_pct"),
                "max_drawdown_1y_pct": matched.get("max_drawdown_1y_pct"),
                "sharpe_ratio": matched.get("sharpe_ratio"),
                "calmar_ratio": matched.get("calmar_ratio"),
                "ma20": matched.get("ma20"),
                "ma60": matched.get("ma60"),
                "avg_amount_20d_yi": matched.get("avg_amount_20d_yi"),
                "trend_signal": matched.get("trend_signal"),
            },
        },
        "green_flags": list(greens),
        "red_flags": list(reds),
        "curve_120d_summary": curve_summary,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="stock_target_ops",
        description="A股个股五步选股与深度诊断算子 (da-stock-target-analysis)",
    )
    p.add_argument("--json", action="store_true", help="输出标准 UTF-8 JSON")
    p.add_argument(
        "action",
        nargs="?",
        default="overview",
        choices=["overview", "industries", "rank", "diagnose"],
        help="执行动作：overview | industries | rank | diagnose",
    )
    p.add_argument("--industry", default="", help="按一级行业 ID 或名称关键词筛选")
    p.add_argument("--query", "-q", default="", help="按代码、名称、行业或选股结论搜索")
    p.add_argument(
        "--sort-by",
        dest="sort_by",
        default="composite",
        help="排序维度：composite | profitability | safety | valuation | return_risk | roe | deduct_yoy | return_60d | sharpe | max_drawdown",
    )
    p.add_argument("--symbol", default="", help="单股诊断代码或名称（如 600519.SH / 600519 / 贵州茅台）")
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
        res = dispatch_stock_target_analysis(
            args.action,
            industry=args.industry,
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
