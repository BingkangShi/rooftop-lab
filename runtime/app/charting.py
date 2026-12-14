"""Multi-timeframe market chart construction."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo
from .data_requirements import start_date, local_today, MINUTE_DAYS

_NY_TZ = ZoneInfo("America/New_York")

SUPPORTED_PERIODS = {
    "time": "分时", "5d": "五日", "1m": "1分钟", "5m": "5分钟",
    "15m": "15分钟", "30m": "30分钟", "60m": "60分钟", "120m": "120分钟",
    "1d": "日K", "1w": "周K", "1mo": "月K", "1q": "季K", "1y": "年K",
}


def _is_hk_symbol(symbol: str) -> bool:
    s = str(symbol or "").strip().upper()
    return s.startswith(("HKI.", "HK.", "HKEX."))


def _is_us_session_symbol(symbol: str) -> bool:
    s = str(symbol or "").strip().upper()
    return s.startswith(("USI.", "US."))


def _is_crypto_or_fx_symbol(symbol: str) -> bool:
    s = str(symbol or "").strip().upper()
    return s.startswith(("CRYPTO.", "FX.", "COM."))


def _is_global_24h_symbol(symbol: str) -> bool:
    return _is_us_session_symbol(symbol) or _is_crypto_or_fx_symbol(symbol)


def _in_intraday_line_session(hm: str, symbol: str) -> bool:
    if _is_global_24h_symbol(symbol):
        return True
    if _is_hk_symbol(symbol):
        return "09:30" <= hm <= "12:00" or "13:00" <= hm <= "16:00"
    return "09:30" <= hm <= "11:30" or "13:00" <= hm <= "15:00"


def _us_session_day(bar_time: str) -> str:
    try:
        dt = datetime.fromisoformat(str(bar_time).replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(_NY_TZ).date().isoformat()
        return (dt - timedelta(hours=12)).date().isoformat()
    except ValueError:
        return str(bar_time)[:10]


def _merge(group: list[dict], time_value: str) -> dict:
    return {
        "time": time_value,
        "open": float(group[0]["open"]),
        "high": max(float(row["high"]) for row in group),
        "low": min(float(row["low"]) for row in group),
        "close": float(group[-1]["close"]),
        "volume": None if any(row.get("volume") is None for row in group) else sum(float(row["volume"]) for row in group),
        "amount": None if any(row.get("amount") is None for row in group) else sum(float(row["amount"]) for row in group),
    }


def aggregate_intraday(rows: list[dict], minutes: int, source_minutes: int = 1, symbol: str = "") -> list[dict]:
    if source_minutes <= 0 or minutes < source_minutes or minutes % source_minutes:
        raise ValueError('目标周期必须是原始周期的整数倍')
    is_hk = _is_hk_symbol(symbol)
    is_global = _is_global_24h_symbol(symbol)
    buckets = {}
    for row in rows:
        when = datetime.fromisoformat(row["bar_time"])
        clock = when.hour * 60 + when.minute
        if is_global:
            if not (0 <= clock < 1440):
                continue
            key = (when.date().isoformat(), "all", clock // minutes)
        elif is_hk:
            if 570 <= clock <= 720:
                session, offset = "am", max(0, clock - 570 - 1)
            elif 780 <= clock <= 960:
                session, offset = "pm", max(0, clock - 780 - 1)
            else:
                continue
            key = (when.date().isoformat(), session, offset // minutes)
        else:
            # All native OHLC bars are end-stamped, including 1m: 09:35 belongs
            # to (09:30,09:35], not the next bucket. Keep a session-open observation
            # in the first bucket, and never bridge the lunch break.
            if 570 <= clock <= 690:
                session, offset = "am", max(0, clock - 570 - 1)
            elif 780 <= clock <= 900:
                session, offset = "pm", max(0, clock - 780 - 1)
            else:
                continue
            key = (when.date().isoformat(), session, offset // minutes)
        buckets.setdefault(key, []).append(row)
    result = []
    for group in buckets.values():
        group.sort(key=lambda item: item["bar_time"])
        result.append(_merge(group, group[-1]["bar_time"]))
    return sorted(result, key=lambda item: item["time"])


def aggregate_calendar(rows: list[dict], period: str) -> list[dict]:
    buckets = {}
    for row in rows:
        when = datetime.fromisoformat(row["trade_date"])
        if period == "1w":
            iso = when.isocalendar()
            key = (iso.year, iso.week)
        elif period == "1mo":
            key = (when.year, when.month)
        elif period == "1q":
            key = (when.year, (when.month - 1) // 3 + 1)
        elif period == "1y":
            key = (when.year,)
        else:
            key = (when.date().isoformat(),)
        buckets.setdefault(key, []).append(row)
    result = []
    for group in buckets.values():
        group.sort(key=lambda item: item["trade_date"])
        result.append(_merge(group, group[-1]["trade_date"]))
    return sorted(result, key=lambda item: item["time"])


def add_ma5(rows: list[dict]) -> list[dict]:
    closes = []
    for row in rows:
        closes.append(float(row["close"]))
        row["ma5"] = round(sum(closes[-5:]) / 5, 6) if len(closes) >= 5 else None
    return rows


def add_technical_indicators(rows: list[dict], symbol: str = "", allow_amount_estimate: bool = True) -> list[dict]:
    """Add hover metrics, KDJ and MACD without inventing unavailable turnover data."""
    if not rows:
        return rows
    ema12 = ema26 = dea = None
    k = d = 50.0
    first_close = float(rows[0]["close"])
    for index, row in enumerate(rows):
        close = float(row["close"])
        previous_close = float(rows[index - 1]["close"]) if index else float(row["open"])
        row["change_pct"] = round((close / previous_close - 1) * 100, 4) if previous_close else None
        row["cumulative_pct"] = round((close / first_close - 1) * 100, 4) if first_close else None
        row["turnover_rate"] = row.get("turnover_rate")
        # A security code does not identify the feed's quantity unit. Even
        # knowing shares vs lots cannot reconstruct turnover from OHLC. Keep
        # missing amounts missing; never multiply share volumes by 100 here.
        row["amount_estimated"] = False

        start = max(0, index - 8)
        highest = max(float(item["high"]) for item in rows[start:index + 1])
        lowest = min(float(item["low"]) for item in rows[start:index + 1])
        rsv = (close - lowest) / (highest - lowest) * 100 if highest > lowest else 50.0
        k = 2 / 3 * k + 1 / 3 * rsv
        d = 2 / 3 * d + 1 / 3 * k
        row["kdj_k"], row["kdj_d"], row["kdj_j"] = round(k, 4), round(d, 4), round(3 * k - 2 * d, 4)

        ema12 = close if ema12 is None else ema12 * 11 / 13 + close * 2 / 13
        ema26 = close if ema26 is None else ema26 * 25 / 27 + close * 2 / 27
        dif = ema12 - ema26
        dea = dif if dea is None else dea * 8 / 10 + dif * 2 / 10
        row["macd_dif"], row["macd_dea"] = round(dif, 6), round(dea, 6)
        row["macd_hist"] = round(2 * (dif - dea), 6)
    return rows


def _is_primary_market_db(conn) -> bool:
    try:
        from pathlib import Path
        from . import db
        rows = conn.execute("PRAGMA database_list").fetchall()
        main_file = next((str(r[2] or "") for r in rows if str(r[1]) == "main"), "")
        if not main_file:
            return False
        return Path(main_file).resolve() == (db.DATA_LAKE / "db" / "market_intelligence.db").resolve()
    except Exception:
        return False


def _minute_source_rows(conn, symbol: str, interval_minutes: int = 1) -> list[dict]:
    from .data_requirements import requirements
    floor=requirements()['minute_start']
    rows = conn.execute(
        """SELECT m.bar_time,m.open,m.high,m.low,m.close,m.volume,m.amount,m.bar_kind,ds.code AS source
           FROM minute_bars m JOIN data_sources ds ON ds.id=m.source_id
           WHERE m.asset_symbol=? AND m.interval_minutes=? AND m.source_id=(
             SELECT source_id FROM minute_bars WHERE asset_symbol=? AND interval_minutes=?
             AND source_id NOT IN (SELECT id FROM data_sources WHERE code IN ('tdx_public','tdx_local','tdx_public_aggregate','tdx_local_aggregate','cnindex_components'))
             GROUP BY source_id
             ORDER BY COUNT(DISTINCT CASE WHEN bar_time>=? AND bar_kind IN ('OHLC','AGGREGATED_OHLC') THEN substr(bar_time,1,10) END) DESC,
                      MAX(CASE WHEN bar_kind IN ('OHLC','AGGREGATED_OHLC') THEN bar_time END) DESC,
                      CASE source_id WHEN (SELECT id FROM data_sources WHERE code='emquant') THEN 2
                           WHEN (SELECT id FROM data_sources WHERE code='emquant_aggregate') THEN 1 ELSE 0 END DESC,
                      COUNT(*) DESC,MAX(captured_at) DESC LIMIT 1)
           ORDER BY m.bar_time""", (symbol, interval_minutes, symbol, interval_minutes,floor),
    ).fetchall()
    local_list = [dict(row) for row in rows]
    stale_minute_tail = (
        not local_list
        or str(local_list[-1].get("bar_time") or "")[:10] < str(local_today() - timedelta(days=2))
    )
    if interval_minutes in (1, 5, 15, 30, 60) and (len(local_list) < 120 or stale_minute_tail) and _is_primary_market_db(conn):
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled(need_market=True):
            rem = on_demand_remote.fetch_symbol_minute_bars(
                symbol, interval_minutes=interval_minutes, limit=2500
            )
            if rem:
                by_bt = {str(r["bar_time"]): r for r in local_list if r.get("bar_time")}
                for r in rem:
                    bt = str(r.get("bar_time") or "")
                    if bt:
                        by_bt[bt] = r
                return [by_bt[k] for k in sorted(by_bt.keys())]
    return local_list


def _daily_source_rows(conn, symbol: str) -> list[dict]:
    from .index_quantity import INDEXES,SOURCE
    req_start = str(start_date('daily',local_today()))
    fresh_floor = str(local_today() - timedelta(days=2))
    is_live_primary = False
    if _is_primary_market_db(conn):
        from . import on_demand_remote as _odr_chk
        is_live_primary = _odr_chk.is_live_remote_enabled(need_market=True)
    if symbol in INDEXES.values():
        official=[dict(r) for r in conn.execute('''SELECT b.trade_date,b.open,b.high,b.low,b.close,b.volume,b.amount,s.code AS source
            FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
            WHERE b.asset_symbol=? AND b.adjust_mode='none' AND s.code=? ORDER BY b.trade_date''',(symbol,SOURCE))]
        # Switch the entire series, not selected fields or scattered dates.
        # If the official copy is stale/incomplete vs EMQuant, keep the vendor
        # series and explicitly display its different quantity scope.
        dates={r['trade_date'] for r in official}
        expected={r[0] for r in conn.execute('''SELECT b.trade_date FROM market_daily_bars b
            JOIN data_sources s ON s.id=b.source_id WHERE b.asset_symbol=? AND b.adjust_mode='none'
            AND s.code='emquant' AND b.trade_date>=?''',(symbol,req_start))}
        if official and expected<=dates and (
            not is_live_primary
            or (len(official) >= 480 and str(official[-1]['trade_date']) >= fresh_floor)
        ):
            return official
    asset=conn.execute('SELECT asset_type FROM assets WHERE symbol=?',(symbol,)).fetchone()
    mode='none' if (asset and asset['asset_type'] in ('INDEX','CRYPTO')) or symbol.startswith(('US.', 'USI.', 'HKI.', 'CRYPTO.', 'BJSE.', 'FX.', 'COM.')) else 'qfq'
    rows = conn.execute(
        """SELECT m.trade_date,m.open,m.high,m.low,m.close,m.volume,m.amount,ds.code AS source
           FROM market_daily_bars m JOIN data_sources ds ON ds.id=m.source_id
           WHERE m.asset_symbol=? AND m.adjust_mode=? AND m.source_id=(
             SELECT source_id FROM market_daily_bars WHERE asset_symbol=? AND adjust_mode=?
             AND source_id NOT IN (SELECT id FROM data_sources WHERE code IN ('tdx_public','tdx_local','tdx_public_aggregate','tdx_local_aggregate'))
             GROUP BY source_id ORDER BY COUNT(DISTINCT CASE WHEN trade_date>=? THEN trade_date END) DESC,
             MAX(trade_date) DESC,CASE source_id WHEN (SELECT id FROM data_sources WHERE code='emquant') THEN 1 ELSE 0 END DESC,
             COUNT(*) DESC,MAX(captured_at) DESC LIMIT 1) ORDER BY m.trade_date""", (symbol, mode, symbol, mode, req_start),
    ).fetchall()
    if not rows:
        rows = conn.execute(
            """SELECT p.trade_date,p.open,p.high,p.low,p.close,p.volume,p.amount
               FROM prices p JOIN assets a ON a.id=p.asset_id WHERE a.symbol=? AND p.is_demo=0
               ORDER BY p.trade_date""", (symbol,),
        ).fetchall()
    local_list = [dict(row) for row in rows]
    stale_tail = (
        not local_list
        or str(local_list[-1].get("trade_date") or "") < fresh_floor
    )
    sparse_3y = (
        len(local_list) < 480
        or str(local_list[0].get("trade_date") or "9999-99-99") > req_start
    )
    if (sparse_3y or stale_tail) and is_live_primary:
        from . import on_demand_remote
        fetch_start = (
            min(req_start, str(local_list[0]["trade_date"]))
            if local_list and local_list[0].get("trade_date")
            else req_start
        )
        rem = on_demand_remote.fetch_symbol_daily_bars(symbol, start_date=fetch_start)
        matched = [b for b in rem if b["adjust_mode"] == mode]
        if not matched and rem:
            matched = [b for b in rem if b["adjust_mode"] == "none"]
        if matched:
            by_td = {str(r["trade_date"]): dict(r) for r in local_list if r.get("trade_date")}
            for b in matched:
                td = str(b.get("trade_date") or "")
                if td:
                    by_td[td] = {
                        "trade_date": td,
                        "open": b["open"],
                        "high": b["high"],
                        "low": b["low"],
                        "close": b["close"],
                        "volume": b["volume"],
                        "amount": b["amount"],
                        "source": b["source"],
                    }
            return [by_td[k] for k in sorted(by_td.keys())]
    return local_list


def _coverage(rows: list[dict], source_rows: list[dict], source_interval_minutes: int | None,
              period: str) -> dict:
    """Describe actual stored coverage; never imply that missing history exists."""
    view_values = [str(row.get("time") or row.get("bar_time") or row.get("trade_date")) for row in rows]
    source_values = [str(row.get("bar_time") or row.get("trade_date") or row.get("time")) for row in source_rows]
    coverage_values = source_values or view_values
    dates = sorted({value[:10] for value in coverage_values if value})
    minute = source_interval_minutes is not None
    required_start = start_date('minute_1' if minute else 'daily', local_today())
    first_date = date.fromisoformat(dates[0]) if dates else None
    sources = sorted({str(row.get("source")) for row in source_rows if row.get("source")})
    exempt = period == "5d"
    return {
        "required_years": None if exempt or minute else 3,
        "required_calendar_days": MINUTE_DAYS if minute and not exempt else None,
        "requirement_label": '固定五日窗口' if exempt else ('近180自然日' if minute else '近3年'),
        "completeness_verified": False,
        "required_start": required_start.isoformat(),
        "first_bar": coverage_values[0] if coverage_values else None,
        "last_bar": coverage_values[-1] if coverage_values else None,
        "view_first_bar": view_values[0] if view_values else None,
        "view_last_bar": view_values[-1] if view_values else None,
        "row_count": len(rows),
        "source_row_count": len(source_rows),
        "trading_days": len(dates),
        "requirement_exempt": exempt,
        "meets_required_history": None if exempt else bool(first_date and first_date <= required_start),
        "sources": sources,
        "source_interval_minutes": source_interval_minutes,
        "storage": "local_sqlite",
    }


def build_chart_series(conn, symbol: str, period: str) -> dict:
    if period not in SUPPORTED_PERIODS:
        raise ValueError(f"unsupported period: {period}")
    source_interval_minutes = None
    coverage_source = []
    if period in {"time", "5d"} or period.endswith("m") and period != "1mo":
        requested_minutes = None if period in {"time", "5d"} else int(period[:-1])
        if requested_minutes is None:
            candidates = [1, 5, 15, 30, 60]
        elif requested_minutes == 120:
            candidates = [60, 120, 30, 15, 5, 1]
        else:
            candidates = [requested_minutes] + [
                d for d in (60, 30, 15, 5, 1)
                if d < requested_minutes and requested_minutes % d == 0
            ]
        source = []
        native_minutes = candidates[0]
        for cand_iv in candidates:
            cand_rows = _minute_source_rows(conn, symbol, cand_iv)
            if cand_rows:
                source = cand_rows
                native_minutes = cand_iv
                break
        source_interval_minutes = native_minutes or 1
        coverage_source = list(source)
        if period == "time" and source:
            if _is_us_session_symbol(symbol):
                latest_sess = max(_us_session_day(row["bar_time"]) for row in source)
                source = [row for row in source if _us_session_day(row["bar_time"]) == latest_sess]
            elif _is_crypto_or_fx_symbol(symbol):
                try:
                    max_dt = max(datetime.fromisoformat(str(row["bar_time"]).replace("Z", "+00:00")) for row in source)
                    cutoff_dt = max_dt - timedelta(hours=24)
                    source = [
                        row for row in source
                        if datetime.fromisoformat(str(row["bar_time"]).replace("Z", "+00:00")) >= cutoff_dt
                    ]
                except ValueError:
                    latest = max(row["bar_time"][:10] for row in source)
                    source = [row for row in source if row["bar_time"].startswith(latest)]
            else:
                latest = max(row["bar_time"][:10] for row in source)
                source = [row for row in source if row["bar_time"].startswith(latest)]
        elif period == "5d" and source:
            if _is_us_session_symbol(symbol):
                latest_sessions = sorted({_us_session_day(row["bar_time"]) for row in source})[-5:]
                source = [row for row in source if _us_session_day(row["bar_time"]) in latest_sessions]
            elif _is_crypto_or_fx_symbol(symbol):
                try:
                    max_dt = max(datetime.fromisoformat(str(row["bar_time"]).replace("Z", "+00:00")) for row in source)
                    cutoff_dt = max_dt - timedelta(days=5)
                    source = [
                        row for row in source
                        if datetime.fromisoformat(str(row["bar_time"]).replace("Z", "+00:00")) >= cutoff_dt
                    ]
                except ValueError:
                    latest_dates = sorted({row["bar_time"][:10] for row in source})[-5:]
                    source = [row for row in source if row["bar_time"][:10] in latest_dates]
            else:
                latest_dates = sorted({row["bar_time"][:10] for row in source})[-5:]
                source = [row for row in source if row["bar_time"][:10] in latest_dates]
            coverage_source = list(source)
        if period in {"time", "5d"}:
            rows = [{"time": row["bar_time"], "open": row["close"], "high": row["close"],
                     "low": row["close"], "close": row["close"], "volume": row["volume"],
                     "amount": row["amount"], "ma5": None} for row in source
                    if _in_intraday_line_session(row["bar_time"][11:16], symbol)]
            chart_type = "line"
        else:
            if native_minutes == requested_minutes:
                rows = add_ma5([{**row, "time": row["bar_time"]} for row in source])
            else:
                rows = add_ma5(aggregate_intraday(source, requested_minutes, native_minutes or 1, symbol=symbol))
            chart_type = "candlestick"
    else:
        source = _daily_source_rows(conn, symbol)
        coverage_source = source
        rows = add_ma5(aggregate_calendar(source, period))
        chart_type = "candlestick"
    from .index_quantity import INDEXES,chart_note
    add_technical_indicators(rows, symbol,allow_amount_estimate=symbol not in INDEXES.values())
    sources=sorted({r['source'] for r in coverage_source if r.get('source')})
    return {"period": period, "period_label": SUPPORTED_PERIODS[period],
            "chart_type": chart_type, "series": rows, "supports_ma5": chart_type == "candlestick",
            "quantity_note":chart_note(symbol,sources,source_interval_minutes is not None),
            "coverage": _coverage(rows, coverage_source, source_interval_minutes, period)}
