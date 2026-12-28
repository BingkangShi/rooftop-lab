"""Local HTTP entrypoint for RoofTop Lab.

Delegates all ``/api/*`` and ``/workbench*`` routes to the DSH-inspired
Sidebar-Page Plugin Kernel (``app.plugin_kernel``) and Unified 3-Tool
Dispatchers (``app.unified_tools``) while preserving backwards-compatible
module-level symbols and strict same-origin write guards.
"""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import copy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
import threading
import time
from urllib.parse import urlparse

from .alerts import smtp_status
from .analytics import calculate_risk_lines, evaluate_discipline, market_risk, policy_catalog
from .charting import SUPPORTED_PERIODS, add_ma5, add_technical_indicators, build_chart_series
from .chat import (
    CHAT_MODEL,
    archive_session,
    available_models,
    delete_session,
    list_archived_sessions,
    list_sessions,
    messages_for,
    rollback_session_turn,
    send_message,
)
from .data_sources.desktop import probe_desktop_sources
from .data_sources.intelligence import (
    collect_bilibili,
    collect_sec_submissions,
    collect_x_recent,
    source_access_status,
)
from .data_sources.market import normalize_symbol
from .db import DATA_LAKE, connect, initialize
from .http_body import read_http_body, read_http_json_dict
from .models import route_status
from .persistence import persist_event_graph as _persist_event_graph
from .plugin_kernel import PluginContext, get_kernel
from .portfolio_valuation import load_position, portfolio_payload, quote_order_sql, risk_payload
from .reports import report_library_payload, trigger_report_refresh
from .research import run_backtest, run_factor, strategy_lab_payload
from .search import exact_search, semantic_search, semantic_status, sync_semantic_index
from .skill_visualizer import render_skill_svg_bytes, visualize_skill
from .tutorial_service import dispatch_tutorial_action, list_chapters, read_chapter, search_tutorial
from .unified_tools import (
    dispatch_event_forecast,
    dispatch_finance_library,
    dispatch_quant_lab,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
_DEFAULT_REPO_LAKE = (Path(__file__).resolve().parents[1] / "data_lake").resolve()
_UI_PREFS_LOCK = threading.Lock()


def _ui_preferences_path() -> Path:
    cur_lake = Path(DATA_LAKE).resolve()
    if cur_lake != _DEFAULT_REPO_LAKE:
        return cur_lake / "State" / "ui_preferences.json"
    env_lake = os.environ.get("ARGUS_DATA_LAKE", "").strip()
    if env_lake:
        return Path(env_lake).resolve() / "State" / "ui_preferences.json"
    return cur_lake / "State" / "ui_preferences.json"


def _normalize_ui_lang(raw_val: object, *, strict: bool = False) -> str:
    s = str(raw_val or "").strip().lower()
    if s in ("en", "en-us", "en_us", "en-gb", "english"):
        return "en"
    if s in ("zh", "zh-cn", "zh_cn", "zh-hans", "zh-tw", "chinese"):
        return "zh"
    if strict:
        raise ValueError("lang must be 'en' or 'zh'")
    return "zh"


def current_ui_lang() -> str:
    pref_path = _ui_preferences_path()
    try:
        if pref_path.is_file():
            data = json.loads(pref_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return _normalize_ui_lang(data.get("lang"), strict=False)
    except Exception:
        pass
    return "zh"


def save_ui_preferences(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("request body must be a JSON object")
    saved_lang = _normalize_ui_lang(payload.get("lang"), strict=True)
    pref_path = _ui_preferences_path()
    body_txt = json.dumps({"lang": saved_lang}, ensure_ascii=False, indent=2) + "\n"
    with _UI_PREFS_LOCK:
        pref_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = pref_path.with_name(f".ui_preferences.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp_path.write_text(body_txt, encoding="utf-8")
            os.replace(tmp_path, pref_path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
    return {"ok": True, "lang": saved_lang}


def _static_roots() -> list[Path]:
    roots: list[Path] = []
    overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
    if overlay_env:
        try:
            ov_static = (Path(overlay_env) / "app" / "static").resolve()
            if ov_static.is_dir():
                roots.append(ov_static)
        except Exception:
            pass
    roots.append(STATIC_DIR.resolve())
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle:
        try:
            b_static = (Path(env_bundle) / "app" / "static").resolve()
            if b_static.is_dir() and b_static not in roots:
                roots.append(b_static)
        except Exception:
            pass
    return roots


def _resolve_static_file(rel_path: str) -> Path:
    clean_rel = str(rel_path or "").lstrip("/") or "index.html"
    for root in _static_roots():
        cand = root / clean_rel
        try:
            resolved = cand.resolve(strict=True)
            resolved.relative_to(root)
            if resolved.is_file():
                return resolved
        except (FileNotFoundError, ValueError, OSError):
            continue
    return STATIC_DIR / clean_rel


def _rows(rows):
    return [dict(row) for row in rows]


def _graph_properties(node):
    try:
        value = json.loads(node.get("properties_json") or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _graph_remote_source(identifier):
    """Read only a stored document ID through the configured private data API."""
    from . import data_backend_client
    try:
        value = data_backend_client.request("/v1/records/" + identifier, timeout=8)
        if not isinstance(value, dict) or value.get("record_id") != identifier or value.get("data_type") != "source_document":
            return None
        payload = value.get("payload")
        if not isinstance(payload, dict) or str(payload.get("id")) != identifier.split(":", 1)[1]:
            return None
        return {key: payload.get(key) for key in ("title", "body", "source_name", "published_at", "content_hash")}
    except (data_backend_client.BackendError, ValueError, TypeError):
        return None


_EVENT_GRAPH_CACHE_LOCK = threading.Lock()
_EVENT_GRAPH_CACHE: "OrderedDict[tuple[str, int], tuple[float, dict]]" = OrderedDict()
_EVENT_GRAPH_CACHE_TTL_SECONDS = 30.0
_EVENT_GRAPH_CACHE_MAX_ENTRIES = 64


def invalidate_event_graph_cache(graph_id=None) -> None:
    with _EVENT_GRAPH_CACHE_LOCK:
        if graph_id is None:
            _EVENT_GRAPH_CACHE.clear()
            return
        try:
            gid = int(graph_id)
        except (TypeError, ValueError):
            _EVENT_GRAPH_CACHE.clear()
            return
        for key in [k for k in _EVENT_GRAPH_CACHE if k[1] == gid]:
            _EVENT_GRAPH_CACHE.pop(key, None)


def persist_event_graph(*args, **kwargs):
    result = _persist_event_graph(*args, **kwargs)
    gid = result.get("graph_id") if isinstance(result, dict) else None
    invalidate_event_graph_cache(gid)
    return result


def _event_graph_cache_allowed(is_default_db: bool) -> bool:
    if not is_default_db or os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    try:
        from . import data_backend_client
        if getattr(data_backend_client.request, "__module__", "") != data_backend_client.__name__:
            return False
    except Exception:
        return False
    return True


def get_cached_event_graph_payload(graph_id):
    from .db import connect as _default_connect
    is_default_db = connect is _default_connect
    if not _event_graph_cache_allowed(is_default_db):
        return None
    key = (str(DATA_LAKE), int(graph_id))
    now_m = time.monotonic()
    with _EVENT_GRAPH_CACHE_LOCK:
        hit = _EVENT_GRAPH_CACHE.get(key)
        if hit is not None:
            ts, payload = hit
            if now_m - ts < _EVENT_GRAPH_CACHE_TTL_SECONDS:
                _EVENT_GRAPH_CACHE.move_to_end(key)
                return copy.deepcopy(payload)
            _EVENT_GRAPH_CACHE.pop(key, None)
    return None


def store_cached_event_graph_payload(graph_id, payload) -> None:
    if payload is None:
        return
    from .db import connect as _default_connect
    is_default_db = connect is _default_connect
    if not _event_graph_cache_allowed(is_default_db):
        return
    key = (str(DATA_LAKE), int(graph_id))
    with _EVENT_GRAPH_CACHE_LOCK:
        _EVENT_GRAPH_CACHE[key] = (time.monotonic(), copy.deepcopy(payload))
        _EVENT_GRAPH_CACHE.move_to_end(key)
        while len(_EVENT_GRAPH_CACHE) > _EVENT_GRAPH_CACHE_MAX_ENTRIES:
            _EVENT_GRAPH_CACHE.popitem(last=False)


def _finalize_event_graph_payload(bundle, *, is_default_db: bool, graph_id=None):
    if bundle is None:
        return None
    from . import event_forecast_cache
    if is_default_db:
        try:
            event_forecast_cache.cache_graph_baseline(bundle)
        except Exception:
            pass
    try:
        out = event_forecast_cache.apply_graph_overrides(bundle)
    except Exception:
        out = bundle
    if graph_id is not None and out is not None:
        store_cached_event_graph_payload(graph_id, out)
    return out


def event_graph_payload(graph_id):
    """Restore snapshot context and resolve missing source text without DB writes."""
    from .db import connect as _default_connect
    is_default_db = connect is _default_connect
    cached = get_cached_event_graph_payload(graph_id) if is_default_db else None
    if cached is not None:
        return cached
    if is_default_db and int(graph_id) >= 10000:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled():
            rem_direct = on_demand_remote.get_remote_event_graph_payload(graph_id)
            if rem_direct is not None:
                return _finalize_event_graph_payload(rem_direct, is_default_db=is_default_db, graph_id=graph_id)

    pending = {}
    with closing(connect()) as conn:
        saved = conn.execute("SELECT * FROM event_graphs WHERE id=?", (graph_id,)).fetchone()
        if saved is None:
            if is_default_db:
                from . import on_demand_remote
                if on_demand_remote.is_live_remote_enabled():
                    return _finalize_event_graph_payload(
                        on_demand_remote.get_remote_event_graph_payload(graph_id),
                        is_default_db=is_default_db,
                        graph_id=graph_id,
                    )
            return None
        if is_default_db:
            from . import on_demand_remote
            if on_demand_remote.is_live_remote_enabled():
                rem_key = on_demand_remote.domain_graph_key_for_id(graph_id)
                local_key = str(saved["graph_key"] or "")
                synthetic_keys = {
                    "ai-open-source-valuation",
                    "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
                    "bank-etf-512800-macro-liquidity-independent-forecast-20261027",
                    "bank-etf-512800-" + "zhanguo-skill-independent-forecast-20261027",
                }
                if rem_key and (rem_key != local_key or local_key in synthetic_keys):
                    rem_bundle = on_demand_remote.get_remote_event_graph_payload(graph_id)
                    if rem_bundle is not None:
                        return _finalize_event_graph_payload(rem_bundle, is_default_db=is_default_db, graph_id=graph_id)
        graph = dict(saved)
        snapshot = conn.execute(
            "SELECT payload_json FROM graph_snapshots WHERE graph_id=? ORDER BY id DESC LIMIT 1",
            (graph_id,),
        ).fetchone()
        if snapshot:
            try:
                metadata = json.loads(snapshot["payload_json"]).get("graph", {})
                if isinstance(metadata, dict) and metadata.get("graph_key") == graph["graph_key"]:
                    for key in (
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
                        if key in metadata:
                            graph[key] = metadata[key]
            except (ValueError, TypeError, AttributeError):
                pass
        nodes = _rows(conn.execute("SELECT * FROM graph_nodes WHERE graph_id=? ORDER BY id", (graph_id,)).fetchall())
        edges = _rows(conn.execute("SELECT * FROM graph_edges WHERE graph_id=? ORDER BY id", (graph_id,)).fetchall())
        for node in nodes:
            reference = re.fullmatch(r"source_documents:([0-9]{1,18})", node.get("relational_ref") or "")
            if not reference:
                continue
            doc = conn.execute(
                "SELECT id,title,body,source_name,published_at FROM source_documents WHERE id=?",
                (int(reference[1]),),
            ).fetchone()
            properties = _graph_properties(node)
            expected_hash = properties.get("content_hash")
            local_version = (
                (
                    not expected_hash
                    or conn.execute(
                        "SELECT 1 FROM source_document_versions WHERE document_id=? AND content_hash=? LIMIT 1",
                        (int(reference[1]), expected_hash),
                    ).fetchone()
                )
                if doc
                else None
            )
            if doc and local_version:
                from .event_materials import linked_content
                source = linked_content(conn, doc, node)
                node.update(
                    content=source["body"] or source["title"],
                    publisher=doc["source_name"],
                    published_at=doc["published_at"],
                    source_content_status="local",
                )
                continue
            identifier = properties.get("source_record_id") or properties.get("record_id")
            if identifier == "source-document:" + reference[1]:
                pending.setdefault(identifier, []).append(node)
            else:
                node["source_content_status"] = "unavailable"
    counts = {
        "backend_loaded": 0,
        "unavailable": sum(node.get("source_content_status") == "unavailable" for node in nodes),
        "changed": 0,
    }
    if pending:
        with ThreadPoolExecutor(max_workers=min(8, len(pending)), thread_name_prefix="graph-source-read") as pool:
            for identifier, source in zip(pending, pool.map(_graph_remote_source, pending)):
                for node in pending[identifier]:
                    if source is None:
                        node["source_content_status"] = "unavailable"
                        counts["unavailable"] += 1
                        continue
                    expected = _graph_properties(node).get("content_hash")
                    changed = bool(expected and expected != source.get("content_hash"))
                    node.update(
                        content=source.get("body") or source.get("title") or node["label"],
                        publisher=source.get("source_name"),
                        published_at=source.get("published_at"),
                        source_content_status="changed" if changed else "backend",
                    )
                    counts["changed" if changed else "backend_loaded"] += 1
    graph["source_content"] = counts
    return _finalize_event_graph_payload({"graph": graph, "nodes": nodes, "edges": edges}, is_default_db=is_default_db, graph_id=graph_id)


def dashboard_payload():
    """Assemble overview dashboard concurrently across ``overview`` sub-unit thread pools."""
    kernel = get_kernel()
    sup = kernel.plugin("overview")
    if sup is not None and getattr(sup, "module", None) is not None:
        return sup.module.build_parallel_dashboard(PluginContext(sup, kernel))
    raise RuntimeError("overview plugin not loaded")


def _infer_asset_metadata(conn, symbol: str, quote=None) -> dict:
    s = str(symbol or "").strip().upper()
    known_names = {
        "000001.SH": "上证指数",
        "399001.SZ": "深证成指",
        "399006.SZ": "创业板指",
        "000688.SH": "科创50",
        "000300.SH": "沪深300",
        "BJSE.899050": "北证50",
        "HKI.HSI": "恒生指数",
        "HKI.HSTECH": "恒生科技",
        "USI.DJI": "道琼斯",
        "USI.GSPC": "标普500",
        "USI.IXIC": "纳斯达克",
        "USI.RUT": "罗素2000",
        "USI.SOX": "费城半导体",
        "CRYPTO.BTCUSD": "比特币 BTC",
        "CRYPTO.ETHUSD": "以太坊 ETH",
    }
    pool_item = None
    try:
        rp_rows = conn.execute("SELECT item_json FROM research_pool").fetchall()
        for rp in rp_rows:
            d = json.loads(rp[0])
            if str(d.get("symbol") or "").upper() == s or str(d.get("local_symbol") or "").upper() == s:
                pool_item = d
                break
    except Exception:
        pool_item = None

    if s.startswith(("HKI.", "HK.", "HKEX.")):
        market, currency = "HK", "HKD"
    elif s.startswith(("USI.", "US.", "NYSE.", "NASDAQ.")):
        market, currency = "US", "USD"
    elif s.startswith("CRYPTO."):
        market, currency = "CRYPTO", "USD"
    elif s.startswith(("FX.", "COM.")):
        market, currency = "GLOBAL", "USD"
    else:
        market, currency = "CN", "CNY"

    if pool_item and pool_item.get("asset_type"):
        asset_type = str(pool_item["asset_type"]).upper()
    elif s.startswith("CRYPTO."):
        asset_type = "CRYPTO"
    elif s.startswith(("HKI.", "USI.", "CSI.", "THS.")) or s in {
        "BJSE.899050", "000001.SH", "399001.SZ", "399006.SZ", "000688.SH", "000300.SH"
    }:
        asset_type = "INDEX"
    elif re.fullmatch(r"(?:51|56|58|159)\d{3,4}(?:\.(?:SH|SZ))?", s):
        asset_type = "ETF"
    else:
        asset_type = "EQUITY"

    name = (
        (quote["asset_name"] if quote and quote["asset_name"] else None)
        or (pool_item.get("name") if pool_item else None)
        or known_names.get(s)
        or symbol
    )
    return {
        "symbol": symbol,
        "name": name,
        "market": market,
        "asset_type": asset_type,
        "currency": currency,
        "data_status": "REALTIME_ONLY",
    }


def chart_payload(symbol, period="1d"):
    from .db import connect as _default_connect

    use_parallel_daily = (
        period != "1d"
        and connect is _default_connect
        and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
    )
    daily_future = None
    daily_executor = None
    if use_parallel_daily:
        from concurrent.futures import ThreadPoolExecutor

        def _build_daily_series():
            with closing(connect()) as dconn:
                return build_chart_series(dconn, symbol, "1d")["series"]

        daily_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chart-daily-risk")
        daily_future = daily_executor.submit(_build_daily_series)

    try:
        with closing(connect()) as conn:
            asset = conn.execute("SELECT * FROM assets WHERE symbol=?", (symbol,)).fetchone()
            quote = conn.execute(
                f"""SELECT q.*,ds.code AS source FROM quote_snapshots q JOIN data_sources ds ON ds.id=q.source_id
                   WHERE q.asset_symbol=? ORDER BY {quote_order_sql()} LIMIT 1""",
                (symbol,),
            ).fetchone()
            chart = build_chart_series(conn, symbol, period)
            if not asset and not quote and not chart["series"]:
                return None
            if asset:
                asset_dict = dict(asset)
                sym_up = str(symbol or "").strip().upper()
                if sym_up.startswith(("HKI.", "HK.", "HKEX.")) and asset_dict.get("market") == "CN":
                    asset_dict["market"] = "HK"
                    asset_dict["currency"] = "HKD"
                elif sym_up.startswith(("USI.", "US.")) and asset_dict.get("market") == "CN":
                    asset_dict["market"] = "US"
                    asset_dict["currency"] = "USD"
                elif sym_up.startswith("CRYPTO.") and asset_dict.get("currency") == "CNY":
                    asset_dict["market"] = "CRYPTO"
                    asset_dict["currency"] = "USD"
            else:
                asset_dict = _infer_asset_metadata(conn, symbol, quote)
            position = load_position(conn, symbol) if asset else None
            lines = position["lines"] if position else None
            from .index_quantity import INDEXES, SOURCE
            component_index = symbol in INDEXES.values()
            official_daily = chart["coverage"]["sources"] == [SOURCE]
            if (
                quote
                and asset_dict.get("asset_type") != "CRYPTO"
                and period == "1d"
                and chart["series"]
                and not (official_daily and str(quote["observed_at"])[:10] <= str(chart["series"][-1]["time"])[:10])
            ):
                observed_date = str(quote["observed_at"])[:10]
                current = {
                    "time": observed_date,
                    "open": quote["open"] or quote["price"],
                    "high": quote["high"] or quote["price"],
                    "low": quote["low"] or quote["price"],
                    "close": quote["price"],
                    "volume": quote["volume"] or 0,
                    "amount": quote["amount"] or 0,
                }
                if component_index:
                    current.update(volume=None, amount=None)
                    chart["quantity_note"] += "；最新报价日量额暂不混入，等待成分股日线"
                if str(chart["series"][-1]["time"])[:10] == observed_date:
                    prev_bar = chart["series"][-1]
                    prev_vol = prev_bar.get("volume")
                    prev_amt = prev_bar.get("amount")
                    prev_bar.update(current)
                    if (prev_bar.get("volume") is None or prev_bar.get("volume") == 0) and prev_vol:
                        prev_bar["volume"] = prev_vol
                    if (prev_bar.get("amount") is None or prev_bar.get("amount") == 0) and prev_amt:
                        prev_bar["amount"] = prev_amt
                elif observed_date > str(chart["series"][-1]["time"])[:10]:
                    chart["series"].append(current)
                add_ma5(chart["series"])
                add_technical_indicators(chart["series"], symbol, allow_amount_estimate=not component_index)
                chart["coverage"]["view_last_bar"] = observed_date
            if quote and chart["series"] and quote["turnover_rate"] is not None:
                chart["series"][-1]["turnover_rate"] = quote["turnover_rate"]
            if period == "1d":
                daily = chart["series"]
            elif daily_future is not None:
                try:
                    daily = daily_future.result()
                except Exception:
                    daily = build_chart_series(conn, symbol, "1d")["series"]
            else:
                daily = build_chart_series(conn, symbol, "1d")["series"]
            return {
                "asset": asset_dict,
                "quote": dict(quote) if quote else None,
                "lines": lines,
                "position_valuation": (
                    {
                        k: position.get(k)
                        for k in (
                            "has_reliable_price",
                            "valuation_reason",
                            "verification_status",
                            "valuation_status",
                            "price_source",
                            "price_observed_at",
                        )
                    }
                    if position
                    else None
                ),
                "risk": (
                    market_risk([p["close"] for p in daily])
                    if len(daily) >= 21
                    else {
                        "annualized_volatility": None,
                        "max_drawdown": None,
                        "momentum_20d": None,
                        "status": "INSUFFICIENT_HISTORY",
                        "sample_count": len(daily),
                    }
                ),
                "periods": [{"key": key, "label": label} for key, label in SUPPORTED_PERIODS.items()],
                **chart,
            }
    finally:
        if daily_executor is not None:
            daily_executor.shutdown(wait=False, cancel_futures=True)


def portfolio_risk_payload(symbol):
    symbol = normalize_symbol(symbol)
    with closing(connect()) as conn:
        return risk_payload(conn, symbol)


def market_quotes_payload(symbols):
    normalized = [normalize_symbol(symbol) for symbol in symbols]
    if not normalized:
        return {"quotes": []}
    from .db import connect as _default_connect
    if connect is _default_connect:
        from . import on_demand_remote
        on_demand_remote.refresh_live_quotes_throttled(ttl_seconds=4.0)
    placeholders = ",".join("?" for _ in normalized)
    with closing(connect()) as conn:
        rows = conn.execute(
            f"""WITH ranked_quotes AS (
                    SELECT q.rowid AS quote_id,
                           ROW_NUMBER() OVER (PARTITION BY q.asset_symbol ORDER BY {quote_order_sql()}) AS quote_rank
                    FROM quote_snapshots q JOIN data_sources ds ON ds.id=q.source_id
                    WHERE q.asset_symbol IN ({placeholders})
                )
                SELECT q.*,ds.code AS source FROM ranked_quotes ranked
                  JOIN quote_snapshots q ON q.rowid=ranked.quote_id
                  JOIN data_sources ds ON ds.id=q.source_id
                WHERE ranked.quote_rank=1
                ORDER BY q.asset_symbol""",
            normalized,
        ).fetchall()
    return {"quotes": _rows(rows)}


def market_minutes_payload(symbol, limit=300):
    symbol = normalize_symbol(symbol)
    limit = max(1, min(int(limit), 2000))
    from .db import connect as _default_connect
    if connect is _default_connect:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled(need_market=True):
            rem_bars = on_demand_remote.fetch_symbol_minute_bars(symbol, limit=limit)
            if rem_bars:
                return {"symbol": symbol, "bars": rem_bars}
    with closing(connect()) as conn:
        rows = conn.execute(
            """SELECT * FROM (SELECT m.bar_time,m.interval_minutes,m.open,m.high,m.low,m.close,
                                      m.volume,m.amount,m.bar_kind,ds.code AS source,m.captured_at
                               FROM minute_bars m JOIN data_sources ds ON ds.id=m.source_id
                               WHERE m.asset_symbol=? AND m.interval_minutes=1 AND m.source_id=(
                                 SELECT source_id FROM minute_bars WHERE asset_symbol=? AND interval_minutes=1
                                 ORDER BY captured_at DESC LIMIT 1)
                               ORDER BY m.bar_time DESC LIMIT ?)
               ORDER BY bar_time""",
            (symbol, symbol, limit),
        ).fetchall()
    return {"symbol": symbol, "bars": _rows(rows)}


class PreEncodedJSON:
    """Pre-serialized UTF-8 + gzip JSON payload for zero-CPU hot endpoints."""

    __slots__ = ("data", "raw_bytes", "gzip_bytes")

    def __init__(self, data):
        import gzip as _gzip
        self.data = data
        self.raw_bytes = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.gzip_bytes = _gzip.compress(self.raw_bytes, compresslevel=4) if len(self.raw_bytes) >= 32768 else None


class Handler(BaseHTTPRequestHandler):
    server_version = "RoofTop/1"

    def setup(self):
        super().setup()
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, Authorization, X-Rooftop-Agent-App, X-Rooftop-Endpoint-Kind, Cache-Control",
        )
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, payload, status=HTTPStatus.OK, extra_headers=None):
        accept_enc = (self.headers.get("Accept-Encoding") or "").lower()
        wants_gzip = "gzip" in accept_enc
        gz_body = None
        if isinstance(payload, PreEncodedJSON) or hasattr(payload, "raw_bytes"):
            raw_body = payload.raw_bytes
            gz_attr = getattr(payload, "gzip_bytes", None)
            if wants_gzip and gz_attr is not None:
                gz_body = gz_attr
        else:
            raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if wants_gzip and len(raw_body) >= 32768:
                import gzip as _gzip
                gz_body = _gzip.compress(raw_body, compresslevel=4)
        body = gz_body if gz_body is not None else raw_body
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if gz_body is not None:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        if isinstance(extra_headers, dict):
            for hk, hv in extra_headers.items():
                if hk and hv is not None:
                    self.send_header(str(hk), str(hv))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path):
        try:
            resolved = path.resolve(strict=True)
            in_allowed_root = False
            for root in _static_roots():
                try:
                    resolved.relative_to(root)
                    in_allowed_root = True
                    break
                except ValueError:
                    continue
            if not in_allowed_root:
                raise ValueError("outside static roots")
        except (FileNotFoundError, ValueError, OSError):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = resolved.read_bytes()
        content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _extract_request_agent_app(self, parsed_query: str = "") -> str:
        from urllib.parse import parse_qs, unquote
        hdr = unquote(self.headers.get("X-Rooftop-Agent-App") or "").strip()
        if hdr:
            return hdr
        if parsed_query:
            q_val = (parse_qs(parsed_query).get("agent_app") or [""])[0].strip()
            if q_val:
                return q_val
        return ""

    def do_GET(self):
        from . import user_registration as _ur_ctx
        parsed = urlparse(self.path)
        with _ur_ctx.activate_request_agent_app(self._extract_request_agent_app(parsed.query)):
            self._handle_get(parsed)

    def _handle_get(self, parsed):
        if parsed.path == "/api/system/connection-config":
            from .connection_config_api import get_connection_status
            self._json(get_connection_status())
            return
        if parsed.path == "/api/system/client-update":
            from . import client_updater
            st = client_updater.get_status()
            if os.environ.get("ROOFTOP_ENDPOINT_KIND") == "agent_plugin":
                st["plugin_update"] = client_updater.get_plugin_update_status()
            self._json(st)
            return
        if parsed.path == "/api/system/plugin-update/status":
            from . import client_updater
            self._json(client_updater.get_plugin_update_status())
            return
        if parsed.path == "/api/ui-preferences":
            self._json({"ok": True, "lang": current_ui_lang()})
            return
        if parsed.path == "/api/auth/status":
            from urllib.parse import parse_qs
            from . import user_registration
            qs = parse_qs(parsed.query)
            force_verify = (qs.get("refresh") or ["0"])[0].strip().lower() in ("1", "true", "yes")
            st = dict(user_registration.get_status(force_verify=force_verify))
            st["ui_lang"] = current_ui_lang()
            self._json(st)
            return
        if parsed.path == "/api/account/profile":
            from . import user_registration
            self._json(user_registration.get_account_profile())
            return
        if parsed.path == "/api/account/support/tickets":
            from . import user_registration
            self._json(user_registration.get_support_tickets())
            return
        if parsed.path == "/api/api-usage/overview":
            from urllib.parse import parse_qs
            from . import api_usage
            qs = parse_qs(parsed.query)
            self._json(api_usage.get_overview(
                range_key=(qs.get("range") or ["7d"])[0],
                metric=(qs.get("metric") or ["cost"])[0],
                model_filter=(qs.get("model") or ["all"])[0],
            ))
            return
        if parsed.path == "/api/user-manual":
            from urllib.parse import parse_qs
            from . import user_manual
            qs = parse_qs(parsed.query)
            rel_path = (qs.get("path") or [""])[0].strip()
            if rel_path:
                try:
                    self._json({"relative_path": rel_path, "content": user_manual.read_manual_file(rel_path)})
                except Exception as exc:
                    self._json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            else:
                self._json(user_manual.manifest_payload())
            return
        if parsed.path == "/api/api-usage/export":
            from urllib.parse import parse_qs
            from . import api_usage
            qs = parse_qs(parsed.query)
            rk = (qs.get("range") or ["7d"])[0]
            mf = (qs.get("model") or ["all"])[0]
            csv_body = api_usage.export_csv(range_key=rk, model_filter=mf).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="api-usage-{rk}.csv"')
            self.send_header("Content-Length", str(len(csv_body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(csv_body)
            return
        if parsed.path == "/api/account-sync":
            from . import account_cloud_sync
            self._json({"ok": True, **account_cloud_sync.status()})
            return
        if parsed.path == "/api/event-forecast/cache":
            from urllib.parse import parse_qs
            from . import event_forecast_cache
            qs = parse_qs(parsed.query)
            gid_q = (qs.get("graph_id") or [""])[0].strip() or None
            rid_q = (qs.get("run_id") or qs.get("simulation_id") or [""])[0].strip() or None
            try:
                if gid_q or rid_q:
                    self._json(event_forecast_cache.cache_get(graph_id=gid_q, run_id=rid_q))
                else:
                    self._json(event_forecast_cache.cache_list())
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if parsed.path in (
            "/api/filings/list",
            "/api/filings/summary",
            "/api/filings/metrics",
            "/api/filings/section",
            "/api/filings/search",
            "/api/research/search",
            "/api/research/read",
            "/api/series/search",
            "/api/series/get",
            "/api/consensus/timeline",
            "/api/quota/status",
        ):
            from urllib.parse import parse_qs
            from . import filings_research_cli
            payload_out, http_status, extra_headers = filings_research_cli.dispatch_http_query(
                parsed.path,
                parse_qs(parsed.query),
            )
            self._json(payload_out, status=http_status, extra_headers=extra_headers)
            return
        if parsed.path == "/api/desktop/activate":
            hook = globals().get("_DESKTOP_ACTIVATE_HOOK")
            if callable(hook):
                try:
                    hook()
                except Exception:
                    pass
                self._json({"ok": True, "activated": True})
            else:
                self._json({"ok": False, "activated": False}, HTTPStatus.SERVICE_UNAVAILABLE)
            return
        if parsed.path.startswith("/api/") or parsed.path == "/workbench" or parsed.path.startswith("/workbench/"):
            if get_kernel().dispatch_get(self):
                return
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        if parsed.path == "/" or parsed.path == "/index.html":
            self._file(_resolve_static_file("index.html"))
            return
        self._file(_resolve_static_file(parsed.path.lstrip("/")))

    def do_POST(self):
        from . import user_registration as _ur_ctx
        parsed_req = urlparse(self.path)
        with _ur_ctx.activate_request_agent_app(self._extract_request_agent_app(parsed_req.query)):
            self._handle_post()

    def _handle_post(self):
        # A web page from another origin must not spend the local LLM budget or
        # mutate research records. CLI callers without Origin remain supported.
        origin = self.headers.get("Origin")
        valid_loopback_origin = False
        if origin:
            try:
                parsed_origin = urlparse(origin)
                allowed = (
                    parsed_origin.scheme == "http"
                    and parsed_origin.netloc == self.headers.get("Host")
                    and parsed_origin.hostname in ("127.0.0.1", "localhost", "::1")
                    and parsed_origin.port == self.server.server_port
                    and not parsed_origin.path
                    and not parsed_origin.params
                    and not parsed_origin.query
                    and not parsed_origin.fragment
                    and parsed_origin.username is None
                    and parsed_origin.password is None
                )
            except ValueError:
                allowed = False
            if not allowed:
                self._json({"error": "Cross-origin writes are not allowed"}, HTTPStatus.FORBIDDEN)
                return
            valid_loopback_origin = True
        if not valid_loopback_origin and self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            self._json({"error": "Cross-origin writes are not allowed"}, HTTPStatus.FORBIDDEN)
            return
        req_path = urlparse(self.path).path
        if req_path == "/api/ui-preferences":
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=64_000)
                self._json(save_ui_preferences(payload))
            except Exception as exc:
                self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path == "/api/system/connection-config":
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=256_000)
                from .connection_config_api import import_connection_config
                self._json(import_connection_config(payload))
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path in (
            "/api/auth/register",
            "/api/auth/login",
            "/api/auth/tutorial-complete",
            "/api/auth/reconnect-tunnel",
        ):
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=256_000)
                from . import user_registration
                if req_path == "/api/auth/register":
                    self._json(user_registration.register_or_login(payload, mode="register"))
                elif req_path == "/api/auth/login":
                    self._json(user_registration.register_or_login(payload, mode="login"))
                elif req_path == "/api/auth/tutorial-complete":
                    skipped = bool(payload.get("skipped", False)) if isinstance(payload, dict) else False
                    self._json(user_registration.complete_tutorial(skipped=skipped))
                else:
                    user_registration.ensure_builtin_tunnel()
                    st = dict(user_registration.get_status())
                    st["ui_lang"] = current_ui_lang()
                    self._json(st)
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path in (
            "/api/account/profile",
            "/api/account/support/message",
            "/api/account/membership/pay",
        ):
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=256_000)
                from . import user_registration
                if req_path == "/api/account/profile":
                    self._json(user_registration.update_account_profile(payload))
                elif req_path == "/api/account/membership/pay":
                    months = payload.get("months", 1) if isinstance(payload, dict) else 1
                    self._json(user_registration.pay_membership(months=months))
                else:
                    self._json(user_registration.post_support_message(payload))
            except Exception as exc:
                self._json({"ok": False, "error": str(exc), "message": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path == "/api/system/graceful-restart":
            try:
                _ = read_http_json_dict(self.headers, self.rfile, max_len=64_000)
            except Exception:
                pass
            res = trigger_graceful_restart(delay_seconds=0.4)
            self._json(res)
            return
        if req_path in (
            "/api/system/plugin-update/check",
            "/api/system/plugin-update/upgrade",
        ):
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=128_000)
                if not isinstance(payload, dict):
                    payload = {}
                from . import client_updater
                client_updater.register_graceful_restart_hook(trigger_graceful_restart)
                if req_path == "/api/system/plugin-update/check":
                    force = bool(payload.get("force", True))
                    self._json(client_updater.check_plugin_update(force=force))
                else:
                    restart_sidecar = bool(payload.get("restart_sidecar", True))
                    only_hosts = str(payload.get("only_hosts") or payload.get("only") or "").strip()
                    self._json(
                        client_updater.start_plugin_upgrade(
                            restart_sidecar=restart_sidecar,
                            only_hosts=only_hosts,
                        )
                    )
            except Exception as exc:
                self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path in (
            "/api/system/client-update/check",
            "/api/system/client-update/upgrade",
            "/api/system/client-update/settings",
        ):
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=256_000)
                from . import client_updater
                if req_path == "/api/system/client-update/check":
                    auto_start = bool(payload.get("auto_start_upgrade", True)) if isinstance(payload, dict) else True
                    res = client_updater.check_for_updates(auto_start_upgrade=auto_start)
                    if os.environ.get("ROOFTOP_ENDPOINT_KIND") == "agent_plugin":
                        res["plugin_update"] = client_updater.check_plugin_update(force=True)
                    self._json(res)
                elif req_path == "/api/system/client-update/upgrade":
                    res = client_updater.start_upgrade()
                    if os.environ.get("ROOFTOP_ENDPOINT_KIND") == "agent_plugin":
                        client_updater.register_graceful_restart_hook(trigger_graceful_restart)
                        res["plugin_update"] = client_updater.start_plugin_upgrade(restart_sidecar=True)
                    self._json(res)
                else:
                    self._json(client_updater.save_settings(payload if isinstance(payload, dict) else {}))
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path == "/api/account-sync":
            try:
                from . import account_cloud_sync
                self._json(account_cloud_sync.sync_account_state(force=True))
            except Exception as exc:
                self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if req_path in ("/api/event-forecast/cache/update", "/api/event-forecast/cache/reset"):
            try:
                payload = read_http_json_dict(self.headers, self.rfile, max_len=2_000_000)
                from . import event_forecast_cache
                if req_path == "/api/event-forecast/cache/update":
                    self._json({"ok": True, **event_forecast_cache.cache_update(payload)})
                else:
                    self._json({"ok": True, **event_forecast_cache.cache_reset(payload)})
            except Exception as exc:
                self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if (
            os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
            and req_path not in (
                "/api/ui-preferences",
                "/api/skills/visualize",
                "/api/tutorial",
                "/api/tools/quant-lab",
                "/api/tools/event-forecast",
                "/api/tools/finance-library",
            )
        ):
            from . import user_registration
            rec = user_registration._load_registration_record()
            u_rec = rec.get("user") if isinstance(rec.get("user"), dict) else {}
            if rec.get("registered") and u_rec.get("data_push_allowed") is False:
                self._json(
                    {
                        "ok": False,
                        "error": "MEMBERSHIP_SERVICE_STOPPED",
                        "payment_required": True,
                        "message": "当前账号待开通或续费正式会员（¥20/月），激活后即可立即恢复全部数据服务。",
                    },
                    HTTPStatus.PAYMENT_REQUIRED,
                )
                return
        get_kernel().dispatch_post(self)


class LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    from . import platform_adapter as _pa
    allow_reuse_address = _pa.server_allow_reuse_address()

    def server_bind(self):
        # Windows SO_REUSEADDR can let two app versions listen on the same port
        # and is mutually exclusive with SO_EXCLUSIVEADDRUSE.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            os.set_handle_inheritable(self.socket.fileno(), False)
        except Exception:
            pass
        if self.server_address and self.server_address[0] in ("127.0.0.1", "::1", "localhost"):
            import socketserver
            socketserver.TCPServer.server_bind(self)
            host, port = self.server_address[:2]
            self.server_name = str(host)
            self.server_port = int(port)
            return
        super().server_bind()


def _ensure_startup_tunnel() -> None:
    from . import data_backend_client, user_registration
    try:
        settings = data_backend_client.config()
    except Exception:
        settings = {}
    et_cfg = settings.get("easytier") if isinstance(settings, dict) else None
    if not (isinstance(et_cfg, dict) and et_cfg.get("enabled")):
        et_cfg = dict(user_registration.DEFAULT_EASYTIER_CONFIG)
    from . import easytier_client
    try:
        st = easytier_client.ensure_client_tunnel(et_cfg)
        print(f"[easytier] client P2P tunnel ready on 127.0.0.1:{st.get('local_forward_port')} (started={st.get('started')})")
    except Exception as exc:
        print(f"[easytier] warning: failed to pre-start P2P tunnel: {exc}")


_DESKTOP_ACTIVATE_HOOK = None
_ACTIVE_HTTP_SERVER = None


def register_desktop_activate_hook(hook):
    global _DESKTOP_ACTIVATE_HOOK
    _DESKTOP_ACTIVATE_HOOK = hook


def _spawn_detached_replacement_sidecar(host: str, port: int) -> bool:
    """Spawn a clean, detached, windowless replacement `app.server` process after freeing `port`.

    Guarantees automatic recovery after OTA plugin updates across ALL 5 Agent Apps
    (DSH, Antigravity, Codex, WorkBuddy, Hermes) as well as standalone browser tabs.
    """
    import subprocess
    import sys as _sys

    # Prefer the updated shared packaged runtime if running from `~/.rooftop-lab/runtime` or if present
    cur_root = Path(__file__).resolve().parents[1]
    shared_rt = Path.home() / ".rooftop-lab" / "runtime"
    use_root = shared_rt if (shared_rt / "app" / "server.py").is_file() and (
        ".rooftop-lab" in cur_root.as_posix().lower() or not (cur_root / "app" / "server.py").is_file()
    ) else cur_root

    py_exe = Path(_sys.executable)
    if _sys.platform == "win32":
        # Prefer windowless pythonw.exe in shared venv or alongside current interpreter
        candidates = [
            Path.home() / ".rooftop-lab" / "venv" / "Scripts" / "pythonw.exe",
            py_exe.with_name("pythonw.exe"),
            Path.home() / ".rooftop-lab" / "venv" / "Scripts" / "python.exe",
            py_exe,
        ]
        chosen_py = next((str(c) for c in candidates if c.is_file()), str(py_exe))
    else:
        candidates = [
            Path.home() / ".rooftop-lab" / "venv" / "bin" / "python3",
            py_exe,
        ]
        chosen_py = next((str(c) for c in candidates if c.is_file()), str(py_exe))

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["ROOFTOP_LAB_HOST"] = host
    env["ROOFTOP_LAB_PORT"] = str(port)
    existing_pp = env.get("PYTHONPATH", "").strip()
    env["PYTHONPATH"] = f"{use_root}{os.pathsep}{existing_pp}" if existing_pp else str(use_root)

    cmd = [chosen_py, "-m", "app.server", "--host", host, "--port", str(port)]
    popen_kwargs: dict = {
        "cwd": str(use_root),
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if _sys.platform == "win32":
        flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        popen_kwargs["creationflags"] = flags
    else:
        popen_kwargs["start_new_session"] = True
    try:
        subprocess.Popen(cmd, **popen_kwargs)
        return True
    except Exception:
        return False


def trigger_graceful_restart(delay_seconds: float = 0.4) -> dict:
    """Gracefully shut down the local HTTP sidecar and self-respawn a fresh detached instance
    so ALL 5 Agent Apps (DSH, Antigravity, Codex, WorkBuddy, Hermes) recover seamlessly with zero ECONNREFUSED.

    Strictly guarded in unit tests (`ROOFTOP_HTTP_TEST_ISOLATED == "1"` or `"unittest" in sys.modules`)
    so test runners are never terminated.
    """
    import sys as _sys

    is_test_env = os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" or "unittest" in _sys.modules
    if is_test_env:
        return {"ok": True, "restarting": True, "test_guarded": True}

    srv = _ACTIVE_HTTP_SERVER
    bind_host = "127.0.0.1"
    bind_port = 18765
    if srv is not None:
        try:
            addr = srv.server_address
            if isinstance(addr, tuple) and len(addr) >= 2:
                bind_host = str(addr[0] or "127.0.0.1")
                bind_port = int(addr[1] or 18765)
        except Exception:
            pass
    else:
        raw_p = os.environ.get("ROOFTOP_LAB_PORT", "").strip()
        if raw_p.isdigit():
            bind_port = int(raw_p)

    is_headless_sidecar = (
        os.environ.get("ROOFTOP_ENDPOINT_KIND") == "agent_plugin"
        or os.environ.get("ARGUS_DESKTOP_RUNTIME") == "1"
    )

    def _delayed_shutdown():
        time.sleep(max(0.05, float(delay_seconds)))
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if is_headless_sidecar:
            time.sleep(0.25)
            _spawn_detached_replacement_sidecar(bind_host, bind_port)
            time.sleep(0.35)
            os._exit(0)

    threading.Thread(target=_delayed_shutdown, name="rooftop-graceful-restart", daemon=True).start()
    return {"ok": True, "restarting": True, "port": bind_port}


def run(host=None, port=None):
    global _ACTIVE_HTTP_SERVER
    if host is None:
        host = os.environ.get("ROOFTOP_LAB_HOST", "").strip() or "127.0.0.1"
    if port is None:
        raw_port = (
            os.environ.get("ROOFTOP_LAB_PORT", "").strip()
            or os.environ.get("ROOFTOP_CLIENT_PORT", "").strip()
        )
        port = int(raw_port) if raw_port.isdigit() else 8765
    port = int(port)
    # Establish the application identity before spawning any background workers.
    initialize()
    # Refuse a duplicate listener before creating background workers.
    server = LocalHTTPServer((host, port), Handler)
    _ACTIVE_HTTP_SERVER = server
    try:
        from . import client_updater
        client_updater.register_graceful_restart_hook(trigger_graceful_restart)
    except Exception:
        pass
    threading.Thread(
        target=_ensure_startup_tunnel,
        name="easytier-startup",
        daemon=True,
    ).start()
    kernel = get_kernel()
    kernel.start_all()
    print(f"RoofTop Lab sidecar running at http://{host}:{port}", flush=True)
    print("Analysis only. Order execution is intentionally disabled.", flush=True)
    import signal
    import threading as _threading

    prev_sigterm = None
    if hasattr(signal, "SIGTERM") and _threading.current_thread() is _threading.main_thread():
        def _handle_sigterm(_signum, _frame):
            _threading.Thread(target=server.shutdown, daemon=True).start()

        prev_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if _ACTIVE_HTTP_SERVER is server:
            _ACTIVE_HTTP_SERVER = None
        if prev_sigterm is not None:
            try:
                signal.signal(signal.SIGTERM, prev_sigterm)
            except Exception:
                pass
        kernel.stop_all()
        server.server_close()


def _parse_server_cli_args(argv=None):
    import argparse

    default_host = os.environ.get("ROOFTOP_LAB_HOST", "").strip() or "127.0.0.1"
    raw_port = (
        os.environ.get("ROOFTOP_LAB_PORT", "").strip()
        or os.environ.get("ROOFTOP_CLIENT_PORT", "").strip()
    )
    default_port = int(raw_port) if raw_port.isdigit() else 8765
    p = argparse.ArgumentParser(prog="rooftop-lab-server", description="RoofTop Lab Local HTTP Sidecar")
    p.add_argument("--host", default=default_host, help="Loopback bind host (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=default_port, help="Bind port (default: ROOFTOP_LAB_PORT or 8765)")
    return p.parse_args(argv)


if __name__ == "__main__":
    _args = _parse_server_cli_args()
    run(host=_args.host, port=_args.port)
