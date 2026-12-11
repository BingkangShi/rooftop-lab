"""Overview sidebar plugin (`data-view="overview"`).

Implements 5-way intra-page concurrent ``dashboard_payload`` assembly via
``ctx.gather_subunits`` and offloads heavy multi-period K-line + chip
distribution computation to ``process_pool``.
"""

from __future__ import annotations

from contextlib import closing
from http import HTTPStatus
from urllib.parse import unquote

from app.plugin_kernel import PluginContext, RequestContext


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
        "strategy_lab": strategy_lab,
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

    def get_dashboard(_req: RequestContext):
        from app import server
        return server.dashboard_payload()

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
        assert req.match is not None
        symbol = unquote(req.match.group(1))
        period = req.q_str("period", "1d")
        payload = ctx.process_pool.run_or_fallback("asset_chart", server.chart_payload, symbol, period)
        if payload is None:
            return None
        return payload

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
        return add_or_update_watch_strategy(req.payload)

    def post_archive_strategy(req: RequestContext):
        from app.overview_strategies import archive_watch_strategy
        return archive_watch_strategy(req.payload)

    def post_evaluate_watch_strategy(req: RequestContext):
        from app.overview_strategies import evaluate_watch_strategies_and_notify, payload
        body = req.payload or {}
        sid = str(body.get("strategy_id") or "").strip() or None
        force = bool(body.get("force", True))
        eval_res = evaluate_watch_strategies_and_notify(strategy_id=sid, force=force)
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
            return upsert_manual_position(conn, req.payload or {})

    def post_portfolio_delete(req: RequestContext):
        from app import server
        from app.portfolio_valuation import delete_manual_position
        with closing(server.connect()) as conn:
            return delete_manual_position(conn, req.payload or {})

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
    ctx.get("/api/overview/strategies", get_overview_strategies, sub_unit="strategy_return")
    ctx.get("/api/overview/strategy-chart", get_overview_strategy_chart, sub_unit="strategy_return")

    ctx.post("/api/overview/strategies/watch", post_watch_strategy, sub_unit="strategy_return")
    ctx.post("/api/overview/strategies/evaluate", post_evaluate_watch_strategy, sub_unit="strategy_return")
    ctx.post("/api/overview/strategies/archive", post_archive_strategy, sub_unit="strategy_return")
    ctx.post("/api/risk/evaluate", post_risk_evaluate, sub_unit="portfolio_valuation")
    ctx.post("/api/portfolio/upsert", post_portfolio_upsert, sub_unit="portfolio_valuation")
    ctx.post("/api/portfolio/delete", post_portfolio_delete, sub_unit="portfolio_valuation")
    ctx.get("/api/market-watch", get_market_watch, sub_unit="market_tape")
    ctx.post("/api/market-watch", post_market_watch, sub_unit="market_tape")
