"""Unified report library read/refresh facade backed by data_backend_client with local SQLite fallback."""
from __future__ import annotations

from datetime import datetime, timezone
import json

from . import data_backend_client
from .data_sources import reports as _local_reports


def report_library_payload(limit: int = 80, source_key: str = "") -> dict:
    limit = max(0, int(limit))
    try:
        from . import on_demand_remote
        remote_rows = on_demand_remote.lightweight_source_documents(live_limit=max(60, min(200, limit * 2 or 80)))
    except Exception:
        remote_rows = None
    if remote_rows is None:
        return _local_reports.report_library_payload(limit=limit, source_key=source_key)

    legacy_names = {
        "em_research": "东方财富研报",
        "em_fund_announcements": "东方财富基金公告",
        "wscn_calendar": _local_reports._WSCN_SOURCE,
        "sina_news": "新浪财经滚动（原始发布者待核验）",
        "eastmoney_roll": "东方财富资讯精华（原始发布者待核验）",
    }
    filtered = []
    for raw in remote_rows:
        row = dict(raw)
        if source_key:
            try:
                meta = json.loads(row.get("metadata_json") or "{}")
            except Exception:
                meta = {}
            meta = meta if isinstance(meta, dict) else {}
            if meta.get("source_key") != source_key and row.get("source_name") != legacy_names.get(source_key, source_key):
                continue
        filtered.append(row)

    filtered.sort(
        key=lambda r: (
            str(r.get("published_at") or r.get("captured_at") or ""),
            int(r.get("id") or 0),
        ),
        reverse=True,
    )
    candidates = filtered[: _local_reports.REPORT_DISPLAY_SCAN_LIMIT]
    projected = _local_reports._report_display_projection(candidates)
    documents = projected[:limit]
    scan_truncated = len(filtered) >= _local_reports.REPORT_DISPLAY_SCAN_LIMIT
    latest_time = (
        max((str(r.get("captured_at") or r.get("published_at") or "") for r in candidates), default="")
        or datetime.now(timezone.utc).isoformat()
    )
    return {
        "documents": documents,
        "last_run": {
            "finished_at": latest_time,
            "status": "SUCCESS",
            "row_count": len(remote_rows),
            "error": None,
        },
        "scan_truncated": scan_truncated,
        "coverage": {
            "scope": "REMOTE_BACKEND_PROJECTION",
            "scanned_documents": len(candidates),
            "scan_limit": _local_reports.REPORT_DISPLAY_SCAN_LIMIT,
            "requested_limit": limit,
            "returned_documents": len(documents),
            "visible_limit_filled": len(documents) >= limit,
            "note": "已从独立数据后端读取研究资料索引与正文。",
        },
        "source_key": source_key,
    }


def trigger_report_refresh(region: str = "domestic") -> dict:
    if data_backend_client.read_only():
        from . import on_demand_remote
        from .remote_market import refresh_market_cache
        data_backend_client.reset()
        on_demand_remote.reset_caches()
        docs = on_demand_remote.lightweight_source_documents(live_limit=100) or []
        market_sync = refresh_market_cache()
        return {
            "status": "SYNCED",
            "started": True,
            "already_running": False,
            "mode": "READ_ONLY_CACHE_SYNC",
            "region": region,
            "documents_cached": len(docs),
            "market_cache": market_sync,
            "message": "已从数据后端同步最新资料与行情缓存",
        }
    return _local_reports.trigger_report_refresh(region=region)
