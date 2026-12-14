"""Finance Library main plugin (`data-view="reports"`)."""

from __future__ import annotations

from http import HTTPStatus
import mimetypes

from app.plugin_kernel import PluginContext, RAW_RESPONSE_SENT, RequestContext


def register(ctx: PluginContext) -> None:
    def _start() -> None:
        from app import finance_library
        finance_library.start_background_warmup()

    ctx.on_start(_start)

    def get_finance_library(req: RequestContext):
        from app.finance_library import http_payload
        sync_flag = req.q_bool("sync", False)
        try:
            return http_payload(req.q_str("q", ""), req.q_str("mode", "exact"), req.q_str("topic", ""), sync=sync_flag)
        except (ValueError, RuntimeError, ImportError) as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_finance_library_item(req: RequestContext):
        from app.finance_library import article_asset, document
        assert req.match is not None
        doc_id = req.match.group(1)
        asset_rel = req.match.group(2)
        try:
            if not asset_rel:
                return document(doc_id)
            path = article_asset(doc_id, asset_rel)
            body = path.read_bytes()
        except ValueError as exc:
            return {"error": str(exc)}, HTTPStatus.NOT_FOUND

        h = req.handler
        h.send_response(HTTPStatus.OK)
        ctype = (mimetypes.guess_type(str(path))[0] or "application/octet-stream") + (
            "; charset=utf-8" if path.suffix == ".html" else ""
        )
        h.send_header("Content-Type", ctype)
        h.send_header(
            "Content-Security-Policy",
            "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; frame-ancestors 'self'; sandbox allow-same-origin allow-popups",
        )
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Cache-Control", "no-store")
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)
        return RAW_RESPONSE_SENT

    def get_reports_library(req: RequestContext):
        from app.reports import report_library_payload
        return report_library_payload(source_key=req.q_str("source", ""))

    def get_search(req: RequestContext):
        from app.search import exact_search, semantic_search, semantic_status
        text_query = req.q_str("q", "")
        mode = req.q_str("mode", "exact")
        page = req.query.get("page", [None])[0]
        try:
            results = semantic_search(text_query, page) if mode == "semantic" else exact_search(text_query, page)
            return {
                "query": text_query,
                "mode": mode,
                "page": page,
                "results": results,
                "semantic": semantic_status(),
            }
        except (RuntimeError, ImportError, ModuleNotFoundError) as exc:
            return {"error": str(exc), "semantic": semantic_status()}, HTTPStatus.SERVICE_UNAVAILABLE

    def get_search_status(_req: RequestContext):
        from app.search import semantic_status
        return semantic_status()

    def get_research_context(req: RequestContext):
        from app.chat import local_context
        query = req.q_str("q", "").strip()
        if not 1 <= len(query) <= 6000:
            return {"error": "q 长度需为 1–6000 字符"}, HTTPStatus.BAD_REQUEST
        return local_context(query)

    def get_video_job(req: RequestContext):
        from app.video_backend import job_status
        return job_status(req.path.rsplit("/", 1)[-1])

    def post_finance_library_sync(req: RequestContext):
        from app.finance_library import payload as finance_library_payload
        return finance_library_payload(
            str(req.payload.get("q") or ""),
            str(req.payload.get("mode") or "exact"),
            str(req.payload.get("topic") or ""),
            sync=True,
        )

    def post_reports_refresh(req: RequestContext):
        from app import server
        return server.trigger_report_refresh(str(req.payload.get("region", "domestic")))

    def post_search_reindex(_req: RequestContext):
        from app import server
        from app.search import semantic_status
        count = server.sync_semantic_index()
        return {"indexed": count, "semantic": semantic_status()}

    def post_video_jobs(req: RequestContext):
        from app.video_backend import submit_from_payload
        return submit_from_payload(req.payload), HTTPStatus.ACCEPTED

    def post_tool_finance_library(req: RequestContext):
        from app.unified_tools import dispatch_finance_library
        return dispatch_finance_library(req.payload)

    ctx.get("/api/finance-library", get_finance_library, sub_unit="finance_library_read")
    ctx.get_regex(
        r"/api/finance-library/([0-9]+)(?:/(article\.html|(?:charts/)?(?:figure|image|chart)-[0-9-]+\.(?:jpg|jpeg|png|webp)))?",
        get_finance_library_item,
        sub_unit="finance_library_read",
    )
    ctx.get("/api/reports/library", get_reports_library, sub_unit="finance_library_read")
    ctx.get("/api/search", get_search, sub_unit="semantic_search")
    ctx.get("/api/search/status", get_search_status, sub_unit="semantic_search")
    ctx.get("/api/research/context", get_research_context, sub_unit="semantic_search")
    ctx.get_prefix("/api/video-articles/jobs/", get_video_job, sub_unit="video_evidence")

    ctx.post("/api/finance-library/sync", post_finance_library_sync, sub_unit="finance_library_sync")
    ctx.post("/api/reports/refresh", post_reports_refresh, sub_unit="finance_library_sync")
    ctx.post("/api/search/reindex", post_search_reindex, sub_unit="semantic_search")
    ctx.post("/api/video-articles/jobs", post_video_jobs, sub_unit="video_evidence")
    ctx.post("/api/tools/finance-library", post_tool_finance_library, sub_unit="finance_library_read")
