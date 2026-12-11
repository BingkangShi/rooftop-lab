"""Settings sidebar plugin (`data-view="settings"`)."""

from __future__ import annotations

from contextlib import closing
from http import HTTPStatus
import json

from app.plugin_kernel import PluginContext, RAW_RESPONSE_SENT, RequestContext


def register(ctx: PluginContext) -> None:
    def _setup() -> None:
        from app import mail_delivery
        mail_delivery.setup()

    def _start() -> None:
        from app import mail_delivery
        mail_delivery.service.start()

    def _stop() -> None:
        from app import mail_delivery
        mail_delivery.service.stop()
        mail_delivery.service.join(timeout=20)

    ctx.on_setup(_setup)
    ctx.on_start(_start)
    ctx.on_stop(_stop)

    def get_health(_req: RequestContext):
        from app import server
        from app.alerts import smtp_status
        from app.data_sources.desktop import probe_desktop_sources
        from app.models import route_status

        with closing(server.connect()) as conn:
            sources = [
                dict(r)
                for r in conn.execute(
                    "SELECT code,enabled,health_status,last_success_at,last_error FROM data_sources ORDER BY priority"
                ).fetchall()
            ]
            persistence = dict(
                conn.execute(
                    """SELECT
                         (SELECT COUNT(*) FROM ingestion_runs) AS ingestion_runs,
                         (SELECT COUNT(*) FROM quote_snapshots) AS quote_snapshots,
                         (SELECT COUNT(*) FROM minute_bars) AS minute_bars,
                         (SELECT COUNT(*) FROM market_daily_bars) AS daily_bars,
                         (SELECT COUNT(*) FROM source_documents) AS source_documents,
                         (SELECT COUNT(*) FROM source_document_versions) AS document_versions,
                         (SELECT COUNT(*) FROM event_graphs) AS event_graphs,
                         (SELECT COUNT(*) FROM graph_snapshots) AS graph_snapshots,
                         (SELECT COUNT(*) FROM analysis_runs) AS analysis_runs"""
                ).fetchone()
            )
        return {
            "status": "ok",
            "api_version": 2,
            "database": "sqlite",
            "graph_mirror": "sqlite_property_graph",
            "neo4j": "optional",
            "order_execution": False,
            "sources": sources,
            "persistence": persistence,
            "desktop_backups": probe_desktop_sources(),
            "models": route_status(),
            "email": smtp_status(),
        }

    def get_data_backend_status(_req: RequestContext):
        from app import data_backend_client as data_backend
        try:
            return data_backend.status()
        except data_backend.BackendError as exc:
            return {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE

    def get_source_watchlist(_req: RequestContext):
        from app.source_watchlist import payload
        return payload()

    def get_notifications(_req: RequestContext):
        from app.mail_delivery import payload
        return payload()

    def get_notifications_official_bindings(_req: RequestContext):
        from app.mail_delivery import official_bindings
        return official_bindings()

    def get_settings_summary(_req: RequestContext):
        from app import data_sync
        from app.mail_delivery import payload as mail_payload
        from app.source_watchlist import payload as watchlist_payload
        return {
            "ok": True,
            "data_sync": data_sync.settings(),
            "notifications": mail_payload(),
            "source_watchlist": watchlist_payload(),
        }

    def get_mail_notify(req: RequestContext):
        from app.superagent_skills import email_notify_action
        return email_notify_action(action=req.q_str("action", "status") or "status")

    def post_mail_notify(req: RequestContext):
        from app.superagent_skills import email_notify_action
        return email_notify_action(
            action=str(req.payload.get("action") or "status"),
            subject=req.payload.get("subject"),
            body=req.payload.get("body"),
            dedupe_key=req.payload.get("dedupe_key"),
            send_now=bool(req.payload.get("send_now", True)),
            include_market_digest=bool(req.payload.get("include_market_digest", False)),
            symbols=req.payload.get("symbols"),
        )

    def post_source_watchlist(req: RequestContext):
        from app.source_watchlist import change
        if type(req.payload.get("selected")) is not bool:
            raise ValueError("selected 必须是布尔值")
        return change(str(req.payload.get("key", "")), req.payload["selected"])

    def post_notifications_settings(req: RequestContext):
        from app.mail_delivery import save_settings
        return save_settings(req.payload)

    def post_notifications_channels(req: RequestContext):
        from app.mail_delivery import save_channel_settings
        return save_channel_settings(req.payload)

    def post_notifications_official_wechat_bind_code(_req: RequestContext):
        from app.mail_delivery import official_wechat_bind_code
        return official_wechat_bind_code()

    def post_notifications_official_wechat_toggle(req: RequestContext):
        from app.mail_delivery import official_wechat_toggle
        if "enabled" not in req.payload or type(req.payload.get("enabled")) is not bool:
            raise ValueError("enabled 必须是布尔值")
        return official_wechat_toggle(req.payload["enabled"])

    def post_notifications_official_wechat_unbind(_req: RequestContext):
        from app.mail_delivery import official_wechat_unbind
        return official_wechat_unbind()

    def post_notifications_official_email_bind(req: RequestContext):
        from app.mail_delivery import official_email_bind
        enabled = req.payload.get("enabled", True)
        if type(enabled) is not bool:
            raise ValueError("enabled 必须是布尔值")
        return official_email_bind(enabled, str(req.payload.get("email", "")))

    def post_notifications_official_test(req: RequestContext):
        from app.mail_delivery import test_official_channel
        return test_official_channel(str(req.payload.get("channel", ""))), HTTPStatus.ACCEPTED

    def post_notifications_feishu_discover_chats(req: RequestContext):
        from app.mail_delivery import discover_feishu_chats
        return discover_feishu_chats(req.payload)

    def post_notifications_test(_req: RequestContext):
        from app.mail_delivery import test_email
        return test_email(), HTTPStatus.ACCEPTED

    def post_notifications_test_channel(req: RequestContext):
        from app.mail_delivery import test_channel
        return test_channel(req.payload), HTTPStatus.ACCEPTED

    def post_notifications_trade_alert(req: RequestContext):
        from app.mail_delivery import dispatch_trade_alert
        return dispatch_trade_alert(req.payload), HTTPStatus.ACCEPTED

    def post_notifications_poll_replies(_req: RequestContext):
        from app.mail_delivery import poll_inbound_confirmations
        return poll_inbound_confirmations()

    def post_notifications_inbound_reply(req: RequestContext):
        from app.mail_delivery import handle_inbound_reply_api
        return handle_inbound_reply_api(req.payload)

    def get_notifications_inbound_wechat(req: RequestContext):
        echostr = req.q_str("echostr", "")
        if echostr:
            raw = echostr.encode("utf-8")
            req.handler.send_response(HTTPStatus.OK)
            req.handler.send_header("Content-Type", "text/plain; charset=utf-8")
            req.handler.send_header("Content-Length", str(len(raw)))
            req.handler.send_header("Cache-Control", "no-store")
            req.handler.end_headers()
            req.handler.wfile.write(raw)
            return RAW_RESPONSE_SENT
        return {"status": "ok", "endpoint": "/api/notifications/inbound/wechat"}

    def post_notifications_inbound_wechat(req: RequestContext):
        from app.mail_delivery import handle_wechat_inbound
        try:
            length = int(req.handler.headers.get("Content-Length", "0"))
            if length < 0 or length > 1_000_000:
                return {"error": "invalid body size"}, HTTPStatus.BAD_REQUEST
            raw_bytes = req.handler.rfile.read(length) if length > 0 else b""
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            result = handle_wechat_inbound(raw_text, req.query)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST
        if result.get("format") == "xml":
            xml_bytes = str(result.get("xml") or "").encode("utf-8")
            req.handler.send_response(HTTPStatus.OK)
            req.handler.send_header("Content-Type", "application/xml; charset=utf-8")
            req.handler.send_header("Content-Length", str(len(xml_bytes)))
            req.handler.send_header("Cache-Control", "no-store")
            req.handler.end_headers()
            req.handler.wfile.write(xml_bytes)
            return RAW_RESPONSE_SENT
        return result

    def post_admin_session(_req: RequestContext):
        return {"error": "应用端不提供数据后端管理入口", "code": "BACKEND_READ_ONLY"}, HTTPStatus.FORBIDDEN

    def get_dsh_llm_settings(req: RequestContext):
        from app import dsh_llm_bridge
        refresh = req.q_str("refresh", "") in ("1", "true", "yes")
        return dsh_llm_bridge.get_dsh_llm_settings(refresh=refresh)

    def post_dsh_llm_settings(req: RequestContext):
        from app import dsh_llm_bridge
        return dsh_llm_bridge.save_dsh_llm_settings(req.payload)

    def post_dsh_llm_invoke(req: RequestContext):
        from app import data_backend_client as data_backend
        from app import dsh_llm_bridge
        try:
            return dsh_llm_bridge.invoke_dsh_llm(req.payload)
        except data_backend.BackendError as exc:
            status_code = HTTPStatus.PAYMENT_REQUIRED if exc.code in ("MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED") else HTTPStatus.BAD_GATEWAY
            return {"ok": False, "error": str(exc), "code": exc.code or "BACKEND_ERROR"}, status_code

    def post_dsh_llm_test(req: RequestContext):
        from app import data_backend_client as data_backend
        from app import dsh_llm_bridge
        try:
            return dsh_llm_bridge.test_dsh_llm_model(str(req.payload.get("model") or ""))
        except data_backend.BackendError as exc:
            status_code = HTTPStatus.PAYMENT_REQUIRED if exc.code in ("MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED") else HTTPStatus.BAD_GATEWAY
            return {"ok": False, "error": str(exc), "code": exc.code or "BACKEND_ERROR"}, status_code

    ctx.get("/api/dsh-llm/settings", get_dsh_llm_settings, sub_unit="backend_bridge")
    ctx.post("/api/dsh-llm/settings", post_dsh_llm_settings, sub_unit="backend_bridge")
    ctx.post("/api/dsh-llm/invoke", post_dsh_llm_invoke, sub_unit="backend_bridge")
    ctx.post("/api/dsh-llm/test", post_dsh_llm_test, sub_unit="backend_bridge")

    ctx.get("/api/health", get_health, sub_unit="system_health")
    ctx.get("/api/settings", get_settings_summary, sub_unit="system_health")
    ctx.get("/api/data-backend/status", get_data_backend_status, sub_unit="backend_bridge")
    ctx.get("/api/source-watchlist", get_source_watchlist, sub_unit="watchlist_prefs")
    ctx.get("/api/mail", get_notifications, sub_unit="notification_service")
    ctx.get("/api/mail-notify", get_mail_notify, sub_unit="notification_service")
    ctx.post("/api/mail-notify", post_mail_notify, sub_unit="notification_service")
    ctx.get("/api/notifications", get_notifications, sub_unit="notification_service")
    ctx.get("/api/notifications/official/bindings", get_notifications_official_bindings, sub_unit="notification_service")
    ctx.get("/api/notifications/inbound/wechat", get_notifications_inbound_wechat, sub_unit="notification_service")

    ctx.post("/api/source-watchlist", post_source_watchlist, sub_unit="watchlist_prefs")
    ctx.post("/api/notifications/settings", post_notifications_settings, sub_unit="notification_service")
    ctx.post("/api/notifications/channels", post_notifications_channels, sub_unit="notification_service")
    ctx.post("/api/notifications/official/wechat/bind-code", post_notifications_official_wechat_bind_code, sub_unit="notification_service")
    ctx.post("/api/notifications/official/wechat/toggle", post_notifications_official_wechat_toggle, sub_unit="notification_service")
    ctx.post("/api/notifications/official/wechat/unbind", post_notifications_official_wechat_unbind, sub_unit="notification_service")
    ctx.post("/api/notifications/official/email/bind", post_notifications_official_email_bind, sub_unit="notification_service")
    ctx.post("/api/notifications/official/test", post_notifications_official_test, sub_unit="notification_service")
    ctx.post("/api/notifications/feishu/discover-chats", post_notifications_feishu_discover_chats, sub_unit="notification_service")
    ctx.post("/api/notifications/test", post_notifications_test, sub_unit="notification_service")
    ctx.post("/api/notifications/test-channel", post_notifications_test_channel, sub_unit="notification_service")
    ctx.post("/api/notifications/trade-alert", post_notifications_trade_alert, sub_unit="notification_service")
    ctx.post("/api/notifications/poll-replies", post_notifications_poll_replies, sub_unit="notification_service")
    ctx.post("/api/notifications/inbound-reply", post_notifications_inbound_reply, sub_unit="notification_service")
    ctx.post("/api/notifications/inbound/wechat", post_notifications_inbound_wechat, sub_unit="notification_service", raw_body=True)
    ctx.post("/api/data-backend/admin-session", post_admin_session, sub_unit="backend_bridge")
