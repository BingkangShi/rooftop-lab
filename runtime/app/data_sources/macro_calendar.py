"""Lossless observations of the existing WallstreetCN/AKShare calendar feed.

AKShare macro_info_ws overwrites previous with revised and drops revised. This
small adapter uses the same public endpoint, not another vendor, and keeps both.
These are locally observed snapshots, NOT official original-release vintages.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from ..persistence import persist_source_documents

ENDPOINT = "https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas"
SCHEMA_VERSION = "wscn-macro-observation-1"
SHANGHAI = timezone(timedelta(hours=8))
MAX_BYTES = 2_000_000


def day_bounds(day: str) -> tuple[datetime, datetime]:
    if not isinstance(day, str) or not re.fullmatch(r"\d{8}", day):
        raise ValueError("macro day must be YYYYMMDD")
    start = datetime.strptime(day, "%Y%m%d").replace(tzinfo=SHANGHAI)
    return start, start + timedelta(days=1)


def number(value):
    if isinstance(value, bool) or value is None or str(value).strip() in ("", "--", "-", "null"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _text(value, limit=300):
    return str(value).strip()[:limit] if value is not None else ""


def _source_url(value):
    if not isinstance(value, str):
        return None
    try:
        url = urllib.parse.urlsplit(value)
        if (url.scheme == "https" and url.hostname in ("wallstreetcn.com", "www.wallstreetcn.com")
                and not url.username and not url.password and not url.query and not url.fragment):
            return value
    except ValueError:
        pass
    return None


def iter_documents(raw: bytes, day: str, observed_at: datetime):
    """Lazy parsing lets the persistence gateway archive bytes before parsing."""
    start, end = day_bounds(day)
    if observed_at.tzinfo is None:
        raise ValueError("macro observation time must include timezone")
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("macro response exceeds bounded byte limit")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("code") != 20000:
        raise ValueError("macro provider did not report a successful response")
    data = payload.get("data")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) > 2000:
        raise ValueError("invalid or oversized macro event collection")
    digest = hashlib.sha256(raw).hexdigest()
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid macro event")
        event_id = str(item.get("id", ""))
        if not re.fullmatch(r"[1-9]\d{0,19}", event_id) or event_id in seen:
            raise ValueError("missing or duplicate macro event identity")
        seen.add(event_id)
        timestamp = number(item.get("public_date"))
        if timestamp is None:
            raise ValueError("macro event has no valid timestamp")
        try:
            event_time = datetime.fromtimestamp(timestamp, SHANGHAI)
        except (OverflowError, OSError, ValueError):
            raise ValueError("macro event timestamp out of range") from None
        if not start <= event_time < end:
            continue  # API can include the next midnight; raw response retains it.
        title, country = _text(item.get("title")), _text(item.get("country"), 60)
        if not title or not country:
            raise ValueError("macro event title/country missing")
        actual = number(item.get("actual"))
        forecast = number(item.get("forecast"))
        previous = number(item.get("previous"))
        revised = number(item.get("revised"))
        status = "UPCOMING" if event_time > observed_at else ("REPORTED" if actual is not None else "PENDING")
        metadata = {
            "schema_version": SCHEMA_VERSION, "provider_event_id": event_id,
            "event_time": event_time.isoformat(), "country": country,
            "country_id": _text(item.get("country_id"), 16),
            "reference_period": _text(item.get("observation_date"), 40),
            "indicator": _text(item.get("event")), "ticker": _text(item.get("wscn_ticker"), 50),
            "unit": _text(item.get("unit"), 50), "quantity": _text(item.get("quantity"), 50),
            "period": _text(item.get("period"), 40), "importance": number(item.get("importance")),
            "actual": actual, "forecast": forecast, "previous": previous,
            "revised_previous": revised, "revision_available": revised is not None,
            "event_status": status, "source_endpoint": ENDPOINT, "raw_sha256": digest,
            "source_url": _source_url(item.get("uri")),
            "original_release_verified": False, "full_vintage_history": False,
            "revision_semantics": "PROVIDER_PREVIOUS_AND_REVISED_SEPARATE_NOT_AN_OFFICIAL_VINTAGE",
        }
        display = lambda value: "未提供" if value is None else str(value)
        indicator_label = metadata["indicator"] or title
        prev_part = f"前值：{display(previous)}（原接口前值：{display(previous)}" + (
            f"，修订前值：{display(revised)}）" if revised is not None else "）"
        )
        parts = [
            f"国家/地区：{country}",
            f"指标：{indicator_label}",
            f"今值：{display(actual)}",
            f"预测值：{display(forecast)}",
            prev_part,
            f"重要性：{display(metadata['importance'])}",
        ]
        if metadata["reference_period"]:
            parts.append(f"报告期：{metadata['reference_period']}")
        if metadata["unit"]:
            parts.append(f"原单位标签：{metadata['unit']}")
        if metadata["quantity"]:
            parts.append(f"原数量级标签：{metadata['quantity']}（未换算）")
        body = " | ".join(parts)
        summary = (f"国家/地区：{country} | 指标：{indicator_label} | 今值：{display(actual)} | "
                   f"预测值：{display(forecast)} | 前值：{display(previous)} | 重要性：{display(metadata['importance'])}")
        metadata["summary"] = summary
        yield {"source_item_id": "wscn-event-" + event_id, "document_type": "macro_calendar",
               "title": title, "body": body, "summary": summary, "source_url": _source_url(item.get("uri")),
               "source_name": "华尔街见闻财经日历", "published_at": event_time.isoformat(),
               "observed_at": observed_at.isoformat(), "metadata": metadata,
               "version_metadata": {k: v for k, v in metadata.items() if k != "raw_sha256"}}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def refresh_macro_calendar(day: str | None = None) -> dict:
    """One bounded request, no retries; same free endpoint as macro_info_ws."""
    day = day or datetime.now(SHANGHAI).strftime("%Y%m%d")
    start, end = day_bounds(day)
    url = ENDPOINT + "?" + urllib.parse.urlencode(
        {"start": int(start.timestamp()), "end": int(end.timestamp())})
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=20) as response:
        raw = response.read(MAX_BYTES + 1)
    observed_at = datetime.now(timezone.utc)
    result = persist_source_documents("akshare", "macro_calendar", day,
                                      iter_documents(raw, day, observed_at), raw)
    return {**result, "observation_schema": SCHEMA_VERSION, "original_release_verified": False}


def observations_at(conn, cutoff: datetime, *, countries=(), terms=(), limit=4) -> dict:
    """Read an immutable observed version, never today's revised document body.

    A release must have both occurred and been captured by the cutoff. This
    deliberately excludes historical rows first downloaded today. It cannot
    recover original publications, revisions before collection, or missing days.
    """
    if cutoff.tzinfo is None or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("bounded macro query requires an aware cutoff")
    rows = conn.execute("""SELECT v.id version_id,v.document_id,v.captured_at,v.title,
                         v.metadata_json FROM source_document_versions v
                         JOIN source_documents d ON d.id=v.document_id
                         WHERE d.document_type='macro_calendar' ORDER BY v.id DESC LIMIT 10001""").fetchall()
    documents, invalid_documents = {}, set()
    for row in rows[:10000]:
        try:
            captured = datetime.fromisoformat(row["captured_at"].replace("Z", "+00:00"))
            if captured.tzinfo is None:
                raise ValueError("missing capture timezone")
        except (ValueError, TypeError, AttributeError):
            invalid_documents.add(row["document_id"])
            continue
        if captured <= cutoff:
            rank = (captured, row["version_id"])
            previous = documents.get(row["document_id"])
            if previous is None or rank > previous[0]:
                documents[row["document_id"]] = (rank, row)
    selected, legacy, invalid = {}, 0, len(invalid_documents)
    for rank, row in documents.values():
        if row["document_id"] in invalid_documents:
            continue
        try:
            meta = json.loads(row["metadata_json"])
            if not isinstance(meta, dict) or meta.get("schema_version") != SCHEMA_VERSION:
                legacy += 1
                continue
            released = datetime.fromisoformat(meta["event_time"].replace("Z", "+00:00"))
            if released.tzinfo is None:
                raise ValueError("missing timezone")
            identity = meta["provider_event_id"]
            if not isinstance(identity, str) or not re.fullmatch(r"[1-9]\d{0,19}", identity):
                raise ValueError("invalid event identity")
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid += 1
            continue
        previous = selected.get(identity)
        if previous is None or rank > previous[0]:
            selected[identity] = (rank, released, {
                "document_id": row["document_id"], "version_id": row["version_id"],
                "title": row["title"], "captured_at": row["captured_at"],
                "event_time": meta["event_time"], "source_url": _source_url(meta.get("source_url")),
                "fields": {key: meta.get(key) for key in (
                    "country", "reference_period", "actual", "forecast", "previous", "revised_previous",
                    "unit", "quantity", "revision_available", "event_status")},
                "original_release_verified": False, "full_vintage_history": False,
            })
    # Choose the latest observed version BEFORE checking whether its value is
    # usable. A withdrawn/rescheduled release must not revive an older value.
    eligible = [item for item in selected.values()
                if item[1] <= cutoff and item[2]["fields"].get("event_status") == "REPORTED"
                and number(item[2]["fields"].get("actual")) is not None
                and (not countries or item[2]["fields"].get("country") in countries)
                and (not terms or any(term.casefold() in item[2]["title"].casefold() for term in terms))]
    ordered = sorted(eligible, key=lambda item: (item[1], item[0]), reverse=True)
    return {"rows": [item[2] for item in ordered[:limit]] if len(rows) <= 10000 else [], "cutoff": cutoff.isoformat(),
            "eligible_events": len(ordered), "legacy_versions_excluded": legacy,
            "country_filter": list(countries), "title_term_filter": list(terms),
            "invalid_versions_excluded": invalid, "scan_truncated": len(rows) > 10000,
            "warning": "仅使用截止时已采集的已发布事件；不是官方初值/vintage，不证明完整历史覆盖。"}
