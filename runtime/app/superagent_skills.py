# -*- coding: utf-8 -*-
"""SuperAgent Market Monitoring (盯盘) and Email Notification (发送邮件) skill backend.

Shared by:
- `dsh-superagent-router` (主 Session: schedules/dispatches monitoring & notification jobs)
- `dsh-superagent-worker` (执行器 Session: executes real-time quote checks, yield spread scans,
  portfolio discipline evaluations, target ranking lookups, and SMTP alert delivery)
- Local CLI (`python -m app.cli watch ...` / `python -m app.cli mail ...`)
- Local HTTP gateway (`/api/market-watch` / `/api/mail-notify`)
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import math
import uuid
from typing import Any

from . import alert_engine, investment_targets, mail_delivery, overview_market, portfolio_valuation
from .analytics import calculate_risk_lines, evaluate_discipline
from .db import connect

TZ = timezone(timedelta(hours=8))

YIELD_INSTRUMENTS: tuple[tuple[str, str, str], ...] = (
    ("CNGB.1Y", "中国国债 1Y", "CN"),
    ("CNGB.2Y", "中国国债 2Y", "CN"),
    ("CNGB.5Y", "中国国债 5Y", "CN"),
    ("CNGB.10Y", "中国国债 10Y", "CN"),
    ("CNGB.30Y", "中国国债 30Y", "CN"),
    ("USGB.2Y", "美国国债 2Y", "US"),
    ("USGB.10Y", "美国国债 10Y", "US"),
    ("USGB.30Y", "美国国债 30Y", "US"),
)

CATEGORY_ALIASES: dict[str, str] = {
    "": "",
    "all": "all",
    "bond": "bond",
    "bond_fund": "bond",
    "etf": "etf",
    "stock": "stock",
}


def _now_shanghai() -> str:
    return datetime.now(TZ).isoformat()


def _finite(val: Any) -> float | None:
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _normalize_symbols(symbols: list[str] | tuple[str, ...] | str | None) -> list[str]:
    if not symbols:
        return []
    if isinstance(symbols, str):
        raw = [part.strip() for part in symbols.replace(";", ",").split(",")]
    else:
        raw = []
        for item in symbols:
            if isinstance(item, str):
                raw.extend(part.strip() for part in item.replace(";", ",").split(","))
    seen: set[str] = set()
    output: list[str] = []
    for sym in raw:
        up = sym.upper()
        if up and up not in seen:
            seen.add(up)
            output.append(up)
    return output


def _symbol_candidates(symbol: str) -> list[str]:
    sym = symbol.strip().upper()
    candidates = [sym]
    if sym.startswith(("SHSE.", "SZSE.", "BJSE.")):
        prefix, code = sym.split(".", 1)
        candidates.append(code)
        suffix = {"SHSE": "SH", "SZSE": "SZ", "BJSE": "BJ"}[prefix]
        candidates.append(f"{code}.{suffix}")
    elif sym.endswith((".SH", ".SZ", ".BJ")) and "." in sym:
        code, suffix = sym.rsplit(".", 1)
        prefix = {"SH": "SHSE", "SZ": "SZSE", "BJ": "BJSE"}[suffix]
        candidates.append(f"{prefix}.{code}")
        candidates.append(code)
    elif len(sym) == 6 and sym.isdigit():
        exch = "SHSE" if sym.startswith(("5", "6", "9")) else ("BJSE" if sym.startswith(("4", "8")) else "SZSE")
        suffix = {"SHSE": "SH", "SZSE": "SZ", "BJSE": "BJ"}[exch]
        candidates.append(f"{exch}.{sym}")
        candidates.append(f"{sym}.{suffix}")
    return list(dict.fromkeys(candidates))


def _query_latest_quote(conn, symbol: str, fallback_name: str | None = None, asset_type: str = "EQUITY") -> dict | None:
    candidates = _symbol_candidates(symbol)
    placeholders = ",".join("?" for _ in candidates)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    quote_row = None
    if "quote_snapshots" in tables:
        quote_row = conn.execute(
            f"""SELECT q.asset_symbol AS symbol, q.asset_name AS name, q.price, q.previous_close,
                       q.open, q.high, q.low, q.change_value, q.change_pct, q.volume, q.amount,
                       q.observed_at, q.captured_at, ds.code AS source
                FROM quote_snapshots q
                JOIN data_sources ds ON ds.id = q.source_id
                WHERE q.asset_symbol IN ({placeholders})
                ORDER BY julianday(q.observed_at) DESC,
                         CASE ds.code WHEN 'emquant' THEN 0 ELSE 1 END,
                         q.captured_at DESC
                LIMIT 1""",
            tuple(candidates),
        ).fetchone()

    daily_row = None
    if "market_daily_bars" in tables:
        daily_row = conn.execute(
            f"""SELECT b.asset_symbol AS symbol, b.close AS price, b.open, b.high, b.low,
                       b.volume, b.amount, b.trade_date AS observed_at, ds.code AS source,
                       (b.close / (
                           SELECT b2.close FROM market_daily_bars b2
                           WHERE b2.asset_symbol = b.asset_symbol
                             AND b2.source_id = b.source_id
                             AND b2.adjust_mode = 'none'
                             AND b2.trade_date < b.trade_date
                           ORDER BY b2.trade_date DESC LIMIT 1
                       ) - 1) * 100 AS change_pct
                FROM market_daily_bars b
                JOIN data_sources ds ON ds.id = b.source_id
                WHERE b.asset_symbol IN ({placeholders}) AND b.adjust_mode = 'none'
                ORDER BY b.trade_date DESC, b.captured_at DESC
                LIMIT 1""",
            tuple(candidates),
        ).fetchone()

    if quote_row and (not daily_row or str(quote_row["observed_at"])[:10] >= str(daily_row["observed_at"])[:10]):
        price = _finite(quote_row["price"])
        prev = _finite(quote_row["previous_close"])
        chg_val = _finite(quote_row["change_value"])
        chg_pct = _finite(quote_row["change_pct"])
        if chg_pct is None and price is not None and prev is not None and prev > 0:
            chg_val = price - prev
            chg_pct = chg_val / prev * 100.0
        return {
            "symbol": symbol,
            "matched_symbol": quote_row["symbol"],
            "name": quote_row["name"] or fallback_name or symbol,
            "asset_type": asset_type,
            "price": price,
            "previous_close": prev,
            "open": _finite(quote_row["open"]),
            "high": _finite(quote_row["high"]),
            "low": _finite(quote_row["low"]),
            "change_value": round(chg_val, 4) if chg_val is not None else None,
            "change_pct": round(chg_pct, 4) if chg_pct is not None else None,
            "volume": _finite(quote_row["volume"]),
            "amount": _finite(quote_row["amount"]),
            "observed_at": quote_row["observed_at"],
            "source": quote_row["source"],
            "frequency": "quote",
        }

    if daily_row:
        price = _finite(daily_row["price"])
        chg_pct = _finite(daily_row["change_pct"])
        return {
            "symbol": symbol,
            "matched_symbol": daily_row["symbol"],
            "name": fallback_name or symbol,
            "asset_type": asset_type,
            "price": price,
            "previous_close": None,
            "open": _finite(daily_row["open"]),
            "high": _finite(daily_row["high"]),
            "low": _finite(daily_row["low"]),
            "change_value": None,
            "change_pct": round(chg_pct, 4) if chg_pct is not None else None,
            "volume": _finite(daily_row["volume"]),
            "amount": _finite(daily_row["amount"]),
            "observed_at": daily_row["observed_at"],
            "source": daily_row["source"],
            "frequency": "daily",
        }
    return None


def _query_yields(conn) -> dict:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    tenors: dict[str, dict] = {}
    items: list[dict] = []

    for sym, label, country in YIELD_INSTRUMENTS:
        quote_row = None
        if "quote_snapshots" in tables:
            quote_row = conn.execute(
                """SELECT q.price, q.previous_close, q.change_value, q.change_pct,
                          q.observed_at, ds.code AS source
                   FROM quote_snapshots q
                   JOIN data_sources ds ON ds.id = q.source_id
                   WHERE q.asset_symbol = ?
                   ORDER BY julianday(q.observed_at) DESC, q.captured_at DESC
                   LIMIT 1""",
                (sym,),
            ).fetchone()
        series_row = None
        if "research_series_observations" in tables:
            series_row = conn.execute(
                """SELECT r.value AS price, r.data_date AS observed_at, ds.code AS source
                   FROM research_series_observations r
                   JOIN data_sources ds ON ds.id = r.source_id
                   WHERE r.symbol = ?
                   ORDER BY r.data_date DESC, r.observed_at DESC
                   LIMIT 1""",
                (sym,),
            ).fetchone()

        yield_pct = None
        prev_pct = None
        change_bps = None
        observed_at = None
        source = None
        frequency = None

        if series_row:
            yield_pct = _finite(series_row["price"])
            observed_at = series_row["observed_at"]
            source = series_row["source"]
            frequency = "daily"

        if quote_row and (not series_row or str(quote_row["observed_at"])[:10] >= str(series_row["observed_at"])[:10]):
            q_price = _finite(quote_row["price"])
            if q_price is not None:
                yield_pct = q_price
                prev_pct = _finite(quote_row["previous_close"])
                if prev_pct is not None and prev_pct > 0:
                    change_bps = round((yield_pct - prev_pct) * 100.0, 2)
                observed_at = quote_row["observed_at"]
                source = quote_row["source"]
                frequency = "quote"

        entry = {
            "symbol": sym,
            "name": label,
            "country": country,
            "unit": "%",
            "price": round(yield_pct, 4) if yield_pct is not None else None,
            "yield_pct": round(yield_pct, 4) if yield_pct is not None else None,
            "previous_close": round(prev_pct, 4) if prev_pct is not None else None,
            "change_bps": change_bps,
            "observed_at": observed_at,
            "source": source,
            "frequency": frequency,
        }
        tenors[sym] = entry
        items.append(entry)

    c1 = tenors.get("CNGB.1Y", {}).get("yield_pct")
    c2 = tenors.get("CNGB.2Y", {}).get("yield_pct")
    c5 = tenors.get("CNGB.5Y", {}).get("yield_pct")
    c10 = tenors.get("CNGB.10Y", {}).get("yield_pct")
    c30 = tenors.get("CNGB.30Y", {}).get("yield_pct")
    u2 = tenors.get("USGB.2Y", {}).get("yield_pct")
    u10 = tenors.get("USGB.10Y", {}).get("yield_pct")
    u30 = tenors.get("USGB.30Y", {}).get("yield_pct")

    spread_10y_1y = round(c10 - c1, 4) if (c10 is not None and c1 is not None) else None
    spread_10y_1y_bp = round((c10 - c1) * 100.0, 2) if (c10 is not None and c1 is not None) else None
    spread_30y_10y_bp = round((c30 - c10) * 100.0, 2) if (c30 is not None and c10 is not None) else None
    us_cn_10y_bp = round((u10 - c10) * 100.0, 2) if (u10 is not None and c10 is not None) else None

    if spread_10y_1y_bp is None:
        curve_regime = "UNKNOWN"
    elif spread_10y_1y_bp < 0:
        curve_regime = "INVERTED"
    elif spread_10y_1y_bp < 35:
        curve_regime = "FLAT"
    elif spread_10y_1y_bp > 85:
        curve_regime = "STEEP"
    else:
        curve_regime = "NORMAL"

    return {
        "tenors": tenors,
        "items": items,
        "cngb_1y": c1,
        "cngb_2y": c2,
        "cngb_5y": c5,
        "cngb_10y": c10,
        "cngb_30y": c30,
        "usgb_2y": u2,
        "usgb_10y": u10,
        "usgb_30y": u30,
        "term_spread_10y_1y": spread_10y_1y,
        "term_spread_10y_1y_bp": spread_10y_1y_bp,
        "term_spread_30y_10y_bp": spread_30y_10y_bp,
        "us_cn_10y_spread_bp": us_cn_10y_bp,
        "curve_regime": curve_regime,
    }


def _enrich_portfolio(conn, quote_map: dict[str, dict]) -> dict:
    raw_portfolio = portfolio_valuation.portfolio_payload(conn)
    positions = []
    breaches = []

    for pos in raw_portfolio.get("positions", []):
        item = dict(pos)
        sym = item.get("symbol", "")
        q_entry = quote_map.get(sym)
        if q_entry is None:
            for cand in _symbol_candidates(sym):
                if cand in quote_map:
                    q_entry = quote_map[cand]
                    break

        cur_price = _finite(item.get("current_price"))
        if (not item.get("has_reliable_price") or cur_price is None or cur_price <= 0) and q_entry and _finite(q_entry.get("price")):
            cur_price = float(q_entry["price"])
            item["current_price"] = cur_price
            item["price_observed_at"] = item.get("price_observed_at") or q_entry.get("observed_at")
            item["price_source"] = item.get("price_source") or q_entry.get("source")

        cost_price = _finite(item.get("cost_price"))
        qty = _finite(item.get("quantity"))
        high_price = _finite(item.get("highest_since_entry")) or cur_price

        if item.get("lines") is None and cost_price and cost_price > 0 and cur_price and cur_price > 0:
            high_val = max(high_price or cur_price, cur_price)
            lines = dict(
                calculate_risk_lines(
                    cost_price,
                    cur_price,
                    high_val,
                    str(item.get("market") or "CN"),
                    str(item.get("asset_type") or "EQUITY"),
                )
            )
            discipline = dict(evaluate_discipline(cur_price, lines))
            item["lines"] = lines
            item["discipline"] = discipline
            if qty and qty > 0:
                item["market_value"] = round(qty * cur_price, 2)
            item["pnl_pct"] = round((cur_price / cost_price - 1.0) * 100.0, 4)

        lines = item.get("lines")
        discipline = item.get("discipline")
        if isinstance(lines, dict) and isinstance(discipline, dict):
            item["cost"] = lines.get("cost")
            item["stop_loss"] = lines.get("stop_loss")
            item["take_profit"] = lines.get("take_profit")
            item["action"] = discipline.get("action")
            if discipline.get("action") and discipline.get("action") != "HOLD_DISCIPLINE":
                breaches.append(
                    {
                        "symbol": sym,
                        "name": item.get("name") or sym,
                        "current_price": cur_price,
                        "pnl_pct": round(float(item["pnl_pct"]), 4) if _finite(item.get("pnl_pct")) is not None else None,
                        "cost": lines.get("cost"),
                        "stop_loss": lines.get("stop_loss"),
                        "take_profit": lines.get("take_profit"),
                        "buy_watch": lines.get("buy_watch"),
                        "action": discipline.get("action"),
                        "severity": discipline.get("severity", "warning"),
                        "reason": discipline.get("reason", ""),
                        "price_observed_at": item.get("price_observed_at"),
                    }
                )
        positions.append(item)

    return {
        **raw_portfolio,
        "positions": positions,
        "discipline_breaches": breaches,
        "breach_count": len(breaches),
    }


def _fetch_rankings(category: str | None) -> dict:
    raw_cat = str(category or "").strip().lower()
    if raw_cat not in CATEGORY_ALIASES:
        raise ValueError(f"不支持的投资标的板块类型: {category}，仅支持 bond_fund / bond / etf / stock / all")
    mapped_cat = CATEGORY_ALIASES[raw_cat]
    try:
        data = investment_targets.payload(category=mapped_cat)
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "category": raw_cat or "all",
            "error": str(exc),
            "bond_fund": [],
            "etf": [],
            "stock": [],
        }

    bond_section = data.get("bond") or {}
    etf_section = data.get("etf") or {}
    stock_section = data.get("stock") or {}

    bond_top = list(bond_section.get("ranked_targets") or [])[:10]
    etf_top = list(etf_section.get("all_etfs_ranked") or [])[:10]
    etf_tracks = list(etf_section.get("ranked_tracks") or [])[:5]
    stock_top = list(stock_section.get("ranked_stocks") or [])[:10]
    stock_industries = list(stock_section.get("industries_summary") or [])[:5]

    return {
        "status": "OK",
        "category": raw_cat or "all",
        "generated_at": data.get("generated_at"),
        "bond_fund": bond_top,
        "etf": etf_top,
        "etf_tracks": etf_tracks,
        "stock": stock_top,
        "stock_industries": stock_industries,
    }


def market_watch_snapshot(
    symbols: list[str] | None = None,
    category: str | None = None,
    include_yields: bool = True,
    include_portfolio: bool = True,
    include_alerts: bool = True,
    include_rankings: bool = False,
    threshold_pct: float = 2.0,
) -> dict:
    """Real-time 2s market monitoring, treasury yield curve, portfolio discipline, and target rankings."""
    threshold = float(threshold_pct if threshold_pct is not None else 2.0)
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("threshold_pct 必须是有限正数")

    requested_symbols = _normalize_symbols(symbols)

    # Attempt fast non-blocking 2-second live quote pull from Data Backend if configured
    live_refresh: dict[str, Any] = {"status": "SKIPPED", "quotes": 0}
    try:
        from . import remote_market
        live_refresh = remote_market.refresh_live_quotes(overview_only=True, extra_symbols=requested_symbols or None)
    except Exception as exc:
        live_refresh = {"status": "LOCAL_CACHE", "quotes": 0, "note": str(exc)}

    with closing(connect()) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS research_series_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                source_id INTEGER NOT NULL,
                data_date TEXT NOT NULL,
                value REAL NOT NULL,
                observed_at TEXT NOT NULL
            )"""
        )
        overview = overview_market.payload(conn)
        indices = overview.get("markets", [])
        yields_data = _query_yields(conn) if include_yields else None

        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        asset_meta: dict[str, tuple[str, str]] = {}
        if "assets" in tables:
            for row in conn.execute("SELECT symbol, name, asset_type, exchange_symbol FROM assets"):
                asset_meta[row["symbol"].upper()] = (row["name"], row["asset_type"])
                if row["exchange_symbol"]:
                    asset_meta[row["exchange_symbol"].upper()] = (row["name"], row["asset_type"])
        if "research_pool" in tables:
            try:
                from . import research_pool
                for item in research_pool.items():
                    asset_meta.setdefault(item["symbol"].upper(), (item["name"], item["asset_type"]))
                    asset_meta.setdefault(item["local_symbol"].upper(), (item["name"], item["asset_type"]))
            except Exception:
                pass

        watch_symbols: list[str] = []
        if "market_watchlist" in tables:
            for row in conn.execute("SELECT symbol, local_symbol, name, asset_type FROM market_watchlist ORDER BY created_at, symbol"):
                lsym = (row["local_symbol"] or row["symbol"]).upper()
                asset_meta.setdefault(lsym, (row["name"], row["asset_type"]))
                asset_meta.setdefault(row["symbol"].upper(), (row["name"], row["asset_type"]))
                if lsym not in watch_symbols:
                    watch_symbols.append(lsym)

        held_symbols: list[str] = []
        if "positions" in tables and "assets" in tables:
            for row in conn.execute("SELECT a.symbol, a.name, a.asset_type FROM positions p JOIN assets a ON a.id = p.asset_id"):
                sym = row["symbol"].upper()
                asset_meta.setdefault(sym, (row["name"], row["asset_type"]))
                if sym not in held_symbols:
                    held_symbols.append(sym)

        target_symbols: list[str] = []
        for sym in requested_symbols + held_symbols + watch_symbols:
            if sym not in target_symbols:
                target_symbols.append(sym)

        if not target_symbols and "quote_snapshots" in tables:
            for row in conn.execute(
                """SELECT DISTINCT asset_symbol, asset_name
                   FROM quote_snapshots
                   WHERE asset_symbol NOT LIKE 'CNGB.%' AND asset_symbol NOT LIKE 'USGB.%'
                   ORDER BY captured_at DESC LIMIT 25"""
            ):
                sym = row["asset_symbol"].upper()
                asset_meta.setdefault(sym, (row["asset_name"], "EQUITY"))
                if sym not in target_symbols:
                    target_symbols.append(sym)

        quotes: list[dict] = []
        quote_map: dict[str, dict] = {}
        for idx_row in indices:
            if idx_row.get("price") is not None:
                quote_map[idx_row["symbol"].upper()] = idx_row

        for sym in target_symbols:
            name_hint, type_hint = asset_meta.get(sym, (None, "EQUITY"))
            q_row = _query_latest_quote(conn, sym, fallback_name=name_hint, asset_type=type_hint)
            if q_row is not None:
                quotes.append(q_row)
                quote_map[sym.upper()] = q_row
                quote_map[q_row["matched_symbol"].upper()] = q_row

        portfolio_data = _enrich_portfolio(conn, quote_map) if include_portfolio else None

        recent_alerts: list[dict] = []
        if include_alerts and "alert_outbox" in tables:
            recent_alerts = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, dedupe_key, subject, status, created_at, sent_at, error FROM alert_outbox ORDER BY id DESC LIMIT 10"
                )
            ]

    anomalies: list[dict] = []
    signals: list[dict] = []
    seen_anomaly_symbols: set[str] = set()

    for q_row in quotes + indices:
        sym = q_row.get("symbol")
        chg_pct = _finite(q_row.get("change_pct"))
        price = _finite(q_row.get("price"))
        if not sym or chg_pct is None or price is None:
            continue
        if abs(chg_pct) >= threshold and sym not in seen_anomaly_symbols:
            seen_anomaly_symbols.add(sym)
            direction = "SURGE" if chg_pct > 0 else "DROP"
            severity = "critical" if abs(chg_pct) >= threshold * 2.0 else "warning"
            reason = f"{q_row.get('name') or sym}({sym}) 盘中涨跌幅 {chg_pct:+.2f}% 触及异动阈值 (±{threshold:.2f}%)"
            anomaly = {
                "kind": "PRICE_THRESHOLD",
                "symbol": sym,
                "name": q_row.get("name") or sym,
                "price": price,
                "change_pct": round(chg_pct, 4),
                "threshold_pct": threshold,
                "direction": direction,
                "severity": severity,
                "observed_at": q_row.get("observed_at") or q_row.get("trade_date"),
                "reason": reason,
            }
            anomalies.append(anomaly)
            signals.append(
                {
                    "signal_type": "INTRADAY_MOVER",
                    "symbol": sym,
                    "name": q_row.get("name") or sym,
                    "action": "WATCH_SURGE" if chg_pct > 0 else "RISK_ALERT",
                    "severity": severity,
                    "rationale": reason,
                }
            )

    if portfolio_data:
        for breach in portfolio_data.get("discipline_breaches", []):
            sym = breach["symbol"]
            reason = (
                f"{breach['name']}({sym}) {breach['reason']} "
                f"(当前价 {breach['current_price']}，成本 {breach['cost']}，止损 {breach['stop_loss']}，止盈 {breach['take_profit']})"
            )
            anomalies.append(
                {
                    "kind": "DISCIPLINE_LINE",
                    "symbol": sym,
                    "name": breach["name"],
                    "price": breach["current_price"],
                    "change_pct": breach.get("pnl_pct"),
                    "action": breach["action"],
                    "severity": breach["severity"],
                    "cost": breach["cost"],
                    "stop_loss": breach["stop_loss"],
                    "take_profit": breach["take_profit"],
                    "observed_at": breach.get("price_observed_at"),
                    "reason": reason,
                }
            )
            signals.append(
                {
                    "signal_type": "PORTFOLIO_DISCIPLINE",
                    "symbol": sym,
                    "name": breach["name"],
                    "action": breach["action"],
                    "severity": breach["severity"],
                    "rationale": reason,
                }
            )

    if yields_data and yields_data.get("term_spread_10y_1y_bp") is not None:
        spread_bp = yields_data["term_spread_10y_1y_bp"]
        c10 = yields_data.get("cngb_10y")
        c1 = yields_data.get("cngb_1y")
        signals.append(
            {
                "signal_type": "MACRO_YIELD_CURVE",
                "symbol": "CNGB.10Y-1Y",
                "name": "中债10Y-1Y期限利差",
                "action": yields_data["curve_regime"],
                "severity": "warning" if yields_data["curve_regime"] in ("INVERTED", "FLAT") else "normal",
                "rationale": f"中国国债10Y({c10}%) - 1Y({c1}%) 期限利差为 {spread_bp:+.1f}bp，曲线形态: {yields_data['curve_regime']}",
            }
        )

    rankings_data = _fetch_rankings(category) if (include_rankings or bool(category)) else None
    as_of = _now_shanghai()

    return {
        "status": "OK",
        "ok": True,
        "as_of": as_of,
        "threshold_pct": threshold,
        "live_refresh": live_refresh,
        "summary": {
            "indices_count": len(indices),
            "quotes_count": len(quotes),
            "anomaly_count": len(anomalies),
            "signal_count": len(signals),
            "held_positions": portfolio_data.get("total_positions", 0) if portfolio_data else 0,
            "discipline_breaches": portfolio_data.get("breach_count", 0) if portfolio_data else 0,
            "cngb_10y": yields_data.get("cngb_10y") if yields_data else None,
            "cngb_1y": yields_data.get("cngb_1y") if yields_data else None,
            "term_spread_10y_1y_bp": yields_data.get("term_spread_10y_1y_bp") if yields_data else None,
        },
        "indices": indices,
        "quotes": quotes,
        "yields": yields_data,
        "portfolio": portfolio_data,
        "anomalies": anomalies,
        "signals": signals,
        "alerts": recent_alerts if include_alerts else None,
        "rankings": rankings_data,
    }


def format_market_digest(snapshot: dict) -> str:
    """Format a `market_watch_snapshot` dictionary into a concise human-readable email body."""
    lines = [
        f"【RoofTop Lab · 实时盯盘与纪律监控简报】",
        f"生成时间：{snapshot.get('as_of', _now_shanghai())}",
        "",
    ]

    yields_data = snapshot.get("yields") or {}
    if yields_data:
        c1 = yields_data.get("cngb_1y")
        c5 = yields_data.get("cngb_5y")
        c10 = yields_data.get("cngb_10y")
        c30 = yields_data.get("cngb_30y")
        sp = yields_data.get("term_spread_10y_1y_bp")
        lines.append("一、国债收益率与宏观利差")
        lines.append(
            f"  - 中国国债收益率：1Y={c1 if c1 is not None else '--'}% | "
            f"5Y={c5 if c5 is not None else '--'}% | "
            f"10Y={c10 if c10 is not None else '--'}% | "
            f"30Y={c30 if c30 is not None else '--'}%"
        )
        lines.append(
            f"  - 10Y-1Y 期限利差：{f'{sp:+.1f}bp' if sp is not None else '--'} "
            f"（形态：{yields_data.get('curve_regime', 'UNKNOWN')}）"
        )
        lines.append("")

    indices = [r for r in (snapshot.get("indices") or []) if r.get("price") is not None]
    if indices:
        lines.append("二、核心指数实时行情")
        for idx in indices[:8]:
            chg = idx.get("change_pct")
            chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else "--"
            lines.append(f"  - {idx.get('name', idx['symbol'])} ({idx['symbol']}): {idx['price']} ({chg_str})")
        lines.append("")

    quotes = snapshot.get("quotes") or []
    if quotes:
        lines.append("三、重点观察与自选标的")
        for q in quotes[:12]:
            chg = q.get("change_pct")
            chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else "--"
            lines.append(f"  - {q.get('name', q['symbol'])} ({q['symbol']}): {q.get('price')} ({chg_str})")
        lines.append("")

    anomalies = snapshot.get("anomalies") or []
    lines.append(f"四、盘中异动与持仓纪律触发（共 {len(anomalies)} 项）")
    if anomalies:
        for item in anomalies:
            lines.append(f"  * [{item.get('severity', 'warning').upper()}] {item.get('reason')}")
    else:
        lines.append("  - 当前无超阈值异动或纪律线突破。")
    lines.append("")
    lines.append("（注：本邮件由 dsh-superagent 自动盯盘生成，仅用于研究与风险纪律复核，不执行任何真实交易。）")
    return "\n".join(lines)


def email_notify_action(
    action: str = "status",
    subject: str | None = None,
    body: str | None = None,
    dedupe_key: str | None = None,
    send_now: bool = True,
    include_market_digest: bool = False,
    symbols: list[str] | None = None,
) -> dict:
    """Execute email notification operations (`status`, `send`, `alert_cycle`, `market_digest`, `flush`)."""
    mail_delivery.setup()
    act = str(action or "status").strip().lower()
    if act == "digest":
        act = "market_digest"

    if act == "status":
        state = mail_delivery.payload()
        return {
            "status": "OK",
            "ok": True,
            "action": "status",
            "smtp": state["settings"],
            "settings": state["settings"],
            "outbox": state["outbox"],
        }

    if act == "alert_cycle":
        cycle = alert_engine.run_alert_cycle(send=bool(send_now))
        return {
            "status": "OK",
            "ok": True,
            "action": "alert_cycle",
            "send_now": bool(send_now),
            **cycle,
            "smtp": mail_delivery.smtp_status(),
        }

    if act == "flush":
        delivery = mail_delivery.send_pending()
        state = mail_delivery.payload()
        return {
            "status": "OK",
            "ok": True,
            "action": "flush",
            "delivery": delivery,
            "smtp": state["settings"],
            "outbox": state["outbox"],
        }

    if act == "market_digest":
        snapshot = market_watch_snapshot(
            symbols=symbols,
            include_yields=True,
            include_portfolio=True,
            include_alerts=False,
        )
        digest_text = format_market_digest(snapshot)
        final_subject = (subject or "").strip() or f"[RoofTop Lab] 实时盯盘与纪律简报 ({snapshot['as_of'][:16].replace('T', ' ')})"
        final_body = f"{body.strip()}\n\n{digest_text}" if (body and body.strip()) else digest_text
        key = (dedupe_key or "").strip() or f"superagent:digest:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%f')}:{uuid.uuid4().hex[:8]}"
        queued = mail_delivery.queue_alert(key, final_subject, final_body)
        delivery = mail_delivery.send_pending() if send_now else {"status": "QUEUED_ONLY", "sent": 0}
        return {
            "status": "OK",
            "ok": True,
            "action": "market_digest",
            "queued": bool(queued),
            "dedupe_key": key,
            "subject": final_subject[:200],
            "body": final_body,
            "send_now": bool(send_now),
            "delivery": delivery,
            "snapshot_summary": snapshot.get("summary"),
            "smtp": mail_delivery.smtp_status(),
        }

    if act == "send":
        snapshot_summary = None
        final_body = (body or "").strip()
        if include_market_digest:
            snapshot = market_watch_snapshot(
                symbols=symbols,
                include_yields=True,
                include_portfolio=True,
                include_alerts=False,
            )
            snapshot_summary = snapshot.get("summary")
            digest_text = format_market_digest(snapshot)
            final_body = f"{final_body}\n\n{digest_text}" if final_body else digest_text

        final_subject = (subject or "").strip()
        if not final_subject:
            if include_market_digest:
                final_subject = f"[RoofTop Lab] 盯盘通知 ({_now_shanghai()[:16].replace('T', ' ')})"
            else:
                raise ValueError("发送邮件须提供 subject（主题）")
        if not final_body:
            raise ValueError("发送邮件须提供 body（正文）或开启 include_market_digest")

        key = (dedupe_key or "").strip() or f"superagent:send:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%f')}:{uuid.uuid4().hex[:8]}"
        queued = mail_delivery.queue_alert(key, final_subject, final_body)
        delivery = mail_delivery.send_pending() if send_now else {"status": "QUEUED_ONLY", "sent": 0}
        return {
            "status": "OK",
            "ok": True,
            "action": "send",
            "queued": bool(queued),
            "dedupe_key": key,
            "subject": final_subject[:200],
            "body": final_body,
            "send_now": bool(send_now),
            "delivery": delivery,
            "snapshot_summary": snapshot_summary,
            "smtp": mail_delivery.smtp_status(),
        }

    raise ValueError(f"不支持的邮件操作: {action}，仅支持 status / send / alert_cycle / market_digest / flush")
