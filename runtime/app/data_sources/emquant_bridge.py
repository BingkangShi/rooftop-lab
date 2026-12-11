"""Read-only Eastmoney Quant terminal (gm SDK) market-data bridge.

The bridge is intentionally a separate process because ``gm.api.run`` owns an
event loop.  Callbacks enqueue ticks/bars immediately; a background writer
persists raw JSONL, normalized SQLite rows, and latency samples in batches.
Only market-data functions are imported.  No order or account function is
referenced by this module.
"""

from __future__ import annotations

import argparse
import importlib
import itertools
import json
import os
import queue
import sys
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from ..db import DATA_LAKE, connect, ensure_data_lake, initialize
from ..portfolio_valuation import update_position_price
from .market import DEFAULT_SYMBOLS, normalize_symbol

SHANGHAI = ZoneInfo("Asia/Shanghai")
SOURCE_CODE = "emquant"
_EVENTS: queue.Queue[dict] = queue.Queue(maxsize=max(1_000, int(os.environ.get("ARGUS_EMQUANT_QUEUE_SIZE", "50000"))))
_SEQUENCE = itertools.count(1)
_GM_SUBSCRIBE = None
_SUBSCRIPTION_SYMBOLS: list[str] = []
_SUBSCRIBE_MINUTES = True
_WRITER = None
_DROPPED_EVENTS = 0


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def gm_symbol(symbol: str) -> str:
    """Convert the platform symbol format to gm's exchange-qualified format."""
    normalized = normalize_symbol(symbol)
    if normalized.startswith(('SHSE.','SZSE.','BJSE.','SHFE.','DCE.','CZCE.','CFFEX.','INE.','GFEX.')):
        return normalized
    if "." in normalized:
        code, exchange = normalized.split(".", 1)
        return {"SH": "SHSE", "SZ": "SZSE", "BJ": "BJSE"}[exchange] + "." + code
    if normalized.startswith(("5", "6", "9")):
        exchange = "SHSE"
    elif normalized.startswith(("4", "8")):
        exchange = "BJSE"
    else:
        exchange = "SZSE"
    return f"{exchange}.{normalized}"


def platform_symbol(symbol: str) -> str:
    """Convert gm's symbol format to the unambiguous local symbol format."""
    exchange, code = str(symbol).upper().split(".", 1)
    if exchange in ('SHFE','DCE','CZCE','CFFEX','INE','GFEX'):
        return exchange+'.'+code
    if exchange == "SHSE" and code.startswith("000"):
        return f"{code}.SH"
    if exchange == "SZSE" and code.startswith("399"):
        return f"{code}.SZ"
    return normalize_symbol(code)


def _value(item: Any, key: str, default=None):
    if isinstance(item, Mapping):
        return item.get(key, default)
    try:
        return item[key]
    except (KeyError, TypeError, IndexError, AttributeError):
        return getattr(item, key, default)


def _number(value, default=None):
    try:
        result = float(value)
        return result if result == result else default
    except (TypeError, ValueError):
        return default


def _datetime(value, fallback: datetime | None = None) -> datetime:
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    if isinstance(value, datetime):
        parsed = value
    elif value:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            parsed = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
    else:
        parsed = fallback or datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    return parsed


def _raw_tick(tick: Any) -> dict:
    fields = ("symbol", "open", "high", "low", "price", "pre_close", "cum_volume",
              "cum_amount", "last_volume", "last_amount", "created_at", "quotes")
    result = {}
    for field in fields:
        value = _value(tick, field)
        if isinstance(value, datetime):
            value = _datetime(value).isoformat()
        elif field == "quotes" and value is not None:
            value = [dict(row) if isinstance(row, Mapping) else repr(row) for row in value]
        result[field] = value
    return result


def normalize_tick(tick: Any, received_at: datetime | None = None) -> dict:
    received = received_at or datetime.now(timezone.utc)
    event_at = _datetime(_value(tick, "created_at"), received)
    price = _number(_value(tick, "price"))
    if price is None or price <= 0:
        raise ValueError("gm tick has no valid positive price")
    previous_close = _number(_value(tick, "pre_close"))
    return {
        "symbol": platform_symbol(_value(tick, "symbol")),
        "name": None,
        "observed_at": event_at.isoformat(),
        "received_at": received.isoformat(),
        "price": price,
        "previous_close": previous_close,
        "open": _number(_value(tick, "open")),
        "high": _number(_value(tick, "high")),
        "low": _number(_value(tick, "low")),
        "volume": _number(_value(tick, "cum_volume")),
        "amount": _number(_value(tick, "cum_amount")),
        "turnover_rate": None,
        "change_value": price - previous_close if previous_close else None,
        "change_pct": (price / previous_close - 1) * 100 if previous_close else None,
        "source": SOURCE_CODE,
    }


def normalize_bar(bar: Any, received_at: datetime | None = None) -> dict:
    received = received_at or datetime.now(timezone.utc)
    event_at = _datetime(_value(bar, "eob") or _value(bar, "created_at"), received)
    prices = {field: _number(_value(bar, field)) for field in ("open", "high", "low", "close")}
    if not prices["close"] or prices["high"] is None or prices["low"] is None or prices["high"] < prices["low"]:
        raise ValueError("gm bar has invalid OHLC fields")
    return {
        "symbol": platform_symbol(_value(bar, "symbol")),
        "bar_time": event_at.isoformat(),
        "received_at": received.isoformat(),
        "interval_minutes": 1,
        **prices,
        "volume": _number(_value(bar, "volume"), 0),
        "amount": _number(_value(bar, "amount"), 0),
        "bar_kind": "OHLC",
        "source": SOURCE_CODE,
    }


def _enqueue(kind: str, payload: dict, raw: dict, callback_ns: int) -> None:
    global _DROPPED_EVENTS
    event = {"kind": kind, "payload": payload, "raw": raw, "callback_ns": callback_ns,
             "sequence_no": next(_SEQUENCE)}
    try:
        _EVENTS.put_nowait(event)
    except queue.Full:
        _DROPPED_EVENTS += 1


def on_tick(context, tick) -> None:
    callback_ns = time.perf_counter_ns()
    received = datetime.now(timezone.utc)
    try:
        _enqueue("tick", normalize_tick(tick, received), _raw_tick(tick), callback_ns)
    except Exception as exc:
        _mark_health("DEGRADED", f"tick normalization failed: {exc!r}")


def on_bar(context, bars) -> None:
    for bar in bars or []:
        callback_ns = time.perf_counter_ns()
        received = datetime.now(timezone.utc)
        try:
            raw = {key: _value(bar, key) for key in
                   ("symbol", "open", "high", "low", "close", "volume", "amount", "bob", "eob")}
            for key in ("bob", "eob"):
                if raw.get(key) is not None:
                    raw[key] = _datetime(raw[key]).isoformat()
            _enqueue("bar", normalize_bar(bar, received), raw, callback_ns)
        except Exception as exc:
            _mark_health("DEGRADED", f"bar normalization failed: {exc!r}")


def on_market_data_connected(context) -> None:
    _mark_health("HEALTHY", None)


def on_market_data_disconnected(context) -> None:
    _mark_health("DEGRADED", "实时行情服务连接断开")


def on_error(context, code, info) -> None:
    _mark_health("DEGRADED", f"gm error {code}: {info}")


def init(context) -> None:
    if _GM_SUBSCRIBE is None or not _SUBSCRIPTION_SYMBOLS:
        raise RuntimeError("gm market bridge was not configured before init")
    _GM_SUBSCRIBE(symbols=_SUBSCRIPTION_SYMBOLS, frequency="tick", count=1,
                  unsubscribe_previous=True)
    if _SUBSCRIBE_MINUTES:
        _GM_SUBSCRIBE(symbols=_SUBSCRIPTION_SYMBOLS, frequency="60s", count=2)
    print(json.dumps({"event": "subscriptions_registered", "source": SOURCE_CODE,
                      "symbols": _SUBSCRIPTION_SYMBOLS,
                      "frequencies": ["tick", "60s"] if _SUBSCRIBE_MINUTES else ["tick"],
                      "registered_at": utc_now()}, ensure_ascii=False), flush=True)


def _mark_health(status: str, error: str | None) -> None:
    try:
        initialize()
        now = utc_now()
        with closing(connect()) as conn:
            conn.execute(
                """UPDATE data_sources SET enabled=1,health_status=?,last_success_at=?,last_error_at=?,last_error=?
                   WHERE code=?""",
                (status, now if status == "HEALTHY" else None, now if error else None, error, SOURCE_CODE),
            )
            conn.commit()
    except Exception:
        pass


class MarketEventWriter(threading.Thread):
    def __init__(self):
        super().__init__(name="argus-emquant-writer", daemon=True)
        self.stop_event = threading.Event()
        self.batch_size = max(1, int(os.environ.get("ARGUS_EMQUANT_BATCH_SIZE", "250")))
        self.flush_seconds = max(.01, float(os.environ.get("ARGUS_EMQUANT_FLUSH_SECONDS", "0.10")))
        self.sample_every = max(1, int(os.environ.get("ARGUS_EMQUANT_LATENCY_SAMPLE_EVERY", "1")))
        self.clock_offset_ms = float(os.environ.get("ARGUS_CLOCK_OFFSET_MS", "0"))
        self.processed = 0

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        initialize()
        ensure_data_lake()
        while not self.stop_event.is_set() or not _EVENTS.empty():
            try:
                first = _EVENTS.get(timeout=self.flush_seconds)
            except queue.Empty:
                continue
            batch = [first]
            deadline = time.monotonic() + self.flush_seconds
            while len(batch) < self.batch_size and time.monotonic() < deadline:
                try:
                    batch.append(_EVENTS.get_nowait())
                except queue.Empty:
                    break
            try:
                self._flush(batch)
            except Exception as exc:
                _mark_health("DEGRADED", f"writer failed: {exc!r}")
                print(json.dumps({"source": SOURCE_CODE, "writer_error": repr(exc)}, ensure_ascii=False))

    def _flush(self, batch: list[dict]) -> None:
        writer_started_ns = time.perf_counter_ns()
        raw_paths: dict[tuple[str, str], Path] = {}
        raw_lines: dict[Path, list[str]] = {}
        for event in batch:
            payload = event["payload"]
            day = str(payload.get("observed_at") or payload.get("bar_time"))[:10].replace("-", "")
            key = (event["kind"], day)
            path = raw_paths.setdefault(
                key, DATA_LAKE / "raw" / "market" / SOURCE_CODE / event["kind"] / f"{day}.jsonl")
            path.parent.mkdir(parents=True, exist_ok=True)
            envelope = {"sequence_no": event["sequence_no"], "received_at": payload["received_at"],
                        "kind": event["kind"], "data": event["raw"]}
            raw_lines.setdefault(path, []).append(json.dumps(envelope, ensure_ascii=False, default=str))
            event["raw_path"] = str(path)
        for path, lines in raw_lines.items():
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(lines) + "\n")

        db_started_ns = time.perf_counter_ns()
        with closing(connect()) as conn:
            source_id = conn.execute("SELECT id FROM data_sources WHERE code=?", (SOURCE_CODE,)).fetchone()[0]
            names = {row[0]: row[1] for row in conn.execute("SELECT symbol,name FROM assets")}
            for event in batch:
                row = event["payload"]
                if event["kind"] == "tick":
                    conn.execute(
                        """INSERT INTO quote_snapshots(asset_symbol,asset_name,observed_at,price,previous_close,open,high,low,
                           change_value,change_pct,volume,amount,turnover_rate,source_id,captured_at,raw_path)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET
                           asset_name=excluded.asset_name,price=excluded.price,previous_close=excluded.previous_close,
                           open=excluded.open,high=excluded.high,low=excluded.low,change_value=excluded.change_value,
                           change_pct=excluded.change_pct,volume=excluded.volume,amount=excluded.amount,
                           captured_at=excluded.captured_at,raw_path=excluded.raw_path""",
                        (row["symbol"], names.get(row["symbol"], row["symbol"]), row["observed_at"], row["price"],
                         row["previous_close"], row["open"], row["high"], row["low"], row["change_value"],
                         row["change_pct"], row["volume"], row["amount"], None, source_id, row["received_at"],
                         event["raw_path"]),
                    )
                    update_position_price(conn, row['symbol'], row['price'], SOURCE_CODE, row['observed_at'])
                else:
                    conn.execute(
                        """INSERT INTO minute_bars(asset_symbol,bar_time,interval_minutes,open,high,low,close,volume,
                           amount,bar_kind,source_id,captured_at,raw_path) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT DO UPDATE SET open=excluded.open,high=excluded.high,low=excluded.low,
                           close=excluded.close,volume=excluded.volume,amount=excluded.amount,
                           captured_at=excluded.captured_at,raw_path=excluded.raw_path""",
                        (row["symbol"], row["bar_time"], 1, row["open"], row["high"], row["low"], row["close"],
                         row["volume"], row["amount"], "OHLC", source_id, row["received_at"], event["raw_path"]),
                    )
            commit_started_ns = time.perf_counter_ns()
            conn.commit()
            persisted_ns = time.perf_counter_ns()
            persisted_at = utc_now()
            commit_ms = (persisted_ns - commit_started_ns) / 1_000_000
            samples = []
            for event in batch:
                if event["kind"] != "tick" or event["sequence_no"] % self.sample_every:
                    continue
                row = event["payload"]
                event_at = _datetime(row["observed_at"])
                received_at = _datetime(row["received_at"])
                raw_age_ms = (received_at - event_at.astimezone(timezone.utc)).total_seconds() * 1000
                samples.append((
                    source_id, "push_tick", row["symbol"], row["observed_at"], row["received_at"], persisted_at,
                    raw_age_ms, raw_age_ms - self.clock_offset_ms, None,
                    (writer_started_ns - event["callback_ns"]) / 1_000_000, commit_ms,
                    (persisted_ns - event["callback_ns"]) / 1_000_000, self.clock_offset_ms,
                    event["sequence_no"], json.dumps({"batch_size": len(batch), "queue_size": _EVENTS.qsize(),
                                                       "dropped_events": _DROPPED_EVENTS}, ensure_ascii=False),
                ))
            if samples:
                conn.executemany(
                    """INSERT INTO market_latency_samples(source_id,sample_kind,asset_symbol,event_at,received_at,
                       persisted_at,source_age_ms,corrected_source_age_ms,request_round_trip_ms,queue_wait_ms,
                       sqlite_commit_ms,callback_to_persist_ms,clock_offset_ms,sequence_no,metadata_json)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", samples,
                )
            conn.execute("""UPDATE data_sources SET enabled=1,health_status='HEALTHY',last_success_at=?,last_error=NULL
                            WHERE id=?""", (persisted_at, source_id))
            conn.commit()
        self.processed += len(batch)
        status_path = DATA_LAKE / "logs" / "emquant_bridge_status.json"
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(json.dumps({"updated_at": persisted_at, "processed_events": self.processed,
                                           "dropped_events": _DROPPED_EVENTS, "queue_size": _EVENTS.qsize(),
                                           "last_batch_size": len(batch),
                                           "db_batch_ms": (persisted_ns - db_started_ns) / 1_000_000},
                                          ensure_ascii=False, indent=2), encoding="utf-8")


def load_local_credentials() -> dict:
    """Load the user-owned, out-of-repository JSON without echoing secrets."""
    configured = os.environ.get("ARGUS_EMQUANT_CONFIG", "").strip()
    path = Path(configured) if configured else Path(__file__).resolve().parents[3] / "strategy_id.json"
    values = {}
    if path.is_file():
        try:
            values = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise ValueError("行情凭据文件无法读取或不是有效 JSON；请检查本机文件") from None
        if not isinstance(values, dict):
            raise ValueError("行情凭据文件必须是 JSON 对象")
    elif configured:
        raise ValueError("ARGUS_EMQUANT_CONFIG 指向的行情凭据文件不存在")
    # Accept the user's single-item arrays as well as plain strings.
    for key in ("id", "strategy_id", "token"):
        if isinstance(values.get(key), list):
            if len(values[key]) != 1 or not isinstance(values[key][0], str):
                raise ValueError(f"行情配置中的 {key} 数组必须只包含一个字符串")
            values[key] = values[key][0]
    for env_key, keys in (
        ("ARGUS_EMQUANT_STRATEGY_ID", ("strategy_id", "id")),
        ("ARGUS_EMQUANT_TOKEN", ("token",)),
    ):
        if not os.environ.get(env_key, "").strip():
            value = next((values[key].strip() for key in keys
                          if isinstance(values.get(key), str) and values[key].strip()), "")
            if value:
                os.environ[env_key] = value
    return {"credential_file": str(path), "credential_file_found": path.is_file()}


def preflight() -> dict:
    credentials = load_local_credentials()
    try:
        module = importlib.import_module("gm.api")
        sdk = True
    except Exception as exc:
        module, version, sdk = None, repr(exc), False
    if module is not None:
        try:
            version = getattr(module, "get_version", lambda: "unknown")()
        except Exception as exc:
            version = f"installed; version query failed: {exc!r}"
    return {
        **credentials,
        "sdk_importable": sdk,
        "sdk_version": str(version),
        "terminal_required": True,
        "token_configured": bool(os.environ.get("ARGUS_EMQUANT_TOKEN")),
        "strategy_id_configured": bool(os.environ.get("ARGUS_EMQUANT_STRATEGY_ID")),
        "universe_mode": os.environ.get("ARGUS_EMQUANT_UNIVERSE", "configured_symbols"),
        "symbols": _configured_symbols(),
        "order_execution_enabled": False,
        "sdk_injects_api_symbols_into_callbacks": True,
    }


def _configured_symbols(cli_symbols: Iterable[str] | None = None) -> list[str]:
    if cli_symbols:
        source = list(cli_symbols)
    else:
        configured = os.environ.get("ARGUS_EMQUANT_SYMBOLS") or os.environ.get("ARGUS_MARKET_SYMBOLS")
        source = configured.split(",") if configured else list(DEFAULT_SYMBOLS)
    return list(dict.fromkeys(gm_symbol(item.strip()) for item in source if item.strip()))


def _records(value: Any) -> list[Any]:
    """Convert gm list/DataFrame-like results without requiring pandas."""
    if value is None:
        return []
    if hasattr(value, "to_dict"):
        try:
            return list(value.to_dict("records"))
        except TypeError:
            pass
    if isinstance(value, (list, tuple)):
        return list(value)
    return list(value)


def discover_all_a_share_and_etf(gm_api: Any, token: str) -> list[str]:
    """Query, archive and register the current A-share and ETF universe."""
    initialize()
    ensure_data_lake()
    gm_api.set_token(token)
    groups = (
        (1010, 101001, "EQUITY"),
        (1020, 102001, "ETF"),
    )
    discovered: list[tuple[Any, str]] = []
    for sec_type1, sec_type2, asset_type in groups:
        result = gm_api.get_symbols(
            sec_type1=sec_type1, sec_type2=sec_type2,
            exchanges=["SHSE", "SZSE", "BJSE"], skip_suspended=False,
            skip_st=False, df=False,
        )
        discovered.extend((row, asset_type) for row in _records(result))

    captured = utc_now()
    raw_dir = DATA_LAKE / "raw" / "market" / SOURCE_CODE / "universe"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{datetime.now(SHANGHAI):%Y%m%dT%H%M%S}.json"
    raw_payload = []
    symbols: list[str] = []
    for row, asset_type in discovered:
        symbol = str(_value(row, "symbol", "")).strip().upper()
        if not symbol:
            continue
        symbols.append(symbol)
        raw_payload.append({
            "symbol": symbol,
            "sec_name": _value(row, "sec_name") or _value(row, "name"),
            "listed_date": str(_value(row, "listed_date") or ""),
            "delisted_date": str(_value(row, "delisted_date") or ""),
            "asset_type": asset_type,
        })
    raw_path.write_text(json.dumps(raw_payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    with closing(connect()) as conn:
        source_id = conn.execute("SELECT id FROM data_sources WHERE code=?", (SOURCE_CODE,)).fetchone()[0]
        for item in raw_payload:
            local_symbol = platform_symbol(item["symbol"])
            conn.execute(
                """INSERT INTO assets(symbol,exchange_symbol,name,market,asset_type,currency,data_status)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET
                   exchange_symbol=excluded.exchange_symbol,
                   name=CASE WHEN assets.data_status='DEMO' THEN excluded.name ELSE assets.name END,
                   asset_type=excluded.asset_type,
                   data_status=CASE WHEN assets.data_status='DEMO' THEN excluded.data_status ELSE assets.data_status END""",
                (local_symbol, item["symbol"], item["sec_name"] or local_symbol,
                 "CN", item["asset_type"], "CNY", "EMQUANT_DISCOVERED"),
            )
        conn.execute(
            """INSERT INTO ingestion_runs(source_id,dataset,started_at,finished_at,status,row_count,raw_path)
               VALUES(?,?,?,?,'SUCCESS',?,?)""",
            (source_id, "a_share_etf_universe", captured, utc_now(), len(raw_payload), str(raw_path)),
        )
        conn.commit()

    limit = max(0, int(os.environ.get("ARGUS_EMQUANT_MAX_SYMBOLS", "0")))
    unique = list(dict.fromkeys(symbols))
    return unique[:limit] if limit else unique


def run_bridge(symbols: Iterable[str] | None = None, subscribe_minutes: bool = True) -> None:
    global _GM_SUBSCRIBE, _SUBSCRIPTION_SYMBOLS, _SUBSCRIBE_MINUTES, _WRITER
    load_local_credentials()
    token = os.environ.get("ARGUS_EMQUANT_TOKEN", "").strip()
    strategy_id = os.environ.get("ARGUS_EMQUANT_STRATEGY_ID", "").strip()
    if not token or not strategy_id:
        raise RuntimeError("请在本机设置 ARGUS_EMQUANT_TOKEN 与 ARGUS_EMQUANT_STRATEGY_ID；不要发送到聊天或提交到 Git")
    try:
        gm_api = importlib.import_module("gm.api")
    except ImportError as exc:
        raise RuntimeError("未安装官方 gm SDK；请在东财掘金量化终端内执行 SDK 下载/安装") from exc
    _GM_SUBSCRIBE = gm_api.subscribe
    if os.environ.get("ARGUS_EMQUANT_UNIVERSE", "").strip().lower() == "all":
        _SUBSCRIPTION_SYMBOLS = discover_all_a_share_and_etf(gm_api, token)
    else:
        _SUBSCRIPTION_SYMBOLS = _configured_symbols(symbols)
    if not _SUBSCRIPTION_SYMBOLS:
        raise RuntimeError("没有可订阅的股票或 ETF 标的")
    _SUBSCRIBE_MINUTES = subscribe_minutes
    initialize()
    _mark_health("UNKNOWN", None)
    _WRITER = MarketEventWriter()
    _WRITER.start()
    original_argv = sys.argv
    try:
        # gm parses argv itself and reimports the callback module.  Keep our CLI
        # flags out of its parser and use a separate, canonical callback module.
        sys.argv = [original_argv[0]]
        gm_api.run(strategy_id=strategy_id, filename=Path(__file__).with_name("emquant_callbacks.py").resolve().as_posix(),
                   mode=gm_api.MODE_LIVE, token=token)
    finally:
        sys.argv = original_argv
        _WRITER.stop()
        _WRITER.join(timeout=10)


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Eastmoney Quant gm tick/bar bridge")
    parser.add_argument("--symbol", action="append", help="local symbol such as 600519 or 000001.SH")
    parser.add_argument("--no-minute", action="store_true", help="subscribe only to tick data")
    parser.add_argument("--check", action="store_true", help="check SDK/config without exposing the token")
    args = parser.parse_args()
    if args.check:
        # The SDK registers os._exit at shutdown; explicitly flush JSON so
        # redirected stdout still receives the preflight result.
        print(json.dumps(preflight(), ensure_ascii=False, indent=2), flush=True)
        return 0
    env_minutes = os.environ.get("ARGUS_EMQUANT_SUBSCRIBE_60S", "1").strip().lower() not in {"0", "false", "no"}
    run_bridge(args.symbol, env_minutes and not args.no_minute)
    return 0


if __name__ == "__main__":
    # Callbacks and launcher must share one module's queue/subscription state.
    raise SystemExit(importlib.import_module("app.data_sources.emquant_bridge").main())
