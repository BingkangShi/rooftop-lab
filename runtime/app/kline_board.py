"""Fixed K-Line Board & Causal Point-in-Time Chip Distribution Engine.

Packages the RoofTop Lab multi-granularity K-Line Board (``time``, ``5d``,
``1m``, ``5m``, ``15m``, ``30m``, ``60m``, ``120m``, ``1d``, ``1w``, ``1mo``,
``1q``, ``1y``) and vertically aligned point-in-time turnover-decay chip
distribution into a deterministic service shared by:
1. HTTP API routes (``/api/kline-board``, ``/api/kline-board/symbols``,
   ``/api/kline-board/chip-profile``),
2. Infra CLI (``python -m app.cli kline-board ...``), and
3. Heterogeneous Infra Skill (``skills/infra/rooftop-kline-board``).
"""

from __future__ import annotations

from contextlib import closing
import json
import math
import sqlite3
from typing import Any
from urllib.parse import quote

from .charting import (
    SUPPORTED_PERIODS,
    add_ma5,
    add_technical_indicators,
    aggregate_calendar,
)

BOARD_CORE_PERIODS: tuple[str, ...] = (
    "time",
    "5d",
    "1m",
    "5m",
    "15m",
    "30m",
    "60m",
    "1d",
    "1w",
    "1mo",
    "1y",
)

ALL_BOARD_PERIODS: tuple[str, ...] = tuple(SUPPORTED_PERIODS.keys())

Y_AXIS_GEOMETRY: dict[str, int] = {
    "top": 8,
    "bottom": 28,
    "height": 340,
    "plot_height": 304,
}

SYMBOL_ALIASES: dict[str, str] = {
    "HSI": "HKI.HSI",
    "恒生": "HKI.HSI",
    "恒指": "HKI.HSI",
    "恒生指数": "HKI.HSI",
    "HSTECH": "HKI.HSTECH",
    "恒生科技": "HKI.HSTECH",
    "恒科": "HKI.HSTECH",
    "IXIC": "USI.IXIC",
    "纳指": "USI.IXIC",
    "纳斯达克": "USI.IXIC",
    "DJI": "USI.DJI",
    "道指": "USI.DJI",
    "道琼斯": "USI.DJI",
    "GSPC": "USI.GSPC",
    "SPX": "USI.GSPC",
    "标普": "USI.GSPC",
    "标普500": "USI.GSPC",
    "BTC": "CRYPTO.BTCUSD",
    "BTCUSD": "CRYPTO.BTCUSD",
    "比特币": "CRYPTO.BTCUSD",
    "ETH": "CRYPTO.ETHUSD",
    "ETHUSD": "CRYPTO.ETHUSD",
    "以太坊": "CRYPTO.ETHUSD",
    "上证": "000001.SH",
    "上证指数": "000001.SH",
    "深证成指": "399001.SZ",
    "创业板指": "399006.SZ",
    "科创50": "000688.SH",
    "北证50": "BJSE.899050",
}

_PERIOD_BASE_TURNOVER: dict[str, float] = {
    "time": 0.016,
    "5d": 0.018,
    "1m": 0.016,
    "5m": 0.022,
    "15m": 0.028,
    "30m": 0.034,
    "60m": 0.042,
    "120m": 0.048,
    "1d": 0.055,
    "1w": 0.14,
    "1mo": 0.24,
    "1q": 0.30,
    "1y": 0.35,
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _finite_float(value: Any, default: float | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def price_to_y(
    price: float,
    min_price: float,
    max_price: float,
    *,
    top: int = Y_AXIS_GEOMETRY["top"],
    plot_height: int = Y_AXIS_GEOMETRY["plot_height"],
) -> float:
    """Map price to SVG Y coordinate identically to ``#priceMainSurface`` and ``.chip-profile-svg``."""
    span = (max_price - min_price) or 1.0
    return float(top) + (max_price - price) * float(plot_height) / span


def compute_visible_y_axis(
    visible_series: list[dict[str, Any]],
    lines: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute padded visible ``[min, max]`` and vertical SVG layout contract."""
    levels: list[float] = []
    if isinstance(lines, dict):
        for key in ("cost", "stop_loss", "take_profit"):
            val = _finite_float(lines.get(key))
            if val is not None:
                levels.append(val)

    lows = [
        _finite_float(row.get("low"), _finite_float(row.get("close"), 0.0)) or 0.0
        for row in visible_series
    ]
    highs = [
        _finite_float(row.get("high"), _finite_float(row.get("close"), 0.0)) or 0.0
        for row in visible_series
    ]
    if not lows or not highs:
        raw_min, raw_max = (min(levels), max(levels)) if levels else (0.0, 1.0)
    else:
        raw_min = min([*lows, *levels])
        raw_max = max([*highs, *levels])

    padding = max((raw_max - raw_min) * 0.05, abs(raw_max) * 0.003, 0.001)
    axis_min = raw_min - padding
    axis_max = raw_max + padding
    return {
        "min": round(axis_min, 6),
        "max": round(axis_max, 6),
        "raw_min": round(raw_min, 6),
        "raw_max": round(raw_max, 6),
        **Y_AXIS_GEOMETRY,
        "formula": "y(price) = top + (max - price) * plot_height / (max - min || 1)",
    }


def _distribute_triangular_bar(
    density: list[float],
    grid_min: float,
    step: float,
    low: float,
    high: float,
    typical: float,
    alpha: float,
) -> None:
    """Decay existing chip density by ``(1 - alpha)`` and inject ``alpha`` triangular chip mass."""
    n_bins = len(density)
    keep = 1.0 - alpha
    for idx in range(n_bins):
        density[idx] *= keep

    if step <= 0 or n_bins <= 0:
        return

    b_low = int( _clamp(math.floor((low - grid_min) / step), 0, n_bins - 1) )
    b_high = int( _clamp(math.floor((high - grid_min) / step), b_low, n_bins - 1) )

    if b_low == b_high or high <= low + 1e-12:
        density[b_low] += alpha
        return

    span_left = max(typical - low, 1e-9)
    span_right = max(high - typical, 1e-9)
    weights: list[float] = []
    w_sum = 0.0
    for idx in range(b_low, b_high + 1):
        center = grid_min + (idx + 0.5) * step
        if center <= typical:
            w = max(0.05, 1.0 - (typical - center) / span_left * 0.85)
        else:
            w = max(0.05, 1.0 - (center - typical) / span_right * 0.85)
        weights.append(w)
        w_sum += w

    inv = alpha / (w_sum or 1.0)
    for offset, w in enumerate(weights):
        density[b_low + offset] += w * inv


def compute_chip_profile_at(
    full_series: list[dict[str, Any]],
    at_index: int | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    *,
    bins: int = 96,
    period: str = "1d",
) -> dict[str, Any]:
    """Compute strictly causal point-in-time chip distribution at ``at_index``.

    Guarantees ``compute_chip_profile_at(series, idx, ...) ==
    compute_chip_profile_at(series[:idx + 1], idx, ...)`` — zero future bars after
    ``at_index`` are ever read.
    """
    if not full_series:
        raise ValueError("K线序列为空，无法计算筹码分布")

    total_len = len(full_series)
    if at_index is None:
        resolved_index = total_len - 1
    else:
        idx = int(at_index)
        if idx < 0:
            idx = total_len + idx
        if idx < 0 or idx >= total_len:
            raise ValueError(f"at_index={at_index} 超出 K 线范围 [0, {total_len - 1}]")
        resolved_index = idx

    bins = max(16, min(int(bins or 96), 320))
    # Strictly slice causal prefix [0 .. resolved_index]; future bars are unreachable.
    causal_bars = full_series[: resolved_index + 1]
    target_bar = causal_bars[-1]

    closes: list[float] = []
    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    raw_weights: list[float] = []
    turnovers: list[float | None] = []

    for row in causal_bars:
        c = _finite_float(row.get("close"), 0.0) or 0.0
        o = _finite_float(row.get("open"), c)
        o = c if o is None else o
        h = _finite_float(row.get("high"), max(o, c))
        h = max(o, c) if h is None else max(h, o, c)
        l = _finite_float(row.get("low"), min(o, c))
        l = min(o, c) if l is None else min(l, o, c)
        vol = _finite_float(row.get("volume"), 0.0) or 0.0
        amt = _finite_float(row.get("amount"), 0.0) or 0.0
        w = vol if vol > 0 else (amt if amt > 0 else 0.0)
        tr = _finite_float(row.get("turnover_rate"))
        closes.append(c)
        opens.append(o)
        highs.append(h)
        lows.append(l)
        raw_weights.append(w)
        turnovers.append(tr if (tr is not None and tr > 0) else None)

    has_turnover_weight = any(w > 0 for w in raw_weights) or any(t is not None for t in turnovers)
    causal_min = min(lows)
    causal_max = max(highs)
    causal_pad = max((causal_max - causal_min) * 0.02, abs(causal_max) * 0.001, 1e-4)
    stat_min = causal_min - causal_pad
    stat_max = causal_max + causal_pad
    stat_bins = max(192, bins * 2)
    stat_step = (stat_max - stat_min) / float(stat_bins) or 1e-6

    stat_density = [0.0] * stat_bins
    base_alpha = _PERIOD_BASE_TURNOVER.get(period, 0.055)
    weight_ema = 0.0

    for i in range(len(causal_bars)):
        low_i = lows[i]
        high_i = highs[i]
        open_i = opens[i]
        close_i = closes[i]
        typical_i = _clamp((open_i + high_i + low_i + 2.0 * close_i) / 5.0, low_i, high_i)

        w_i = raw_weights[i]
        if w_i > 0:
            weight_ema = w_i if weight_ema <= 0 else (0.92 * weight_ema + 0.08 * w_i)

        if i == 0:
            alpha = 1.0
        elif turnovers[i] is not None:
            alpha = _clamp(float(turnovers[i]) / 100.0, 0.015, 0.35)
        elif w_i > 0 and weight_ema > 0:
            rel_vol = _clamp(w_i / weight_ema, 0.35, 2.8)
            alpha = _clamp(base_alpha * rel_vol, 0.015, 0.35)
        else:
            alpha = _clamp(base_alpha, 0.015, 0.35)

        _distribute_triangular_bar(
            stat_density,
            stat_min,
            stat_step,
            low_i,
            high_i,
            typical_i,
            alpha,
        )

    total_mass = sum(stat_density) or 1.0
    close_price = closes[-1]

    # Compute exact causal statistics on the full causal density grid
    avg_cost = sum((stat_min + (idx + 0.5) * stat_step) * mass for idx, mass in enumerate(stat_density)) / total_mass

    profit_mass = 0.0
    for idx, mass in enumerate(stat_density):
        if mass <= 0:
            continue
        bin_lo = stat_min + idx * stat_step
        bin_hi = bin_lo + stat_step
        if close_price >= bin_hi:
            profit_mass += mass
        elif close_price > bin_lo:
            profit_mass += mass * ((close_price - bin_lo) / stat_step)
    profit_ratio_pct = _clamp(profit_mass / total_mass * 100.0, 0.0, 100.0)

    def _quantile(q: float) -> float:
        target_q = _clamp(q, 0.0, 1.0) * total_mass
        acc = 0.0
        for idx, mass in enumerate(stat_density):
            prev_acc = acc
            acc += mass
            if acc >= target_q and mass > 0:
                frac = _clamp((target_q - prev_acc) / mass, 0.0, 1.0)
                return stat_min + (idx + frac) * stat_step
        return stat_min + (stat_bins - 0.5) * stat_step

    p70_low, p70_high = _quantile(0.15), _quantile(0.85)
    p90_low, p90_high = _quantile(0.05), _quantile(0.95)
    c70_pct = (p70_high - p70_low) / max((p70_high + p70_low) / 2.0, 1e-6) * 100.0
    c90_pct = (p90_high - p90_low) / max((p90_high + p90_low) / 2.0, 1e-6) * 100.0

    # Project onto visible Y-axis [vis_min, vis_max] so every bin aligns 1:1 with K-line Y-axis
    vis_min = stat_min if min_price is None else float(min_price)
    vis_max = stat_max if max_price is None else float(max_price)
    if vis_max <= vis_min:
        pad = max(abs(vis_max) * 0.003, 0.001)
        vis_min -= pad
        vis_max += pad

    vis_step = (vis_max - vis_min) / float(bins) or 1e-6
    vis_volumes = [0.0] * bins
    for idx, mass in enumerate(stat_density):
        if mass <= 0:
            continue
        s_lo = stat_min + idx * stat_step
        s_hi = s_lo + stat_step
        if s_hi <= vis_min or s_lo >= vis_max:
            continue
        overlap_lo = max(s_lo, vis_min)
        overlap_hi = min(s_hi, vis_max)
        if overlap_hi <= overlap_lo:
            continue
        b_start = int(_clamp(math.floor((overlap_lo - vis_min) / vis_step), 0, bins - 1))
        b_end = int(_clamp(math.floor((overlap_hi - 1e-12 - vis_min) / vis_step), b_start, bins - 1))
        for b_idx in range(b_start, b_end + 1):
            v_lo = vis_min + b_idx * vis_step
            v_hi = v_lo + vis_step
            seg = max(0.0, min(overlap_hi, v_hi) - max(overlap_lo, v_lo))
            if seg > 0:
                vis_volumes[b_idx] += mass * (seg / stat_step)

    max_bin_density = max(vis_volumes) if vis_volumes else 0.0
    visible_mass_pct = _clamp(sum(vis_volumes) / total_mass * 100.0, 0.0, 100.0)
    rendered_bins: list[dict[str, Any]] = []
    for b_idx, vol in enumerate(vis_volumes):
        center_price = vis_min + (b_idx + 0.5) * vis_step
        rendered_bins.append(
            {
                "bin_index": b_idx,
                "price": round(center_price, 6),
                "y": round(price_to_y(center_price, vis_min, vis_max), 3),
                "density": round(vol, 8),
                "ratio_of_peak": round(vol / max_bin_density, 6) if max_bin_density > 0 else 0.0,
                "zone": "profit" if center_price <= close_price else "locked",
            }
        )

    as_of_time = str(
        target_bar.get("time")
        or target_bar.get("bar_time")
        or target_bar.get("trade_date")
        or ""
    )
    return {
        "as_of_time": as_of_time,
        "at_index": resolved_index,
        "causal_bar_count": resolved_index + 1,
        "close_price": round(close_price, 6),
        "close_y": round(price_to_y(close_price, vis_min, vis_max), 3),
        "profit_ratio_pct": round(profit_ratio_pct, 2),
        "locked_ratio_pct": round(100.0 - profit_ratio_pct, 2),
        "avg_cost": round(avg_cost, 6),
        "avg_cost_y": round(price_to_y(avg_cost, vis_min, vis_max), 3),
        "p70_range": [round(p70_low, 6), round(p70_high, 6)],
        "c70_pct": round(c70_pct, 2),
        "p90_range": [round(p90_low, 6), round(p90_high, 6)],
        "c90_pct": round(c90_pct, 2),
        "min_price": round(vis_min, 6),
        "max_price": round(vis_max, 6),
        "visible_mass_pct": round(visible_mass_pct, 2),
        "max_bin_density": round(max_bin_density, 8),
        "has_turnover_weight": has_turnover_weight,
        "estimation_mode": "turnover_volume_decay" if has_turnover_weight else "price_dwell_decay",
        "bins": rendered_bins,
    }


def resolve_board_symbol(conn, raw_symbol: str) -> str:
    """Resolve user input (code, suffix code, alias, or Chinese display name) to canonical DB symbol."""
    raw = str(raw_symbol or "").strip()
    if not raw:
        raise ValueError("请提供标的代码或名称 (symbol)")
    up = raw.upper()
    if up in SYMBOL_ALIASES:
        return SYMBOL_ALIASES[up]
    if raw in SYMBOL_ALIASES:
        return SYMBOL_ALIASES[raw]

    for candidate in (raw, up):
        row = conn.execute("SELECT symbol FROM assets WHERE UPPER(symbol)=UPPER(?) LIMIT 1", (candidate,)).fetchone()
        if row:
            return str(row[0])
        row_q = conn.execute(
            "SELECT asset_symbol FROM quote_snapshots WHERE UPPER(asset_symbol)=UPPER(?) LIMIT 1",
            (candidate,),
        ).fetchone()
        if row_q:
            return str(row_q[0])
        row_b = conn.execute(
            "SELECT asset_symbol FROM market_daily_bars WHERE UPPER(asset_symbol)=UPPER(?) LIMIT 1",
            (candidate,),
        ).fetchone()
        if row_b:
            return str(row_b[0])
        try:
            row_y = conn.execute(
                "SELECT symbol FROM research_series_observations WHERE UPPER(symbol)=UPPER(?) LIMIT 1",
                (candidate,),
            ).fetchone()
            if row_y:
                return str(row_y[0])
        except sqlite3.OperationalError:
            pass

    # Check 6-digit code with or without .SH / .SZ
    bare6 = up[:-3] if up.endswith((".SH", ".SZ", ".BJ")) and len(up) == 9 else up
    if len(bare6) == 6 and bare6.isdigit():
        suffix_guess = f"{bare6}.SH" if bare6.startswith(("5", "6", "9")) else f"{bare6}.SZ"
        for cand in (bare6, suffix_guess, f"{bare6}.SH", f"{bare6}.SZ"):
            for sql in (
                "SELECT symbol FROM assets WHERE symbol=? LIMIT 1",
                "SELECT asset_symbol FROM market_daily_bars WHERE asset_symbol=? LIMIT 1",
                "SELECT asset_symbol FROM quote_snapshots WHERE asset_symbol=? LIMIT 1",
            ):
                hit = conn.execute(sql, (cand,)).fetchone()
                if hit:
                    return str(hit[0])

    # Exact or fuzzy name match in assets or overview instruments
    by_name = conn.execute("SELECT symbol FROM assets WHERE name=? LIMIT 1", (raw,)).fetchone()
    if by_name:
        return str(by_name[0])
    by_like = conn.execute(
        "SELECT symbol FROM assets WHERE name LIKE ? OR UPPER(symbol) LIKE ? ORDER BY symbol LIMIT 1",
        (f"%{raw}%", f"%{up}%"),
    ).fetchone()
    if by_like:
        return str(by_like[0])

    from .overview_market import CRYPTO, INSTRUMENTS
    for sym, disp_name, _grp, _code in INSTRUMENTS + CRYPTO:
        if sym.upper() == up or disp_name == raw or raw in disp_name:
            return sym

    return up


def _yield_series_chart_fallback(conn, symbol: str, period: str) -> dict[str, Any] | None:
    """Build multi-period chart payload for bond yield tiles (e.g. ``CNGB.10Y``, ``USGB.10Y``)."""
    try:
        rows = conn.execute(
            """SELECT r.data_date AS trade_date, r.value, ds.code AS source
               FROM research_series_observations r
               JOIN data_sources ds ON ds.id = r.source_id
               WHERE r.symbol = ?
               ORDER BY r.data_date""",
            (symbol,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    if not rows:
        return None

    daily_source: list[dict[str, Any]] = []
    seen_dates: set[str] = set()
    for r in rows:
        td = str(r["trade_date"] or "")[:10]
        val = _finite_float(r["value"])
        if not td or val is None or td in seen_dates:
            continue
        seen_dates.add(td)
        daily_source.append(
            {
                "trade_date": td,
                "open": val,
                "high": val,
                "low": val,
                "close": val,
                "volume": None,
                "amount": None,
                "source": r["source"],
            }
        )
    if not daily_source:
        return None

    from .overview_market import INSTRUMENTS
    disp_name = next((n for s, n, _g, _c in INSTRUMENTS if s == symbol), symbol)
    if period in {"time", "5d"} or (period.endswith("m") and period != "1mo"):
        tail = daily_source[-5:] if period == "5d" else daily_source[-60:]
        agg = [
            {
                "time": item["trade_date"],
                "open": item["open"],
                "high": item["high"],
                "low": item["low"],
                "close": item["close"],
                "volume": None,
                "amount": None,
                "ma5": None,
            }
            for item in tail
        ]
        chart_type = "line" if period in {"time", "5d"} else "candlestick"
        if chart_type == "candlestick":
            add_ma5(agg)
    else:
        agg = add_ma5(aggregate_calendar(daily_source, period))
        chart_type = "candlestick"

    add_technical_indicators(agg, symbol, allow_amount_estimate=False)
    return {
        "asset": {
            "symbol": symbol,
            "name": disp_name,
            "market": "US" if symbol.startswith("USGB.") else "CN",
            "asset_type": "YIELD",
            "currency": "%",
            "data_status": "LOCAL_SERIES",
        },
        "quote": {
            "price": agg[-1]["close"],
            "change_pct": agg[-1].get("change_pct"),
            "observed_at": agg[-1]["time"],
        },
        "lines": None,
        "periods": [{"key": k, "label": v} for k, v in SUPPORTED_PERIODS.items()],
        "period": period,
        "period_label": SUPPORTED_PERIODS[period],
        "chart_type": chart_type,
        "series": agg,
        "supports_ma5": chart_type == "candlestick",
        "coverage": {
            "first_bar": daily_source[0]["trade_date"],
            "last_bar": daily_source[-1]["trade_date"],
            "view_first_bar": agg[0]["time"],
            "view_last_bar": agg[-1]["time"],
            "row_count": len(agg),
            "source_row_count": len(daily_source),
            "sources": sorted({str(x.get("source")) for x in daily_source if x.get("source")}),
            "storage": "local_sqlite",
        },
    }


def list_board_symbols(
    *,
    category: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """List all Overview market board, portfolio holding, and watchlist/pool symbols."""
    from . import overview_market, server
    from .portfolio_valuation import portfolio_payload

    periods_meta = [{"key": k, "label": SUPPORTED_PERIODS[k]} for k in ALL_BOARD_PERIODS]
    available_periods = list(BOARD_CORE_PERIODS)
    by_symbol: dict[str, dict[str, Any]] = {}

    def _upsert(sym: str, info: dict[str, Any], group_tag: str) -> None:
        if not sym:
            return
        existing = by_symbol.get(sym)
        if existing is None:
            entry = {
                "symbol": sym,
                "name": info.get("name") or sym,
                "market": info.get("market") or "CN",
                "asset_type": info.get("asset_type") or "EQUITY",
                "price": _finite_float(info.get("price")),
                "change_pct": _finite_float(info.get("change_pct")),
                "observed_at": info.get("observed_at") or info.get("trade_date"),
                "source": info.get("source"),
                "groups": [group_tag],
                "available_periods": available_periods,
                "ui_deep_link": f"/?view=marketquote&asset={quote(sym, safe='')}&period=1d",
            }
            by_symbol[sym] = entry
        else:
            if group_tag not in existing["groups"]:
                existing["groups"].append(group_tag)
            if (not existing.get("name") or existing["name"] == sym) and info.get("name"):
                existing["name"] = info["name"]
            if existing.get("price") is None and _finite_float(info.get("price")) is not None:
                existing["price"] = _finite_float(info.get("price"))
            if existing.get("change_pct") is None and _finite_float(info.get("change_pct")) is not None:
                existing["change_pct"] = _finite_float(info.get("change_pct"))
            if not existing.get("observed_at") and (info.get("observed_at") or info.get("trade_date")):
                existing["observed_at"] = info.get("observed_at") or info.get("trade_date")
            if not existing.get("source") and info.get("source"):
                existing["source"] = info.get("source")

    with closing(server.connect()) as conn:
        try:
            ov = overview_market.payload(conn)
            for row in ov.get("markets", []):
                _upsert(str(row.get("symbol") or ""), row, "market_board")
            for row in ov.get("bond_yields", []):
                _upsert(str(row.get("symbol") or ""), row, "yield_board")
        except sqlite3.OperationalError:
            for sym, disp_name, grp, _code in overview_market.INSTRUMENTS + overview_market.CRYPTO:
                _upsert(
                    sym,
                    {
                        "name": disp_name,
                        "market": grp,
                        "asset_type": grp if grp in ("YIELD", "CRYPTO") else "INDEX",
                    },
                    "yield_board" if grp == "YIELD" else "market_board",
                )

        try:
            pf = portfolio_payload(conn)
            for pos in pf.get("positions", []):
                _upsert(
                    str(pos.get("symbol") or ""),
                    {
                        "name": pos.get("name"),
                        "market": pos.get("market") or "CN",
                        "asset_type": pos.get("asset_type") or "EQUITY",
                        "price": pos.get("current_price"),
                        "change_pct": pos.get("pnl_pct"),
                        "observed_at": pos.get("price_observed_at"),
                        "source": pos.get("price_source"),
                    },
                    "portfolio",
                )
        except Exception:
            pass

        asset_rows = conn.execute(
            """SELECT a.symbol, a.name, a.market, a.asset_type,
                      (SELECT b.close FROM market_daily_bars b
                       WHERE b.asset_symbol = a.symbol ORDER BY b.trade_date DESC LIMIT 1) AS daily_close,
                      (SELECT b.trade_date FROM market_daily_bars b
                       WHERE b.asset_symbol = a.symbol ORDER BY b.trade_date DESC LIMIT 1) AS daily_date
               FROM assets a
               WHERE EXISTS(SELECT 1 FROM market_daily_bars b WHERE b.asset_symbol = a.symbol)
                  OR EXISTS(SELECT 1 FROM prices p WHERE p.asset_id = a.id AND p.is_demo = 0)
                  OR EXISTS(SELECT 1 FROM quote_snapshots q WHERE q.asset_symbol = a.symbol)
               ORDER BY a.symbol"""
        ).fetchall()
        for row in asset_rows:
            d = dict(row)
            _upsert(
                str(d["symbol"]),
                {
                    "name": d.get("name"),
                    "market": d.get("market"),
                    "asset_type": d.get("asset_type"),
                    "price": d.get("daily_close"),
                    "trade_date": d.get("daily_date"),
                },
                "watchlist",
            )

        try:
            pool_rows = conn.execute("SELECT item_json FROM research_pool ORDER BY rowid").fetchall()
            for pr in pool_rows:
                item = json.loads(pr[0])
                lsym = str(item.get("local_symbol") or item.get("symbol") or "").strip()
                if lsym:
                    _upsert(
                        lsym,
                        {
                            "name": item.get("name") or lsym,
                            "market": item.get("market") or "CN",
                            "asset_type": str(item.get("asset_type") or "EQUITY").upper(),
                        },
                        "research_pool",
                    )
        except Exception:
            pass

    items = list(by_symbol.values())
    if category:
        cat_low = str(category).strip().lower()
        items = [
            it
            for it in items
            if cat_low in [g.lower() for g in it["groups"]]
            or str(it.get("asset_type") or "").lower() == cat_low
            or str(it.get("market") or "").lower() == cat_low
        ]
    if query:
        q_low = str(query).strip().lower()
        items = [
            it
            for it in items
            if q_low in str(it["symbol"]).lower() or q_low in str(it.get("name") or "").lower()
        ]

    max_items = max(1, min(int(limit or 200), 2000))
    return {
        "ok": True,
        "count": len(items[:max_items]),
        "total_available": len(items),
        "core_periods": available_periods,
        "periods": periods_meta,
        "symbols": items[:max_items],
    }


def _resolve_target_index(
    full_series: list[dict[str, Any]],
    *,
    default_index: int,
    at_time: str | None = None,
    at_index: int | None = None,
) -> int:
    n = len(full_series)
    if at_index is not None:
        idx = int(at_index)
        if idx < 0:
            idx = n + idx
        if idx < 0 or idx >= n:
            raise ValueError(f"at_index={at_index} 超出可用 K 线索引范围 [0, {n - 1}]")
        return idx

    if at_time is not None and str(at_time).strip():
        needle = str(at_time).strip().replace(" ", "T")
        needle_day = needle[:10]
        # Exact or prefix match first, otherwise latest bar <= needle (strictly causal)
        exact_matches = [
            i
            for i, row in enumerate(full_series)
            if str(row.get("time") or "").replace(" ", "T") == needle
            or str(row.get("time") or "").startswith(str(at_time).strip())
        ]
        if exact_matches:
            return exact_matches[-1]

        causal_idx = -1
        for i, row in enumerate(full_series):
            t_norm = str(row.get("time") or "").replace(" ", "T")
            if len(needle) == 10:
                if t_norm[:10] <= needle_day:
                    causal_idx = i
            elif t_norm <= needle:
                causal_idx = i
        if causal_idx >= 0:
            return causal_idx
        return 0

    return max(0, min(default_index, n - 1))


def get_kline_board_payload(
    symbol: str,
    period: str = "1d",
    bars: int = 120,
    start_date: str | None = None,
    end_date: str | None = None,
    at_time: str | None = None,
    at_index: int | None = None,
    bins: int = 96,
    *,
    include_series: bool = True,
) -> dict[str, Any]:
    """Fetch/aggregate K-lines across ``time``..``1y``, compute Y-axis & causal chip profile."""
    from . import server

    clean_period = str(period or "1d").strip()
    if clean_period not in SUPPORTED_PERIODS:
        raise ValueError(
            f"不支持的周期 '{clean_period}'；可选周期: {', '.join(SUPPORTED_PERIODS.keys())}"
        )

    with closing(server.connect()) as conn:
        resolved_symbol = resolve_board_symbol(conn, symbol)
        chart = server.chart_payload(resolved_symbol, clean_period)
        if (chart is None or not chart.get("series")) and resolved_symbol.startswith(("CNGB.", "USGB.")):
            chart = _yield_series_chart_fallback(conn, resolved_symbol, clean_period)
        # Synthesize calendar periods (including 1y yearly bars) from 1d series if needed
        if chart is not None and not chart.get("series") and clean_period in {"1w", "1mo", "1q", "1y"}:
            daily_chart = server.chart_payload(resolved_symbol, "1d")
            if daily_chart and daily_chart.get("series"):
                daily_rows = [
                    {
                        "trade_date": str(r["time"])[:10],
                        "open": r["open"],
                        "high": r["high"],
                        "low": r["low"],
                        "close": r["close"],
                        "volume": r.get("volume"),
                        "amount": r.get("amount"),
                    }
                    for r in daily_chart["series"]
                ]
                synth = add_ma5(aggregate_calendar(daily_rows, clean_period))
                add_technical_indicators(synth, resolved_symbol)
                chart["series"] = synth

    if chart is None:
        return {
            "ok": False,
            "error": f"未找到标的 {symbol} ({resolved_symbol}) 的本地行情数据",
            "symbol": resolved_symbol,
            "period": clean_period,
        }

    full_series: list[dict[str, Any]] = list(chart.get("series") or [])
    if not full_series:
        return {
            "ok": False,
            "error": f"标的 {resolved_symbol} 在周期 {clean_period} 暂无本地 K 线数据",
            "symbol": resolved_symbol,
            "name": chart.get("asset", {}).get("name") or resolved_symbol,
            "period": clean_period,
            "total_bars": 0,
            "ui_deep_link": f"/?view=marketquote&asset={resolved_symbol}&period={clean_period}",
        }

    total_bars = len(full_series)
    vis_start = 0
    vis_end = total_bars

    if start_date or end_date:
        s_cut = str(start_date).strip() if start_date else ""
        e_cut = str(end_date).strip() if end_date else ""
        matched_indices = [
            idx
            for idx, row in enumerate(full_series)
            if (not s_cut or str(row.get("time") or "")[: len(s_cut)] >= s_cut)
            and (not e_cut or str(row.get("time") or "")[: len(e_cut)] <= e_cut)
        ]
        if matched_indices:
            vis_start = matched_indices[0]
            vis_end = matched_indices[-1] + 1
            if bars and int(bars) > 0 and (vis_end - vis_start) > int(bars) and not start_date:
                vis_start = max(0, vis_end - int(bars))
        else:
            span = max(1, min(int(bars or 120), total_bars))
            vis_start = max(0, total_bars - span)
            vis_end = total_bars
    else:
        span = max(1, min(int(bars or 120), total_bars))
        vis_start = max(0, total_bars - span)
        vis_end = total_bars

    target_abs_index = _resolve_target_index(
        full_series,
        default_index=vis_end - 1,
        at_time=at_time,
        at_index=at_index,
    )
    # Ensure visible window covers target_abs_index when explicitly requested so Y-axis aligns with target bar
    if (at_time is not None or at_index is not None) and not (vis_start <= target_abs_index < vis_end):
        span = max(1, vis_end - vis_start)
        vis_end = min(total_bars, target_abs_index + 1)
        vis_start = max(0, vis_end - span)

    visible_series = full_series[vis_start:vis_end]
    y_axis = compute_visible_y_axis(visible_series, chart.get("lines"))
    chip_dist = compute_chip_profile_at(
        full_series,
        at_index=target_abs_index,
        min_price=y_axis["min"],
        max_price=y_axis["max"],
        bins=bins,
        period=clean_period,
    )

    raw_target = dict(full_series[target_abs_index])
    target_close = _finite_float(raw_target.get("close"), 0.0) or 0.0
    target_bar = {
        **raw_target,
        "abs_index": target_abs_index,
        "visible_index": target_abs_index - vis_start if vis_start <= target_abs_index < vis_end else None,
        "y_close": round(price_to_y(target_close, y_axis["min"], y_axis["max"]), 3),
    }

    asset_info = chart.get("asset") or {}
    periods_list = list(chart.get("periods") or [{"key": k, "label": v} for k, v in SUPPORTED_PERIODS.items()])
    if not any(p.get("key") == "1y" for p in periods_list):
        periods_list.append({"key": "1y", "label": SUPPORTED_PERIODS["1y"]})

    return {
        "ok": True,
        "symbol": resolved_symbol,
        "name": asset_info.get("name") or resolved_symbol,
        "asset": asset_info,
        "period": clean_period,
        "period_label": SUPPORTED_PERIODS.get(clean_period, clean_period),
        "chart_type": chart.get("chart_type", "candlestick"),
        "periods": periods_list,
        "total_bars": total_bars,
        "visible_range": {
            "start_index": vis_start,
            "end_index": vis_end,
            "bar_count": len(visible_series),
            "first_time": visible_series[0]["time"] if visible_series else None,
            "last_time": visible_series[-1]["time"] if visible_series else None,
        },
        "y_axis": {
            "min": y_axis["min"],
            "max": y_axis["max"],
            "top": y_axis["top"],
            "bottom": y_axis["bottom"],
            "height": y_axis["height"],
            "plot_height": y_axis["plot_height"],
            "formula": y_axis["formula"],
        },
        "lines": chart.get("lines"),
        "quote": chart.get("quote"),
        "coverage": chart.get("coverage"),
        "target_bar": target_bar,
        "chip_distribution": chip_dist,
        "series": visible_series if include_series else [],
        "ui_deep_link": f"/?view=marketquote&asset={resolved_symbol}&period={clean_period}",
        "overview_deep_link": f"/?view=overview&asset={resolved_symbol}&period={clean_period}",
    }


def compute_chip_profile_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Handle ``POST /api/kline-board/chip-profile`` for either stored symbol or inline ``series``."""
    body = payload if isinstance(payload, dict) else {}
    inline_series = body.get("series")
    period = str(body.get("period") or "1d").strip()
    bins = int(body.get("bins") or 96)
    at_index = body.get("at_index")
    if at_index is not None and str(at_index).strip() != "":
        at_index = int(at_index)
    else:
        at_index = None
    at_time = body.get("at_time") or body.get("at")

    if isinstance(inline_series, list) and inline_series:
        target_idx = _resolve_target_index(
            inline_series,
            default_index=len(inline_series) - 1,
            at_time=str(at_time) if at_time else None,
            at_index=at_index,
        )
        min_p = _finite_float(body.get("min_price"))
        max_p = _finite_float(body.get("max_price"))
        if min_p is None or max_p is None:
            y_ax = compute_visible_y_axis(inline_series, body.get("lines"))
            min_p = y_ax["min"] if min_p is None else min_p
            max_p = y_ax["max"] if max_p is None else max_p
        else:
            y_ax = {
                "min": round(min_p, 6),
                "max": round(max_p, 6),
                **Y_AXIS_GEOMETRY,
                "formula": "y(price) = top + (max - price) * plot_height / (max - min || 1)",
            }
        chip = compute_chip_profile_at(
            inline_series,
            at_index=target_idx,
            min_price=min_p,
            max_price=max_p,
            bins=bins,
            period=period,
        )
        t_bar = dict(inline_series[target_idx])
        t_close = _finite_float(t_bar.get("close"), 0.0) or 0.0
        return {
            "ok": True,
            "symbol": str(body.get("symbol") or "INLINE"),
            "period": period,
            "total_bars": len(inline_series),
            "y_axis": y_ax,
            "target_bar": {
                **t_bar,
                "abs_index": target_idx,
                "y_close": round(price_to_y(t_close, min_p, max_p), 3),
            },
            "chip_distribution": chip,
        }

    symbol = str(body.get("symbol") or "").strip()
    if not symbol:
        raise ValueError("请提供 symbol 或非空 series 列表")

    res = get_kline_board_payload(
        symbol=symbol,
        period=period,
        bars=int(body.get("bars") or 120),
        start_date=body.get("start_date"),
        end_date=body.get("end_date"),
        at_time=str(at_time) if at_time else None,
        at_index=at_index,
        bins=bins,
        include_series=bool(body.get("include_series", False)),
    )
    return res


def build_board_deep_link(
    symbol: str,
    period: str = "1d",
    *,
    view: str = "marketquote",
    base_url: str | None = None,
) -> dict[str, Any]:
    """Generate focused UI deep links for opening a symbol+period on the K-Line Board."""
    from . import server

    clean_period = str(period or "1d").strip()
    if clean_period not in SUPPORTED_PERIODS:
        raise ValueError(
            f"不支持的周期 '{clean_period}'；可选周期: {', '.join(SUPPORTED_PERIODS.keys())}"
        )
    target_view = "overview" if str(view).strip().lower() == "overview" else "marketquote"
    resolved_symbol = str(symbol or "").strip()
    if not resolved_symbol:
        raise ValueError("请提供标的代码或名称 (symbol)")
    name = resolved_symbol
    try:
        with closing(server.connect()) as conn:
            resolved_symbol = resolve_board_symbol(conn, resolved_symbol)
            row = conn.execute("SELECT name FROM assets WHERE symbol=? LIMIT 1", (resolved_symbol,)).fetchone()
            if row and row[0]:
                name = str(row[0])
    except Exception:
        pass

    ui_deep_link = f"/?view={target_view}&asset={resolved_symbol}&period={clean_period}"
    overview_deep_link = f"/?view=overview&asset={resolved_symbol}&period={clean_period}"
    marketquote_deep_link = f"/?view=marketquote&asset={resolved_symbol}&period={clean_period}"
    base_clean = str(base_url or "http://127.0.0.1:18765").rstrip("/")
    return {
        "ok": True,
        "symbol": resolved_symbol,
        "name": name,
        "period": clean_period,
        "period_label": SUPPORTED_PERIODS[clean_period],
        "view": target_view,
        "ui_deep_link": marketquote_deep_link if target_view == "marketquote" else overview_deep_link,
        "marketquote_deep_link": marketquote_deep_link,
        "overview_deep_link": overview_deep_link,
        "full_url": f"{base_clean}{ui_deep_link}",
    }
