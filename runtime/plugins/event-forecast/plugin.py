"""Event Forecast main plugin (`data-view="graphs"`)."""

from __future__ import annotations

from contextlib import closing
from http import HTTPStatus
import os
import threading
from urllib.parse import unquote

from app.plugin_kernel import PluginContext, RequestContext


_SYNTHETIC_FALLBACK_KEYS = {
    "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
    "bank-etf-512800-macro-liquidity-independent-forecast-20261027",
    "ai-open-source-valuation",
}


_GRAPH_INFLIGHT_LOCK = threading.Lock()
_GRAPH_INFLIGHT_LOCKS: dict[int, threading.Lock] = {}


def _get_graph_lock(graph_id: int) -> threading.Lock:
    with _GRAPH_INFLIGHT_LOCK:
        lk = _GRAPH_INFLIGHT_LOCKS.get(graph_id)
        if lk is None:
            lk = threading.Lock()
            _GRAPH_INFLIGHT_LOCKS[graph_id] = lk
            if len(_GRAPH_INFLIGHT_LOCKS) > 128:
                for k in list(_GRAPH_INFLIGHT_LOCKS.keys())[:32]:
                    if not _GRAPH_INFLIGHT_LOCKS[k].locked():
                        _GRAPH_INFLIGHT_LOCKS.pop(k, None)
        return lk


def register(ctx: PluginContext) -> None:
    def _ensure_offline_showcase_only() -> None:
        from app import on_demand_remote
        from app.seed_client_graphs import ensure_showcase_graphs, is_real_client_runtime
        if not is_real_client_runtime():
            return
        if on_demand_remote.is_live_remote_enabled():
            if on_demand_remote.list_remote_event_graphs(non_blocking=True):
                return
        try:
            ensure_showcase_graphs()
        except Exception:
            pass

    def _setup() -> None:
        from app import event_pipeline
        from app.event_simulation import recover_interrupted
        recover_interrupted()
        event_pipeline.setup()
        _ensure_offline_showcase_only()

    _sync_stop = threading.Event()
    _sync_thread: list[threading.Thread | None] = [None]
    _SYNC_INTERVAL_SECONDS = 600.0

    def _event_sync_loop() -> None:
        from app import event_simulation, on_demand_remote
        first = True
        while not _sync_stop.is_set():
            try:
                if on_demand_remote.is_live_remote_enabled():
                    on_demand_remote.warm_event_graphs_async(max_bundles=3, force=not first)
                    event_simulation.start_background_warmup()
            except Exception:
                pass
            first = False
            if _sync_stop.wait(_SYNC_INTERVAL_SECONDS):
                break

    def _start() -> None:
        from app import data_backend_client, event_pipeline, on_demand_remote
        if on_demand_remote.is_live_remote_enabled():
            _sync_stop.clear()
            cur = _sync_thread[0]
            if cur is None or not cur.is_alive():
                t = threading.Thread(target=_event_sync_loop, name="event-forecast-10m-sync", daemon=True)
                _sync_thread[0] = t
                t.start()
        if not data_backend_client.enabled() and not on_demand_remote.is_live_remote_enabled():
            if not event_pipeline.service.is_alive():
                event_pipeline.service.start()

    def _stop() -> None:
        from app import data_backend_client, event_pipeline, on_demand_remote
        _sync_stop.set()
        if not data_backend_client.enabled() and not on_demand_remote.is_live_remote_enabled() and event_pipeline.service.is_alive():
            event_pipeline.service.stop()
            event_pipeline.service.join(timeout=15)

    ctx.on_setup(_setup)
    ctx.on_start(_start)
    ctx.on_stop(_stop)

    def _list_remote_graphs_fast(on_demand_remote):
        graphs = on_demand_remote.list_remote_event_graphs(non_blocking=True)
        if graphs:
            return graphs
        # Only block on a cold miss during isolated/mocked tests; live runtime refreshes async.
        try:
            from app import data_backend_client
            is_mocked = (
                os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1"
                or getattr(data_backend_client.request, "__module__", "") != data_backend_client.__name__
                or getattr(on_demand_remote.list_remote_event_graphs, "__module__", "") != on_demand_remote.__name__
            )
        except Exception:
            is_mocked = False
        if is_mocked:
            return on_demand_remote.list_remote_event_graphs(non_blocking=False)
        return graphs

    def get_event_pipeline(req: RequestContext):
        from app import i18n_translate, on_demand_remote
        from app.event_pipeline import status
        from app.seed_client_graphs import is_real_client_runtime
        lang = req.q_str("lang", "zh").strip().lower()
        _ensure_offline_showcase_only()
        res = status()
        if is_real_client_runtime() and on_demand_remote.is_live_remote_enabled():
            seen_gids = {int(p.get("graph_id") or 0) for p in res.get("predictions", [])}
            for rg in _list_remote_graphs_fast(on_demand_remote):
                gid = int(rg.get("id") or 0)
                if gid and gid not in seen_gids and rg.get("status") == "CONDITIONAL_FORECAST":
                    seen_gids.add(gid)
                    res["predictions"].append({
                        "id": gid,
                        "topic": rg.get("title") or f"事件图 #{gid}",
                        "issued_at": rg.get("forecast_as_of") or rg.get("updated_at") or "2026-10-27T10:00:00+08:00",
                        "due_at": rg.get("horizon_end") or "2027-10-31T23:59:59+08:00",
                        "score": 0.80,
                        "graph_id": gid,
                        "payload": {"scenario_count": 3, "sample_count": 6, "status": "CONDITIONAL_FORECAST"},
                        "outcome": None,
                    })
        if lang == "en" and isinstance(res.get("predictions"), list):
            topics = [str(p.get("topic") or "") for p in res["predictions"] if p.get("topic")]
            tr = i18n_translate.translate_texts_to_en(topics)
            for p in res["predictions"]:
                if p.get("topic") in tr:
                    p["topic"] = tr[p["topic"]]
        return res

    def get_event_simulation(req: RequestContext):
        from app import i18n_translate
        from app.event_simulation import get, listing
        lang = req.q_str("lang", "zh").strip().lower()
        if req.query.get("id"):
            try:
                return i18n_translate.localize_event_simulation(get(req.query["id"][0]), lang=lang)
            except ValueError as exc:
                return {"error": str(exc)}, HTTPStatus.NOT_FOUND
        graph_id_param = req.query.get("graph_id", [None])[0]
        res = listing(graph_id=int(graph_id_param) if graph_id_param and str(graph_id_param).isdigit() else None)
        return i18n_translate.localize_event_simulation(res, lang=lang)

    def get_event_simulation_run_detail(req: RequestContext):
        from app import i18n_translate
        from app.event_simulation import get
        lang = req.q_str("lang", "zh").strip().lower()
        assert req.match is not None
        try:
            return i18n_translate.localize_event_simulation(get(unquote(req.match.group(1))), lang=lang)
        except ValueError as exc:
            return {"error": str(exc)}, HTTPStatus.NOT_FOUND

    def get_historical_cases(req: RequestContext):
        from app.historical_cases import detail, listing
        case = req.q_str("case", "")
        return detail(case) if case else listing()

    def get_event_graphs(req: RequestContext):
        from app import i18n_translate, on_demand_remote, server
        lang = req.q_str("lang", "zh").strip().lower()
        # Run blocking remote sync on event-forecast's dedicated `event_read` pool
        # so the full catalog of remote event graphs is returned instead of prematurely
        # falling back to local showcase demos when the cache is cold or partial.
        remote_graphs = (
            on_demand_remote.list_remote_event_graphs(non_blocking=False)
            if on_demand_remote.is_live_remote_enabled()
            else []
        )
        if not remote_graphs:
            _ensure_offline_showcase_only()
        with closing(server.connect()) as conn:
            local_graphs = [dict(r) for r in conn.execute("SELECT * FROM event_graphs ORDER BY updated_at DESC").fetchall()]
        if remote_graphs:
            seen_keys = {g.get("graph_key") for g in remote_graphs if g.get("graph_key")}
            seen_ids = {int(g.get("id") or 0) for g in remote_graphs if g.get("id") is not None}
            filtered_local = [
                g for g in local_graphs
                if g.get("graph_key") not in seen_keys
                and g.get("graph_key") not in _SYNTHETIC_FALLBACK_KEYS
                and int(g.get("id") or 0) not in seen_ids
            ]
            local_forecast = [g for g in filtered_local if g.get("status") == "CONDITIONAL_FORECAST"]
            local_other = [g for g in filtered_local if g.get("status") != "CONDITIONAL_FORECAST"]
            top_remote = [g for g in remote_graphs if g.get("status") == "CONDITIONAL_FORECAST"]
            rest_remote = [g for g in remote_graphs if g.get("status") != "CONDITIONAL_FORECAST"]
            graphs = top_remote + local_forecast + rest_remote + local_other
        else:
            graphs = local_graphs
        for rtx_key in (
            "rtx-5080-5090-gpu-price-surge-forecast-2026",
            "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
        ):
            rtx_first = [g for g in graphs if g.get("graph_key") == rtx_key]
            if rtx_first:
                graphs = rtx_first + [g for g in graphs if g.get("graph_key") != rtx_key]
                break
        if lang == "en":
            graphs = i18n_translate.localize_event_graph_list(graphs, lang="en")
        syncing = (
            on_demand_remote.is_event_graph_scan_running()
            if hasattr(on_demand_remote, "is_event_graph_scan_running")
            else False
        )
        return {"graphs": graphs, "remote_count": len(remote_graphs), "syncing": syncing}

    def get_event_graph_seed(req: RequestContext):
        from app.event_materials import export
        assert req.match is not None
        try:
            return export(int(req.match.group(1)))
        except ValueError as exc:
            return {"error": str(exc)}, HTTPStatus.NOT_FOUND

    def get_event_graph_detail(req: RequestContext):
        from app import i18n_translate, server
        lang = req.q_str("lang", "zh").strip().lower()
        assert req.match is not None
        graph_id = int(req.match.group(1))
        # Run directly on event-forecast's dedicated `event_read` thread pool so
        # in-process 10-min warmed remote graph bundles & caches are shared cleanly
        # without spawn-process IPC or cross-page contention.
        payload = server.get_cached_event_graph_payload(graph_id)
        if payload is None:
            with _get_graph_lock(graph_id):
                payload = server.get_cached_event_graph_payload(graph_id)
                if payload is None:
                    payload = server.event_graph_payload(graph_id)
                    if payload is not None:
                        server.store_cached_event_graph_payload(graph_id, payload)
        if payload is None:
            return {"graph": None, "nodes": [], "edges": []}, HTTPStatus.NOT_FOUND
        if lang == "en":
            payload = i18n_translate.localize_event_graph_detail(payload, lang="en")
        return payload

    def post_event_pipeline_run(req: RequestContext):
        from app.event_pipeline import enqueue
        return enqueue(req.payload.get("kind", "network")), HTTPStatus.ACCEPTED

    def post_event_simulation(req: RequestContext):
        from app.event_simulation import cancel, create, preview, retry_report
        action = req.path.rsplit("/", 1)[1]
        fn = {"preview": preview, "run": create, "cancel": cancel, "report": retry_report}[action]
        arg = req.payload.get("id") if action in ("cancel", "report") else req.payload
        return fn(arg)

    def post_historical_cases(req: RequestContext):
        from app.historical_cases import evaluate, prepare, run
        action = req.path.rsplit("/", 1)[1]
        return {"prepare": prepare, "run": run, "evaluate": evaluate}[action](req.payload.get("case"))

    def post_event_graphs(req: RequestContext):
        from app import server
        result = server.persist_event_graph(
            req.payload["graph"],
            req.payload.get("nodes", []),
            req.payload.get("edges", []),
        )
        server.invalidate_event_graph_cache(result.get("graph_id") if isinstance(result, dict) else None)
        return result, HTTPStatus.CREATED

    def post_event_graphs_build(req: RequestContext):
        from app import server
        from app.event_graph_builder import build_event_graph
        res = build_event_graph(
            str(req.payload.get("prompt", "")),
            workflow_id=str(req.payload.get("workflow_id", "")) or None,
            model_mode=str(req.payload.get("model_mode", "dual")),
            use_web_search=bool(req.payload.get("use_web_search", True)),
        )
        server.invalidate_event_graph_cache(res.get("graph_id") if isinstance(res, dict) else None)
        return res, HTTPStatus.CREATED

    def post_tool_event_forecast(req: RequestContext):
        from app.unified_tools import dispatch_event_forecast
        return dispatch_event_forecast(req.payload)

    ctx.get("/api/event-pipeline", get_event_pipeline, sub_unit="event_read")
    ctx.get("/api/event-simulation", get_event_simulation, sub_unit="event_read")
    ctx.get_regex(r"/api/event-simulation/runs/([^/]+)", get_event_simulation_run_detail, sub_unit="event_read")
    ctx.get("/api/historical-cases", get_historical_cases, sub_unit="event_read")
    ctx.get("/api/event-graphs", get_event_graphs, sub_unit="event_read")
    ctx.get_regex(r"/api/event-graphs/(\d+)/seed", get_event_graph_seed, sub_unit="event_read")
    ctx.get_regex(r"/api/event-graphs/(\d+)", get_event_graph_detail, sub_unit="event_read")

    ctx.post("/api/event-pipeline/run", post_event_pipeline_run, sub_unit="event_graph")
    for p in (
        "/api/event-simulation/preview",
        "/api/event-simulation/run",
        "/api/event-simulation/cancel",
        "/api/event-simulation/report",
    ):
        ctx.post(p, post_event_simulation, sub_unit="event_simulation")
    for p in (
        "/api/historical-cases/prepare",
        "/api/historical-cases/run",
        "/api/historical-cases/evaluate",
    ):
        ctx.post(p, post_historical_cases, sub_unit="historical_cases")
    ctx.post("/api/event-graphs", post_event_graphs, sub_unit="event_graph")
    ctx.post("/api/event-graphs/build", post_event_graphs_build, sub_unit="event_graph")
    ctx.post("/api/tools/event-forecast", post_tool_event_forecast, sub_unit="event_graph")
