"""Market-data latency measurement and persisted comparison reports."""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

from ..db import DATA_LAKE, connect, ensure_data_lake, initialize
from .market import (DEFAULT_SYMBOLS, _write_quotes, fetch_eastmoney_quote,
                     fetch_tencent_quotes, normalize_symbol)

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=SHANGHAI)


def _market_session(now: datetime | None = None) -> str:
    local = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    minute = local.hour * 60 + local.minute
    if local.weekday() >= 5:
        return "CLOSED_WEEKEND"
    if 570 <= minute <= 690 or 780 <= minute <= 900:
        return "CONTINUOUS_TRADING"
    if 555 <= minute < 570:
        return "OPENING_AUCTION"
    return "CLOSED_OR_BREAK"


def _percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(quantile * len(ordered)) - 1))
    return round(ordered[index], 3)


def summarize(samples: list[dict]) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict]] = {}
    for sample in samples:
        grouped.setdefault((sample["source"], sample["sample_kind"]), []).append(sample)
    result = []
    metrics = ("corrected_source_age_ms", "request_round_trip_ms", "queue_wait_ms",
               "sqlite_commit_ms", "callback_to_persist_ms")
    for (source, kind), rows in sorted(grouped.items()):
        summary = {"source": source, "sample_kind": kind, "samples": len(rows)}
        for metric in metrics:
            values = [float(row[metric]) for row in rows if row.get(metric) is not None]
            summary[metric] = {
                "p50": _percentile(values, .50), "p95": _percentile(values, .95),
                "p99": _percentile(values, .99), "max": round(max(values), 3) if values else None,
            }
        result.append(summary)
    return result


def _store_http_samples(source: str, items: list[dict], received_at: datetime,
                        persisted_at: datetime, request_ms: float, persist_ms: float) -> None:
    clock_offset_ms = float(os.environ.get("ARGUS_CLOCK_OFFSET_MS", "0"))
    with closing(connect()) as conn:
        source_id = conn.execute("SELECT id FROM data_sources WHERE code=?", (source,)).fetchone()[0]
        rows = []
        for sequence, item in enumerate(items, 1):
            event_at = _parse_time(item["observed_at"])
            source_age_ms = (received_at - event_at.astimezone(timezone.utc)).total_seconds() * 1000
            rows.append((
                source_id, "http_poll", item["symbol"], item["observed_at"], received_at.isoformat(),
                persisted_at.isoformat(), source_age_ms, source_age_ms - clock_offset_ms, request_ms,
                None, None, persist_ms, clock_offset_ms, sequence,
                json.dumps({"request_metric": "request_plus_decode_and_parse",
                            "market_session": _market_session(received_at)}, ensure_ascii=False),
            ))
        conn.executemany(
            """INSERT INTO market_latency_samples(source_id,sample_kind,asset_symbol,event_at,received_at,
               persisted_at,source_age_ms,corrected_source_age_ms,request_round_trip_ms,queue_wait_ms,
               sqlite_commit_ms,callback_to_persist_ms,clock_offset_ms,sequence_no,metadata_json)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows,
        )
        conn.commit()


def probe_http(symbols: Iterable[str], samples: int = 10, interval_seconds: float = 1.0,
               providers: Iterable[str] = ("tencent", "eastmoney")) -> list[dict]:
    """Measure current HTTP fallbacks and persist every returned quote."""
    initialize()
    symbols = list(dict.fromkeys(normalize_symbol(item) for item in symbols))
    providers = set(providers)
    request_timeout = max(.25, float(os.environ.get("ARGUS_LATENCY_HTTP_TIMEOUT_SECONDS", "3")))
    outcomes = []
    for sample_no in range(max(1, samples)):
        if "tencent" in providers:
            started = time.perf_counter_ns()
            try:
                items, raw = fetch_tencent_quotes(symbols, timeout=request_timeout)
                received = datetime.now(timezone.utc)
                request_ms = (time.perf_counter_ns() - started) / 1_000_000
                persist_started = time.perf_counter_ns()
                _write_quotes(items, raw, "tencent")
                persisted = datetime.now(timezone.utc)
                persist_ms = (time.perf_counter_ns() - persist_started) / 1_000_000
                _store_http_samples("tencent", items, received, persisted, request_ms, persist_ms)
                outcomes.append({"source": "tencent", "sample": sample_no + 1, "status": "SUCCESS",
                                 "symbols": len(items), "request_ms": round(request_ms, 3),
                                 "persist_ms": round(persist_ms, 3)})
            except Exception as exc:
                outcomes.append({"source": "tencent", "sample": sample_no + 1,
                                 "status": "FAILED", "error": repr(exc)})
        if "eastmoney" in providers:
            for symbol in symbols:
                started = time.perf_counter_ns()
                try:
                    item, raw = fetch_eastmoney_quote(symbol, timeout=request_timeout)
                    received = datetime.now(timezone.utc)
                    request_ms = (time.perf_counter_ns() - started) / 1_000_000
                    persist_started = time.perf_counter_ns()
                    _write_quotes([item], raw, "eastmoney")
                    persisted = datetime.now(timezone.utc)
                    persist_ms = (time.perf_counter_ns() - persist_started) / 1_000_000
                    _store_http_samples("eastmoney", [item], received, persisted, request_ms, persist_ms)
                    outcomes.append({"source": "eastmoney", "sample": sample_no + 1, "status": "SUCCESS",
                                     "symbol": symbol, "request_ms": round(request_ms, 3),
                                     "persist_ms": round(persist_ms, 3)})
                except Exception as exc:
                    outcomes.append({"source": "eastmoney", "sample": sample_no + 1,
                                     "symbol": symbol, "status": "FAILED", "error": repr(exc)})
        if sample_no + 1 < samples:
            time.sleep(max(0, interval_seconds))
    return outcomes


def recent_samples(source: str = "all", window_minutes: int = 10) -> list[dict]:
    initialize()
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=max(1, window_minutes))).isoformat()
    params: list = [cutoff]
    source_clause = ""
    if source != "all":
        source_clause = " AND ds.code=?"
        params.append(source)
    with closing(connect()) as conn:
        rows = conn.execute(
            """SELECT l.*,ds.code AS source FROM market_latency_samples l
               JOIN data_sources ds ON ds.id=l.source_id WHERE l.received_at>=?""" + source_clause +
            " ORDER BY l.received_at", params,
        ).fetchall()
    return [dict(row) for row in rows]


def build_report(source: str = "all", window_minutes: int = 10, probe_results=None) -> dict:
    rows = recent_samples(source, window_minutes)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "market_session": _market_session(),
        "clock_offset_ms_assumed": float(os.environ.get("ARGUS_CLOCK_OFFSET_MS", "0")),
        "window_minutes": window_minutes,
        "summary": summarize(rows),
        "probe_results": probe_results or [],
        "interpretation": {
            "corrected_source_age_ms": "源时间戳到本机收到数据；只有系统时钟已同步时才可信",
            "request_round_trip_ms": "HTTP 请求、响应读取、解码与解析总耗时；推送源不提供该值",
            "queue_wait_ms": "gm 回调入队到批处理线程开始工作的时间",
            "sqlite_commit_ms": "本批 SQLite commit 耗时",
            "callback_to_persist_ms": "本机收到数据到行情记录完成首次持久化的时间",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Persisted market-data latency benchmark")
    parser.add_argument("--source", choices=("all", "http", "emquant", "tencent", "eastmoney"), default="all")
    parser.add_argument("--symbol", action="append", help="repeat for multiple symbols")
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--interval-seconds", type=float, default=1.0)
    parser.add_argument("--window-minutes", type=int, default=10)
    args = parser.parse_args()
    symbols = args.symbol or list(DEFAULT_SYMBOLS[:2])
    probe_results = []
    if args.source in {"all", "http", "tencent", "eastmoney"}:
        providers = ("tencent", "eastmoney") if args.source in {"all", "http"} else (args.source,)
        probe_results = probe_http(symbols, args.samples, args.interval_seconds, providers)
    report_source = "all" if args.source in {"all", "http"} else args.source
    report = build_report(report_source, args.window_minutes, probe_results)
    ensure_data_lake()
    target = DATA_LAKE / "research" / "latency" / f"latency_{datetime.now(SHANGHAI):%Y%m%dT%H%M%S}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(target)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
