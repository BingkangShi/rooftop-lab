"""Management sidebar plugin (`data-view="management"`)."""

from __future__ import annotations

from http import HTTPStatus
import os

from app.plugin_kernel import PluginContext, RAW_RESPONSE_SENT, RequestContext


def register(ctx: PluginContext) -> None:
    def _setup() -> None:
        from app import data_sync, source_watchlist
        data_sync.setup()
        source_watchlist.setup()

    def _start() -> None:
        from app import api_usage, data_backend_client, data_sync, maintenance_client, source_outbox
        from app.workbench import service as workbench_service
        if not data_backend_client.enabled():
            source_outbox.start()
        data_sync.service.start()
        if os.environ.get("ARGUS_WORKBENCH_ENABLED", "1") == "1":
            workbench_service.start()
        api_usage.start_background_warmup()
        maintenance_client.start_background_poller(5.0)
        import threading as _th

        def _warm_mgmt() -> None:
            try:
                from app import coverage_audit
                from app.workflow_configs import load_workflow_state
                data_sync.status("")
                load_workflow_state()
                coverage_audit.audit()
            except Exception:
                pass

        _th.Thread(target=_warm_mgmt, name="management-warmup", daemon=True).start()

    def _stop() -> None:
        from app import data_backend_client, data_sync, maintenance_client, source_outbox
        from app.workbench import service as workbench_service
        maintenance_client.stop_background_poller()
        if not data_backend_client.enabled():
            source_outbox.stop()
        data_sync.service.stop()
        data_sync.service.join(timeout=15)
        workbench_service.stop()

    ctx.on_setup(_setup)
    ctx.on_start(_start)
    ctx.on_stop(_stop)

    def get_data_sync(req: RequestContext):
        from app import data_sync
        return data_sync.status(req.q_str("q", ""))

    def get_data_sync_job(req: RequestContext):
        from app import data_sync
        return {
            "job": data_sync.job_status(req.query.get("id", [None])[0]),
            "live": data_sync.service.live_status,
        }

    def get_data_sync_coverage(_req: RequestContext):
        from app.coverage_audit import audit
        return audit()

    def get_intelligence_sources(_req: RequestContext):
        from app.data_sources.intelligence import source_access_status
        return {"sources": source_access_status(), "credentials_in_database": False}

    def get_source_latency(_req: RequestContext):
        from app.source_latency import status
        return status()

    def get_maintenance_status(req: RequestContext):
        from app import maintenance_client
        return maintenance_client.get_client_status(force=req.q_bool("force", False))

    def get_model_routes(_req: RequestContext):
        from app.model_router import RouteError, status
        try:
            return status()
        except RouteError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_llm_workflows(_req: RequestContext):
        from app.workflow_configs import load_workflow_state
        return load_workflow_state()

    def get_workbench_status(_req: RequestContext):
        from app.workbench import service
        return service.status()

    def get_workbench_redirect(req: RequestContext):
        h = req.handler
        h.send_response(302)
        h.send_header("Location", "/workbench/" + ("?" + req.parsed.query if req.parsed.query else ""))
        h.end_headers()
        return RAW_RESPONSE_SENT

    def proxy_workbench(req: RequestContext):
        from app import workbench
        workbench.proxy(req.handler)
        return RAW_RESPONSE_SENT

    def post_data_sync_action(req: RequestContext):
        from app import data_sync
        p = req.path
        payload = req.payload
        if p.endswith("/settings"):
            return {"settings": data_sync.save_settings(payload)}
        if p.endswith("/watchlist"):
            return {"watchlist": data_sync.change_watchlist(payload)}
        if p.endswith("/pool"):
            from app.research_pool import change_with_onboarding
            rows, onboard_info = change_with_onboarding(payload)
            return {"pool": rows, "onboarding": onboard_info}
        if p.endswith("/refresh-cache"):
            return data_sync.refresh_read_cache()
        if p.endswith("/start"):
            return (
                data_sync.create_job(
                    payload.get("scope", "watchlist"),
                    payload.get("datasets"),
                    region=payload.get("region", "domestic"),
                ),
                HTTPStatus.ACCEPTED,
            )
        if p.endswith("/cancel"):
            return data_sync.cancel_job(payload.get("id", ""))
        if p.endswith("/retry"):
            return data_sync.retry_job(payload.get("id", ""), region=payload.get("region")), HTTPStatus.ACCEPTED
        if p.endswith("/recheck"):
            return data_sync.recheck_job(payload.get("id", ""))
        if p.endswith("/repair-gaps"):
            from app.gap_repair import enqueue
            return enqueue(payload.get("symbols"), region=payload.get("region", "domestic")), HTTPStatus.ACCEPTED
        return {"error": "not found"}, HTTPStatus.NOT_FOUND

    def post_collect_bilibili(req: RequestContext):
        from app import server
        return server.collect_bilibili(
            str(req.payload.get("target", "")),
            bool(req.payload.get("use_browser", False)),
        )

    def post_collect_x(req: RequestContext):
        from app import server
        return server.collect_x_recent(
            str(req.payload.get("query", "")),
            int(req.payload.get("max_results", 10)),
        )

    def post_collect_sec(req: RequestContext):
        from app import server
        return server.collect_sec_submissions(str(req.payload.get("cik", "")))

    def post_source_latency(req: RequestContext):
        from app.source_latency import start
        return start(req.payload.get("region", "domestic"))

    def post_model_routes(req: RequestContext):
        from app.model_router import save
        return save(req.payload)

    def post_llm_workflows(req: RequestContext):
        from app.workflow_configs import save_workflow_state
        return save_workflow_state(req.payload)

    ctx.get("/api/data-sync", get_data_sync, sub_unit="data_sync")
    ctx.get("/api/data-sync/job", get_data_sync_job, sub_unit="data_sync")
    ctx.get("/api/data-sync/coverage", get_data_sync_coverage, sub_unit="data_sync")
    ctx.get("/api/intelligence-sources", get_intelligence_sources, sub_unit="source_probe")
    ctx.get("/api/source-latency", get_source_latency, sub_unit="source_probe")
    ctx.get("/api/maintenance/status", get_maintenance_status, sub_unit="source_probe")
    ctx.get("/api/model-routes", get_model_routes, sub_unit="workflow_routing")
    ctx.get("/api/llm-workflows", get_llm_workflows, sub_unit="workflow_routing")
    ctx.get("/api/workbench/status", get_workbench_status, sub_unit="workbench_proxy")
    ctx.get("/workbench", get_workbench_redirect, sub_unit="workbench_proxy")
    ctx.get_prefix("/workbench/", proxy_workbench, sub_unit="workbench_proxy")

    ctx.post_prefix("/api/data-sync/", post_data_sync_action, sub_unit="data_sync")
    ctx.post("/api/collect/bilibili", post_collect_bilibili, sub_unit="source_probe")
    ctx.post("/api/collect/x", post_collect_x, sub_unit="source_probe")
    ctx.post("/api/collect/sec", post_collect_sec, sub_unit="source_probe")
    ctx.post("/api/source-latency", post_source_latency, sub_unit="source_probe")
    ctx.post("/api/model-routes", post_model_routes, sub_unit="workflow_routing")
    ctx.post("/api/llm-workflows", post_llm_workflows, sub_unit="workflow_routing")
    ctx.post_prefix("/workbench/", proxy_workbench, sub_unit="workbench_proxy", raw_body=True)
