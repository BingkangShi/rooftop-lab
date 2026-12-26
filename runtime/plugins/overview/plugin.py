"""Overview sidebar plugin (`data-view="overview"`).

Implements 5-way intra-page concurrent ``dashboard_payload`` assembly via
``ctx.gather_subunits`` and offloads heavy multi-period K-line + chip
distribution computation to ``process_pool``.
"""

from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from http import HTTPStatus
import os
import threading
import time
from urllib.parse import unquote

from app.plugin_kernel import PluginContext, RequestContext

_CHART_CACHE_LOCK = threading.RLock()
_CHART_CACHE: "OrderedDict[tuple[str, str, str], tuple[float, object]]" = OrderedDict()
_CHART_CACHE_MAX_ENTRIES = 96
_CHART_INFLIGHT_LOCK = threading.Lock()
_CHART_INFLIGHT_LOCKS: "dict[tuple[str, str, str], threading.Lock]" = {}


def _chart_cache_ttl(period: str) -> float:
    return 4.0 if period in ("time", "5d", "1m", "5m", "15m", "30m", "60m", "120m") else 18.0


def _get_chart_key_lock(cache_key: tuple[str, str, str]) -> threading.Lock:
    with _CHART_INFLIGHT_LOCK:
        lk = _CHART_INFLIGHT_LOCKS.get(cache_key)
        if lk is None:
            lk = threading.Lock()
            _CHART_INFLIGHT_LOCKS[cache_key] = lk
            if len(_CHART_INFLIGHT_LOCKS) > 256:
                for k in list(_CHART_INFLIGHT_LOCKS.keys())[:64]:
                    if not _CHART_INFLIGHT_LOCKS[k].locked():
                        _CHART_INFLIGHT_LOCKS.pop(k, None)
        return lk


def invalidate_chart_cache() -> None:
    with _CHART_CACHE_LOCK:
        _CHART_CACHE.clear()

_DASHBOARD_SWR_LOCK = threading.RLock()
_DASHBOARD_SWR_TTL_SECONDS = 3.0
_DASHBOARD_SWR_STALE_LIMIT_SECONDS = 30.0
_DASHBOARD_SWR_STATE: dict = {
    "key": None,
    "ts": 0.0,
    "encoded": None,
    "inflight": False,
}


def invalidate_dashboard_cache() -> None:
    with _DASHBOARD_SWR_LOCK:
        _DASHBOARD_SWR_STATE["ts"] = 0.0
        _DASHBOARD_SWR_STATE["encoded"] = None
    invalidate_chart_cache()


def _slim_dashboard_strategy_lab(lab):
    """Strip bulky equity curve arrays from `/api/dashboard`'s embedded `strategy_lab`
    while keeping summary metrics, config, universe, and recent run statuses intact.
    """
    if not isinstance(lab, dict):
        return lab
    out = dict(lab)
    strategies = lab.get("strategies")
    if isinstance(strategies, list):
        slim_strats = []
        for item in strategies:
            if not isinstance(item, dict):
                slim_strats.append(item)
                continue
            s = dict(item)
            s.pop("latest_equity_json", None)
            s.pop("equity_json", None)
            s["latest_curve"] = None
            slim_strats.append(s)
        out["strategies"] = slim_strats
    factors = lab.get("factors")
    if isinstance(factors, list):
        slim_factors = []
        for item in factors:
            if not isinstance(item, dict):
                slim_factors.append(item)
                continue
            f = dict(item)
            f["equity_curve"] = None
            if isinstance(f.get("latest_metrics"), dict) and "equity_curve" in f["latest_metrics"]:
                lm = dict(f["latest_metrics"])
                lm.pop("equity_curve", None)
                f["latest_metrics"] = lm
            slim_factors.append(f)
        out["factors"] = slim_factors
    backtests = lab.get("backtests")
    if isinstance(backtests, list):
        slim_bts = []
        for item in backtests:
            if not isinstance(item, dict):
                slim_bts.append(item)
                continue
            b = dict(item)
            b.pop("equity_json", None)
            b["equity"] = None
            slim_bts.append(b)
        out["backtests"] = slim_bts
    return out


def _rows(rows):
    return [dict(row) for row in rows]


def build_parallel_dashboard(ctx: PluginContext) -> dict:
    from app import data_sync, on_demand_remote, server
    from app.alerts import smtp_status
    from app.analytics import policy_catalog
    from app.data_sources.intelligence import source_access_status
    from app.models import route_status
    from app.overview_market import payload as overview_payload
    from app.portfolio_valuation import portfolio_payload
    from app.research import strategy_lab_payload

    def _query_market_tape():
        on_demand_remote.refresh_live_quotes_async(ttl_seconds=4.0)
        try:
            from app import account_cloud_sync
            account_cloud_sync.trigger_account_sync_async(ttl_seconds=15.0)
        except Exception:
            pass
        with closing(server.connect()) as conn:
            latest_real = conn.execute("SELECT MAX(trade_date) FROM prices WHERE is_demo=0").fetchone()[0]
            overview = overview_payload(conn)
            latest_quote_at = conn.execute("SELECT MAX(observed_at) FROM quote_snapshots").fetchone()[0]
        sync_config = data_sync.settings()
        return latest_real, overview, latest_quote_at, sync_config

    def _query_portfolio():
        with closing(server.connect()) as conn:
            portfolio = portfolio_payload(conn)
        return portfolio, policy_catalog()

    def _query_analysis_assets():
        live_remote = on_demand_remote.is_live_remote_enabled(need_market=True)
        with closing(server.connect()) as conn:
            base_rows = _rows(
                conn.execute(
                    """SELECT a.symbol,a.name,a.market,a.asset_type FROM assets a
                       WHERE EXISTS(SELECT 1 FROM market_daily_bars b WHERE b.asset_symbol=a.symbol)
                          OR EXISTS(SELECT 1 FROM quote_snapshots q WHERE q.asset_symbol=a.symbol)
                       ORDER BY a.symbol"""
                ).fetchall()
            )
            if not live_remote:
                return base_rows
            seen = {r["symbol"] for r in base_rows}
            try:
                import json as _json
                pool_rows = conn.execute("SELECT item_json FROM research_pool ORDER BY rowid").fetchall()
                for pr in pool_rows:
                    item = _json.loads(pr[0])
                    kind = str(item.get("asset_type") or "").upper()
                    lsym = str(item.get("local_symbol") or item.get("symbol") or "").strip()
                    if not lsym or lsym in seen or kind not in ("EQUITY", "ETF", "INDEX", "CRYPTO"):
                        continue
                    seen.add(lsym)
                    base_rows.append(
                        {
                            "symbol": lsym,
                            "name": str(item.get("name") or lsym),
                            "market": str(item.get("market") or ("HK" if lsym.startswith("HKI.") else ("US" if lsym.startswith(("US.", "USI.")) else ("CRYPTO" if kind == "CRYPTO" else "CN")))),
                            "asset_type": kind,
                        }
                    )
            except Exception:
                pass
            return base_rows

    def _query_strategy_and_graphs():
        with closing(server.connect()) as conn:
            graph_summary = dict(
                conn.execute(
                    """SELECT (SELECT COUNT(*) FROM event_graphs) AS graphs,
                              (SELECT COUNT(*) FROM graph_nodes) AS nodes,
                              (SELECT COUNT(*) FROM graph_edges) AS edges"""
                ).fetchone()
            )
            local_graph_rows = [dict(r) for r in conn.execute("SELECT id, graph_key FROM event_graphs").fetchall()]
        if on_demand_remote.is_live_remote_enabled():
            rem_list = on_demand_remote.list_remote_event_graphs(non_blocking=True)
            rem_g = on_demand_remote.remote_event_graph_summary(non_blocking=True)
            if rem_list:
                rem_keys = {g.get("graph_key") for g in rem_list if g.get("graph_key")}
                synthetic_keys = {
                    "ai-open-source-valuation",
                    "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
                    "bank-etf-512800-macro-liquidity-independent-forecast-20261027",
                }
                extra_local_ids = [
                    int(r["id"])
                    for r in local_graph_rows
                    if r.get("graph_key") not in rem_keys and r.get("graph_key") not in synthetic_keys
                ]
                extra_nodes = 0
                extra_edges = 0
                if extra_local_ids:
                    ph = ",".join("?" for _ in extra_local_ids)
                    with closing(server.connect()) as conn:
                        extra_nodes = int(conn.execute(f"SELECT COUNT(*) FROM graph_nodes WHERE graph_id IN ({ph})", extra_local_ids).fetchone()[0])
                        extra_edges = int(conn.execute(f"SELECT COUNT(*) FROM graph_edges WHERE graph_id IN ({ph})", extra_local_ids).fetchone()[0])
                graph_summary["graphs"] = int(rem_g.get("graphs") or len(rem_list)) + len(extra_local_ids)
                graph_summary["nodes"] = int(rem_g.get("nodes") or 0) + extra_nodes
                graph_summary["edges"] = int(rem_g.get("edges") or 0) + extra_edges
        return graph_summary, strategy_lab_payload(non_blocking=True)

    def _query_source_telemetry():
        with closing(server.connect()) as conn:
            hypotheses = _rows(conn.execute("SELECT * FROM hypotheses ORDER BY id").fetchall())
            evidence = _rows(
                conn.execute(
                    """SELECT e.*,s.name AS source_name,s.url,s.reliability,s.verification_status
                       FROM evidence e LEFT JOIN sources s ON s.id=e.source_id ORDER BY e.id DESC LIMIT 8"""
                ).fetchall()
            )
            source_health = _rows(
                conn.execute(
                    """SELECT code,name,source_kind,access_mode,priority,enabled,health_status,
                              last_success_at,last_error_at,last_error,homepage,license_note
                       FROM data_sources ORDER BY priority"""
                ).fetchall()
            )
        return (
            hypotheses,
            evidence,
            source_health,
            source_access_status(),
            route_status(),
            smtp_status(),
        )

    parts = ctx.gather_subunits(
        {
            "tape": ("market_tape", _query_market_tape),
            "portfolio": ("portfolio_valuation", _query_portfolio),
            "assets": ("kline_chip", _query_analysis_assets),
            "strategy": ("strategy_return", _query_strategy_and_graphs),
            "telemetry": ("source_telemetry", _query_source_telemetry),
        }
    )

    latest_real, overview, latest_quote_at, sync_config = parts["tape"]
    portfolio, risk_policies = parts["portfolio"]
    analysis_assets = parts["assets"]
    graph_summary, strategy_lab = parts["strategy"]
    hypotheses, evidence, source_health, intel_sources, model_routes, email = parts["telemetry"]
    remote_live = on_demand_remote.is_live_remote_enabled(need_market=True)
    remote_warning, remote_offline = on_demand_remote.remote_live_status_warning() if remote_live else (None, False)
    live_enabled = remote_live or (sync_config["network_enabled"] and sync_config["realtime_enabled"])

    return {
        "meta": {
            "api_version": 2,
            "overview_version": 1,
            "poll_seconds": sync_config["poll_seconds"],
            "as_of": latest_quote_at or latest_real or "2026-08-11",
            "mode": "WATCHLIST_POLLING" if live_enabled else "LOCAL_CACHE_PAUSED",
            "remote_offline": remote_offline,
            "warning": (
                remote_warning
                if remote_live and remote_warning
                else (
                    f"开市期间每 {sync_config['poll_seconds']} 秒更新；休市暂停，开市自动恢复。"
                    if live_enabled
                    else "自动更新已关闭，当前显示本地数据。开启位置：设置 → 数据更新。"
                )
            ),
            "fact_opinion_rule": "所有结论必须标记为事实、观点或待验证假设。",
        },
        "portfolio": portfolio,
        **overview,
        "analysis_assets": analysis_assets,
        "hypotheses": hypotheses,
        "evidence": evidence,
        "risk_policies": risk_policies,
        "strategy_lab": _slim_dashboard_strategy_lab(strategy_lab),
        "intelligence_sources": intel_sources,
        "source_health": source_health,
        "event_graph": graph_summary,
        "model_routes": model_routes,
        "email": email,
        "agents": [
            {"name": "信源审计 Agent", "status": "规则引擎可用", "role": "来源评级、交叉验证、引用完整性"},
            {"name": "市场情绪 Agent", "status": "等待免费公开信源适配器", "role": "多渠道情绪、拥挤度与反向研究信号"},
            {"name": "基本面研究 Agent", "status": "等待模型路由", "role": "事实抽取、产业链与估值研究"},
            {"name": "风险纪律 Agent", "status": "本地模型可用", "role": "止盈止损、波动、回撤与仓位约束"},
        ],
    }


def register(ctx: PluginContext) -> None:
    def _market_cache_daemon() -> None:
        from app import data_backend_client, on_demand_remote, server
        if data_backend_client.enabled():
            try:
                on_demand_remote.refresh_live_quotes_throttled(ttl_seconds=1.0)
            except Exception:
                pass
        try:
            server.dashboard_payload()
        except Exception:
            pass
        if data_backend_client.enabled():
            from app.remote_market import refresh_market_cache
            try:
                on_demand_remote.ensure_market_basics_hydrated()
                refresh_market_cache()
                on_demand_remote.warm_factor_universe_async()
            except Exception:
                pass

    ctx.register_daemon("overview-market-cache-init", _market_cache_daemon)

    def _refresh_dashboard_swr_async(cache_key) -> None:
        if getattr(threading.Thread, "__module__", "") != "threading":
            return
        with _DASHBOARD_SWR_LOCK:
            if _DASHBOARD_SWR_STATE["inflight"]:
                return
            _DASHBOARD_SWR_STATE["inflight"] = True

        def _bg() -> None:
            try:
                from app import server
                fresh = server.dashboard_payload()
                encoded = server.PreEncodedJSON(fresh)
                with _DASHBOARD_SWR_LOCK:
                    _DASHBOARD_SWR_STATE["key"] = cache_key
                    _DASHBOARD_SWR_STATE["ts"] = time.monotonic()
                    _DASHBOARD_SWR_STATE["encoded"] = encoded
            except Exception:
                pass
            finally:
                with _DASHBOARD_SWR_LOCK:
                    _DASHBOARD_SWR_STATE["inflight"] = False

        threading.Thread(target=_bg, name="overview-dashboard-swr", daemon=True).start()

    def get_dashboard(_req: RequestContext):
        from app import server
        from app.db import connect as _default_connect
        if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" or server.connect is not _default_connect:
            return server.dashboard_payload()
        cache_key = str(server.DATA_LAKE)
        now_m = time.monotonic()
        need_swr_refresh = False
        with _DASHBOARD_SWR_LOCK:
            enc = _DASHBOARD_SWR_STATE["encoded"]
            if enc is not None and _DASHBOARD_SWR_STATE["key"] == cache_key:
                age = now_m - float(_DASHBOARD_SWR_STATE["ts"] or 0.0)
                if age < _DASHBOARD_SWR_TTL_SECONDS:
                    return enc
                if age < _DASHBOARD_SWR_STALE_LIMIT_SECONDS:
                    need_swr_refresh = True
        if need_swr_refresh:
            _refresh_dashboard_swr_async(cache_key)
            return enc
        data = server.dashboard_payload()
        encoded = server.PreEncodedJSON(data)
        with _DASHBOARD_SWR_LOCK:
            _DASHBOARD_SWR_STATE["key"] = cache_key
            _DASHBOARD_SWR_STATE["ts"] = time.monotonic()
            _DASHBOARD_SWR_STATE["encoded"] = encoded
        return encoded

    def get_market_overview(_req: RequestContext):
        from app import on_demand_remote, server
        from app.overview_market import payload
        on_demand_remote.refresh_live_quotes_async(ttl_seconds=4.0)
        with closing(server.connect()) as conn:
            res = payload(conn)
        if on_demand_remote.is_live_remote_enabled(need_market=True):
            warn_text, is_offline = on_demand_remote.remote_live_status_warning()
            if warn_text:
                res["status_warning"] = warn_text
                res["remote_offline"] = is_offline
        return res

    def get_portfolio(_req: RequestContext):
        from app import server
        from app.portfolio_valuation import portfolio_payload
        with closing(server.connect()) as conn:
            return {"portfolio": portfolio_payload(conn)}

    def get_market_quotes(req: RequestContext):
        from app import server
        symbols = req.q_str("symbols", ",").split(",")
        return server.market_quotes_payload([item for item in symbols if item])

    def get_market_minutes(req: RequestContext):
        from app import server
        assert req.match is not None
        limit = req.q_str("limit", "300")
        return server.market_minutes_payload(unquote(req.match.group(1)), limit)

    def get_asset_chart(req: RequestContext):
        from app import server
        from app.db import connect as _default_connect
        assert req.match is not None
        symbol = unquote(req.match.group(1))
        period = req.q_str("period", "1d")
        # Execute directly on overview's dedicated `kline_chip` thread pool so
        # in-process remote OHLC/quote caches and single-flight locks stay shared
        # without spawn-process IPC latency or cross-page pool contention.
        use_cache = (
            os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
            and server.connect is _default_connect
        )
        if not use_cache:
            return server.chart_payload(symbol, period)

        cache_key = (str(server.DATA_LAKE), symbol, period)
        ttl = _chart_cache_ttl(period)
        now_m = time.monotonic()
        with _CHART_CACHE_LOCK:
            hit = _CHART_CACHE.get(cache_key)
            if hit is not None and (now_m - hit[0]) < ttl:
                _CHART_CACHE.move_to_end(cache_key)
                return hit[1]

        key_lock = _get_chart_key_lock(cache_key)
        with key_lock:
            now_m = time.monotonic()
            with _CHART_CACHE_LOCK:
                hit = _CHART_CACHE.get(cache_key)
                if hit is not None and (now_m - hit[0]) < ttl:
                    _CHART_CACHE.move_to_end(cache_key)
                    return hit[1]
            payload = server.chart_payload(symbol, period)
            if payload is None:
                return None
            encoded = server.PreEncodedJSON(payload)
            with _CHART_CACHE_LOCK:
                _CHART_CACHE[cache_key] = (time.monotonic(), encoded)
                _CHART_CACHE.move_to_end(cache_key)
                while len(_CHART_CACHE) > _CHART_CACHE_MAX_ENTRIES:
                    _CHART_CACHE.popitem(last=False)
            return encoded

    def get_overview_strategies(_req: RequestContext):
        from app.overview_strategies import payload
        return payload()

    def get_overview_strategy_chart(req: RequestContext):
        from app.overview_strategies import chart_payload as strategy_chart_payload
        return strategy_chart_payload(
            req.q_str("account", ""),
            req.q_str("symbol", ""),
            req.q_str("period", "1d"),
        )

    def post_watch_strategy(req: RequestContext):
        from app.overview_strategies import add_or_update_watch_strategy
        out = add_or_update_watch_strategy(req.payload)
        invalidate_dashboard_cache()
        return out

    def post_archive_strategy(req: RequestContext):
        from app.overview_strategies import archive_watch_strategy
        out = archive_watch_strategy(req.payload)
        invalidate_dashboard_cache()
        return out

    def post_evaluate_watch_strategy(req: RequestContext):
        from app.overview_strategies import evaluate_watch_strategies_and_notify, payload
        body = req.payload or {}
        sid = str(body.get("strategy_id") or "").strip() or None
        force = bool(body.get("force", True))
        eval_res = evaluate_watch_strategies_and_notify(strategy_id=sid, force=force)
        invalidate_dashboard_cache()
        out = payload()
        out["watch_eval"] = eval_res
        return out

    def post_risk_evaluate(req: RequestContext):
        from app import server
        return server.portfolio_risk_payload(str(req.payload.get("symbol", "")))

    def post_portfolio_upsert(req: RequestContext):
        from app import server
        from app.portfolio_valuation import upsert_manual_position
        with closing(server.connect()) as conn:
            res = upsert_manual_position(conn, req.payload or {})
        invalidate_dashboard_cache()
        return res

    def post_portfolio_delete(req: RequestContext):
        from app import server
        from app.portfolio_valuation import delete_manual_position
        with closing(server.connect()) as conn:
            res = delete_manual_position(conn, req.payload or {})
        invalidate_dashboard_cache()
        return res

    def get_market_watch(req: RequestContext):
        from app.superagent_skills import market_watch_snapshot
        raw_syms = req.q_str("symbols", "")
        syms = [s.strip() for s in raw_syms.split(",") if s.strip()] if raw_syms else None
        cat = req.query.get("category", [None])[0]
        inc_rank = req.q_bool("rankings", False) or req.q_bool("include_rankings", False)
        thr = float(req.q_str("threshold_pct", "") or req.q_str("threshold", "2.0"))
        return market_watch_snapshot(symbols=syms, category=cat, include_rankings=inc_rank, threshold_pct=thr)

    def post_market_watch(req: RequestContext):
        from app.superagent_skills import market_watch_snapshot
        return market_watch_snapshot(
            symbols=req.payload.get("symbols"),
            category=req.payload.get("category"),
            include_yields=bool(req.payload.get("include_yields", True)),
            include_portfolio=bool(req.payload.get("include_portfolio", True)),
            include_alerts=bool(req.payload.get("include_alerts", True)),
            include_rankings=bool(req.payload.get("include_rankings", False)),
            threshold_pct=float(req.payload.get("threshold_pct", 2.0)),
        )

    def get_kline_board_symbols(req: RequestContext):
        from app.kline_board import list_board_symbols
        category = req.q_str("category", "").strip() or None
        query = (req.q_str("query", "") or req.q_str("q", "")).strip() or None
        limit = int(req.q_str("limit", "200") or "200")
        return list_board_symbols(category=category, query=query, limit=limit)

    def get_kline_board(req: RequestContext):
        from app.kline_board import get_kline_board_payload
        symbol = (req.q_str("symbol", "") or req.q_str("asset", "") or "000001.SH").strip()
        period = req.q_str("period", "1d").strip() or "1d"
        bars = int(req.q_str("bars", "120") or "120")
        start_date = (req.q_str("start_date", "") or req.q_str("start", "")).strip() or None
        end_date = (req.q_str("end_date", "") or req.q_str("end", "")).strip() or None
        at_time = (req.q_str("at", "") or req.q_str("at_time", "")).strip() or None
        raw_at_idx = req.q_str("at_index", "").strip()
        at_index = int(raw_at_idx) if raw_at_idx != "" else None
        bins = int(req.q_str("bins", "96") or "96")
        include_series = req.q_bool("include_series", True)
        res = get_kline_board_payload(
            symbol=symbol,
            period=period,
            bars=bars,
            start_date=start_date,
            end_date=end_date,
            at_time=at_time,
            at_index=at_index,
            bins=bins,
            include_series=include_series,
        )
        if not res.get("ok"):
            return res, HTTPStatus.NOT_FOUND
        return res

    def post_kline_board_chip_profile(req: RequestContext):
        from app.kline_board import compute_chip_profile_request
        res = compute_chip_profile_request(req.payload or {})
        if not res.get("ok"):
            return res, HTTPStatus.NOT_FOUND
        return res

    ctx.get("/api/dashboard", get_dashboard, sub_unit="market_tape")
    ctx.get("/api/market/overview", get_market_overview, sub_unit="market_tape")
    ctx.get("/api/portfolio", get_portfolio, sub_unit="portfolio_valuation")
    ctx.get("/api/market/quotes", get_market_quotes, sub_unit="market_tape")
    ctx.get_regex(r"/api/market/minutes/([^/]+)", get_market_minutes, sub_unit="kline_chip")
    ctx.get_regex(
        r"/api/assets/([^/]+)/chart",
        get_asset_chart,
        sub_unit="kline_chip",
        status_on_none=HTTPStatus.NOT_FOUND,
    )
    ctx.get("/api/kline-board", get_kline_board, sub_unit="kline_chip")
    ctx.get("/api/kline-board/symbols", get_kline_board_symbols, sub_unit="kline_chip")
    ctx.post("/api/kline-board/chip-profile", post_kline_board_chip_profile, sub_unit="overview_actions")
    ctx.get("/api/overview/strategies", get_overview_strategies, sub_unit="strategy_return")
    ctx.get("/api/overview/strategy-chart", get_overview_strategy_chart, sub_unit="strategy_return")

    ctx.post("/api/overview/strategies/watch", post_watch_strategy, sub_unit="overview_actions")
    ctx.post("/api/overview/watch/start", post_watch_strategy, sub_unit="overview_actions")
    ctx.post("/api/overview/strategies/evaluate", post_evaluate_watch_strategy, sub_unit="overview_actions")
    ctx.post("/api/overview/strategies/archive", post_archive_strategy, sub_unit="overview_actions")
    ctx.post("/api/risk/evaluate", post_risk_evaluate, sub_unit="overview_actions")
    ctx.post("/api/portfolio/upsert", post_portfolio_upsert, sub_unit="overview_actions")
    ctx.post("/api/portfolio/delete", post_portfolio_delete, sub_unit="overview_actions")
    ctx.get("/api/market-watch", get_market_watch, sub_unit="market_tape")
    ctx.post("/api/market-watch", post_market_watch, sub_unit="overview_actions")
