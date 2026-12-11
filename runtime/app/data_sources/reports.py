"""Slow, resilient research-report and disclosure collector."""

from __future__ import annotations

import json
import re
from contextlib import closing
from datetime import datetime, timedelta, timezone

from ..db import connect

WATCHLIST = {
    "funds": ("512400", "562500", "588200", "516650"),
    # Representatives are used only as theme research anchors, not as holdings.
    "research_equities": ("600519", "601600", "603019", "002747", "688777"),
}


def _string(value) -> str | None:
    if value is None:
        return None
    try:
        if value != value:
            return None
    except Exception:
        pass
    return str(value)


def _rows_to_documents(frame, document_type: str, title_column: str, url_column: str | None,
                       source_name: str, date_column: str | None, metadata_columns: list[str]) -> list[dict]:
    documents = []
    if date_column and date_column in frame.columns:
        frame = frame.sort_values(date_column, ascending=False)
    for row in frame.head(30).to_dict("records"):
        title = _string(row.get(title_column)) or "未命名研究资料"
        metadata = {column: _string(row.get(column)) for column in metadata_columns if column in row}
        body = " | ".join(f"{key}：{value}" for key, value in metadata.items() if value)
        documents.append({"document_type": document_type, "title": title, "body": body,
                          "summary": body[:240],
                          "source_url": _string(row.get(url_column)) if url_column else None,
                          "source_name": source_name,
                          "published_at": _string(row.get(date_column)) if date_column else None,
                          "observed_at": datetime.now(timezone.utc).isoformat(), "metadata": metadata})
    return documents


def trigger_report_refresh(region='domestic') -> dict:
    from ..data_sync import create_job
    result = create_job('sources', region=region)
    return {**result, 'started': not result.get('already_running', False)}


_WSCN_SOURCE = "华尔街见闻财经日历"
_WSCN_SCHEMA = "wscn-macro-observation-1"
_WSCN_ENDPOINT = "https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas"
_SHANGHAI = timezone(timedelta(hours=8))
REPORT_DISPLAY_SCAN_LIMIT = 2000


def _wscn_macro_key(row: dict) -> tuple | None:
    """Conservative legacy-to-new display key, never a stored event identity."""
    if row.get("document_type") != "macro_calendar" or row.get("source_name") != _WSCN_SOURCE:
        return None
    meta = row["metadata"]
    schema = meta.get("schema_version")
    if schema == _WSCN_SCHEMA:
        # A newer unrelated provider/schema or malformed identity must not hide
        # any legacy evidence. Different valid event IDs remain distinct cards.
        if (meta.get("source_endpoint") != _WSCN_ENDPOINT
                or not re.fullmatch(r"[1-9]\d{0,19}", str(meta.get("provider_event_id", "")))):
            return None
        country, when = meta.get("country"), meta.get("event_time")
    elif schema in (None, ""):
        country, when = meta.get("地区"), meta.get("时间") or row.get("published_at")
    else:
        return None
    if not isinstance(country, str) or not country.strip() or not isinstance(when, str):
        return None
    title = row.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    try:
        event_time = datetime.fromisoformat(when.strip().replace("Z", "+00:00"))
        if event_time.tzinfo is None:
            if schema == _WSCN_SCHEMA:
                return None
            event_time = event_time.replace(tzinfo=_SHANGHAI)
        event_time = event_time.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    return country.strip(), event_time, title.strip()


def _report_display_projection(rows: list[dict]) -> list[dict]:
    """Hide superseded WSCN legacy cards without deleting archived documents."""
    decoded = []
    for source in rows:
        row = dict(source)
        try:
            meta = json.loads(row.pop("metadata_json", None) or "{}")
        except (TypeError, ValueError):
            meta = {}
        row["metadata"] = meta if isinstance(meta, dict) else {}
        decoded.append(row)
    new_keys = {_wscn_macro_key(row) for row in decoded
                if row["metadata"].get("schema_version") == _WSCN_SCHEMA}
    new_keys.discard(None)
    visible = []
    for row in decoded:
        legacy_wscn = (row.get("document_type") == "macro_calendar"
                       and row.get("source_name") == _WSCN_SOURCE
                       and row["metadata"].get("schema_version") in (None, ""))
        if legacy_wscn:
            key = _wscn_macro_key(row)
            if key is not None and key in new_keys:
                continue
            body = re.sub(r"^\s*(?:（事实）|\(事实\))\s*", "", str(row.get("body") or ""))
            row["body"] = ("（旧格式来源记录，未独立核验；非官方初值）" + body
                           + "；旧格式未分别保存前值与修订值，不能作为完整 vintage。")
        visible.append(row)
    return visible


def report_library_payload(limit: int = 80, source_key: str = '') -> dict:
    limit = max(0, int(limit))
    scan_truncated = False
    legacy_names = {
        'em_research': ('东方财富研报',),
        'em_fund_announcements': ('东方财富基金公告',),
        'wscn_calendar': (_WSCN_SOURCE,),
        'sina_news': ('新浪7x24快讯', '新浪财经快讯', '新浪财经滚动（原始发布者待核验）'),
        'eastmoney_roll': ('东方财富资讯精华', '东方财富资讯精华（原始发布者待核验）'),
    }
    source_clause = ''
    params = []
    if source_key:
        names = legacy_names.get(source_key, (source_key,))
        placeholders = ','.join('?' for _ in names)
        source_clause = f" AND (CASE WHEN json_valid(metadata_json) THEN json_extract(metadata_json,'$.source_key') END=? OR source_name IN ({placeholders}))"
        params = [source_key, *names]
    with closing(connect()) as conn:
        cursor = conn.execute(
            """SELECT id,document_type,title,body,source_url,source_name,published_at,captured_at,metadata_json
               FROM source_documents WHERE document_type IN ('fund_announcement','broker_research','sec_filing_index','macro_calendar','public_research','research_index','event_news','a_share_news','social_article','social_video_metadata','social_video_article')"""
            + source_clause + " ORDER BY COALESCE(published_at,captured_at) DESC, id DESC LIMIT ?",
            (*params, REPORT_DISPLAY_SCAN_LIMIT,))
        candidates, rows = [], []
        # Modest overfetch keeps an old/new pair together before trimming. If
        # shadowed legacy rows consume a whole batch, continue until the visible
        # limit, EOF or the hard scan ceiling. The latter is conservatively
        # marked truncated even if EOF happens to coincide with the ceiling;
        # do not read extra records merely to prove otherwise.
        batch_size = max(40, min(240, limit * 3))
        while limit and len(candidates) < REPORT_DISPLAY_SCAN_LIMIT:
            batch = cursor.fetchmany(min(batch_size, REPORT_DISPLAY_SCAN_LIMIT - len(candidates)))
            if not batch:
                break
            candidates.extend(dict(row) for row in batch)
            rows = _report_display_projection(candidates)
            if len(rows) >= limit:
                break
        scan_truncated = len(candidates) >= REPORT_DISPLAY_SCAN_LIMIT
        last_run = conn.execute(
            """SELECT finished_at,status,row_count,error FROM ingestion_runs
               WHERE dataset IN ('fund_announcement','research_report','research_report_bulk','filings','macro_calendar','source_watchlist','news') ORDER BY id DESC LIMIT 1"""
        ).fetchone()
    documents = rows[:limit]
    return {"documents": documents, "last_run": dict(last_run) if last_run else None,
            "scan_truncated": scan_truncated,
            "coverage": {"scope": "BOUNDED_DISPLAY_PROJECTION", "scanned_documents": len(candidates),
                         "scan_limit": REPORT_DISPLAY_SCAN_LIMIT, "requested_limit": limit,
                         "returned_documents": len(documents), "visible_limit_filled": len(documents) >= limit,
                         "note": ("已达到显示扫描上限；去重仅覆盖已扫描记录，结果可能不足请求条数，不代表完整历史覆盖。"
                                  if scan_truncated else "仅展示本次有限扫描窗口；去重展示不代表完整历史覆盖。")},
            "source_key": source_key}
