"""Factor & Strategy Market sidebar plugin (`data-view="strategyrefs"`).

Exposes official pushed strategies (`original` & daily `newest`), classic strategy templates,
and cross-sectional factors. Users click `收藏并使用` to create an independent same-name copy
locally before backtesting or auto-watching, and can manually sync official updates later.
"""

from __future__ import annotations

from http import HTTPStatus

from app.plugin_kernel import PluginContext, RequestContext


def register(ctx: PluginContext) -> None:
    def get_market_catalog(_req: RequestContext):
        from app.strategy_references import payload
        try:
            return payload()
        except (ValueError, OSError) as exc:
            return {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE

    def post_collect_item(req: RequestContext):
        from app.strategy_references import collect_market_item
        try:
            return collect_market_item(req.payload if isinstance(req.payload, dict) else {})
        except (ValueError, OSError) as exc:
            return {"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST

    def post_sync_update(req: RequestContext):
        from app.strategy_references import sync_market_item_to_user
        try:
            return sync_market_item_to_user(req.payload if isinstance(req.payload, dict) else {})
        except (ValueError, OSError) as exc:
            return {"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST

    ctx.get("/api/strategy-references", get_market_catalog, sub_unit="market_catalog")
    ctx.get("/api/factor-strategy-market", get_market_catalog, sub_unit="market_catalog")
    ctx.post("/api/factor-strategy-market/collect", post_collect_item, sub_unit="market_collect")
    ctx.post("/api/factor-strategy-market/sync-update", post_sync_update, sub_unit="market_version_sync")
