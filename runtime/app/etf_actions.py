"""Strict, offline normalization of Eastmoney ETF corporate-action evidence.

This module performs no I/O and never promotes an aggregator's claim to verified
execution data.  Decimal strings preserve both cash units and split ratios.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit


class ActionParseError(ValueError):
    """The evidence cannot be normalized safely; do not partially book it."""


_DATE_HEADERS = {
    "权益登记日": "record_date", "权益登记日期": "record_date",
    "除息日": "ex_date", "除权日": "ex_date", "除权除息日": "ex_date",
    "分红发放日": "payment_date", "红利发放日": "payment_date",
    "分红支付日": "payment_date", "公告日": "announcement_date",
    "公告日期": "announcement_date", "拆分折算日": "reported_date",
    "拆分日": "reported_date", "折算日": "reported_date",
}
_EMPTY_MESSAGES = {"暂无分红信息", "暂无分红记录", "暂无拆分信息", "暂无拆分记录"}
_MISSING = {"", "--", "-", "暂无", "未知", "N/A", "null"}


def _clean(value: str) -> str:
    return re.sub(r"\s+", "", value).replace("（", "(").replace("）", ")")


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.title = [], []
        self.table, self.row, self.cell = None, None, None
        self.depth, self.hidden, self.in_title = 0, 0, False
        self.bad_structure = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
            return
        if self.hidden:
            return
        if tag == "title":
            self.in_title = True
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.table = []
        if self.depth != 1:
            return
        if tag == "tr":
            if self.row is not None:
                self.bad_structure = True
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            if self.cell is not None:
                self.bad_structure = True
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
            return
        if self.hidden:
            return
        if tag == "title":
            self.in_title = False
        if self.depth == 1:
            if tag in ("td", "th") and self.cell is not None:
                self.row.append("".join(self.cell))
                self.cell = None
            elif tag == "tr" and self.row is not None:
                if self.cell is not None:
                    self.bad_structure = True
                self.table.append(self.row)
                self.row = None
            elif tag == "table":
                if self.row is not None:
                    self.bad_structure = True
                self.tables.append(self.table)
                self.table = None
        if tag == "table":
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.hidden:
            return
        if self.in_title:
            self.title.append(data)
        if self.depth == 1 and self.cell is not None:
            self.cell.append(data)


def _day(value, field):
    value = _clean(value)
    if value in _MISSING:
        raise ActionParseError(f"MISSING_REQUIRED_FIELD:{field}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ActionParseError(f"INVALID_DATE:{field}")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ActionParseError(f"INVALID_DATE:{field}") from None


def _decimal(value, field):
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ActionParseError(f"INVALID_NUMBER:{field}") from None
    if not result.is_finite() or result <= 0:
        raise ActionParseError(f"INVALID_NUMBER:{field}")
    return result


def _decimal_text(value):
    return format(value.normalize(), "f")


def _cash(value, header):
    value, header = _clean(value), _clean(header)
    header_unit = 10 if "每10份" in header else 1 if "每份" in header else None
    # Accept a number only if the header supplies the unit. Never infer the unit
    # from the amount's size, and reject a body contradicting the header.
    match = re.fullmatch(r"(?:每(10)?份(?:派现金|派现|分红))?([0-9]+(?:\.[0-9]+)?)(元)?", value)
    if not match:
        raise ActionParseError("INVALID_CASH_AMOUNT")
    body_unit = (10 if match.group(1) else 1) if value.startswith("每") else None
    if body_unit and header_unit and body_unit != header_unit:
        raise ActionParseError("CONFLICTING_CASH_UNIT")
    unit = body_unit or header_unit
    if unit is None:
        raise ActionParseError("MISSING_CASH_UNIT")
    amount = _decimal(match.group(2), "cash_amount")
    return _decimal_text(amount / Decimal(unit)), _decimal_text(amount), unit


def _split(value):
    value = _clean(value).replace("：", ":")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?):([0-9]+(?:\.[0-9]+)?)", value)
    if not match:
        raise ActionParseError("INVALID_SPLIT_RATIO")
    before = _decimal(match.group(1), "split_before")
    after = _decimal(match.group(2), "split_after")
    return _decimal_text(after / before), _decimal_text(before), _decimal_text(after)


def _table_kind(headers):
    if any("拆分" in item or "折算比例" in item for item in headers):
        return "SPLIT"
    if any("分红" in item or item in ("权益登记日", "除息日") for item in headers):
        return "CASH_DIVIDEND"
    return None


def _validate_source(symbol, source_url, document_id, observed_at):
    if not isinstance(symbol, str) or not re.fullmatch(r"\d{6}", symbol):
        raise ActionParseError("INVALID_SYMBOL")
    try:
        url = urlsplit(source_url)
        valid = (url.scheme == "https" and url.hostname == "fundf10.eastmoney.com"
                 and url.path == f"/fhsp_{symbol}.html" and not url.query
                 and not url.fragment and not url.username and not url.password
                 and url.port in (None, 443))
    except (ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise ActionParseError("SOURCE_URL_SYMBOL_MISMATCH")
    if document_id is not None and (isinstance(document_id, bool) or not isinstance(document_id, int) or document_id <= 0):
        raise ActionParseError("INVALID_DOCUMENT_ID")
    if observed_at is not None:
        try:
            timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ActionParseError("INVALID_OBSERVED_AT") from None


def parse_eastmoney_actions(payload, symbol, source_url, document_id=None, observed_at=None):
    """Return unverified normalized actions from HTML or probe metadata tables.

    ``payload`` may be UTF-8/GB18030 bytes, HTML text, a list of tables, or the
    existing probe's ``{"tables": [...]}`` metadata. HTML identity is checked
    against the page title; tables alone cannot establish response identity.
    Missing announcement dates remain unknown, NOT equal to observed/ex date.
    Any malformed action aborts the entire parse, avoiding partial ledgers.
    """
    _validate_source(symbol, source_url, document_id, observed_at)
    identity = "SOURCE_URL_ONLY_UNVERIFIED"
    if isinstance(payload, (bytes, str)):
        if len(payload) > 5_000_000:
            raise ActionParseError("PAYLOAD_TOO_LARGE")
        if isinstance(payload, bytes):
            try:
                payload = payload.decode("utf-8-sig")
            except UnicodeDecodeError:
                try:
                    payload = payload.decode("gb18030")
                except UnicodeDecodeError:
                    raise ActionParseError("INVALID_HTML_ENCODING") from None
        reader = _Tables()
        reader.feed(payload)
        reader.close()
        title = _clean("".join(reader.title))
        if f"({symbol})" not in title or "分红送配" not in title:
            raise ActionParseError("RESPONSE_IDENTITY_NOT_CONFIRMED")
        if reader.bad_structure or reader.depth or reader.hidden:
            raise ActionParseError("MALFORMED_HTML_TABLE")
        tables = reader.tables
        identity = "PAGE_TITLE_MATCH"
    else:
        tables = payload.get("tables") if isinstance(payload, Mapping) else payload
    if not isinstance(tables, (list, tuple)) or len(tables) > 128:
        raise ActionParseError("INVALID_TABLES")

    actions, seen, sections = [], {}, {}
    for table_index, table in enumerate(tables):
        if not isinstance(table, (list, tuple)) or len(table) > 2048:
            raise ActionParseError("INVALID_TABLE")
        if not table:
            continue
        if any(not isinstance(row, (list, tuple)) or any(not isinstance(cell, str) for cell in row) for row in table):
            raise ActionParseError("INVALID_TABLE_CELL")
        headers = [_clean(item) for item in table[0]]
        kind = _table_kind(headers)
        if kind is None:
            continue
        # Some provider pages replace the complete schema with one colspan
        # message. Preserve that as an unverified absence claim, not an action.
        if len(table) == 1 and len(headers) == 1 and headers[0].rstrip("!！。") in _EMPTY_MESSAGES:
            counts = sections.setdefault(kind, {"rows": 0, "empty_claim": False})
            counts["empty_claim"] = True
            if counts["rows"]:
                raise ActionParseError("EMPTY_CLAIM_CONFLICTS_WITH_ACTIONS")
            continue
        fields = {}
        cash_header = None
        for index, header in enumerate(headers):
            field = _DATE_HEADERS.get(header)
            if "每10份分红" in header or "每份分红" in header or header in ("现金分红", "分红金额"):
                field, cash_header = "cash", header
            if header in ("拆分折算比例", "拆分比例", "折算比例"):
                field = "ratio"
            if header == "拆分类型":
                field = "split_type"
            if header == "年份":
                field = "year"
            if field:
                if field in fields:
                    raise ActionParseError("DUPLICATE_COLUMN")
                fields[field] = index
        required = {"record_date", "ex_date", "payment_date", "cash"} if kind == "CASH_DIVIDEND" else {"reported_date", "ratio"}
        if not required.issubset(fields):
            # Other unrelated HTML tables may mention dividends. A real action
            # schema (any date/amount/ratio column) may never be silently skipped.
            if fields or any(_clean(cell).rstrip("!！。") in _EMPTY_MESSAGES for cell in headers):
                raise ActionParseError("MISSING_REQUIRED_COLUMNS:" + kind)
            continue
        counts = sections.setdefault(kind, {"rows": 0, "empty_claim": False})
        for row_index, row in enumerate(table[1:], start=1):
            if len(row) == 1 and _clean(row[0]).rstrip("!！。") in _EMPTY_MESSAGES:
                counts["empty_claim"] = True
                continue
            if len(row) != len(headers):
                raise ActionParseError("ROW_COLUMN_COUNT_MISMATCH")
            if not row or all(_clean(cell) in _MISSING for cell in row):
                raise ActionParseError("EMPTY_ACTION_ROW")
            def value(field):
                return row[fields[field]]
            date_field = "ex_date" if kind == "CASH_DIVIDEND" else "reported_date"
            reported_date = _day(value(date_field), date_field)
            record = {
                "symbol": symbol, "action_type": kind,
                "record_date": None, "ex_date": reported_date if kind == "CASH_DIVIDEND" else None,
                "effective_date": None, "reported_date": reported_date,
                "reported_date_label": headers[fields[date_field]],
                "reported_date_semantics": "EX_DATE" if kind == "CASH_DIVIDEND" else "PROVIDER_SPLIT_CONVERSION_DATE_NOT_EX_DATE",
                "payment_date": None, "announcement_date": None,
                "per_share_cash": None, "split_ratio": None,
                "source": "eastmoney", "source_role": "SECONDARY_AGGREGATOR",
                "source_url": source_url, "document_id": document_id,
                "observed_at": observed_at, "identity_status": identity,
                "verification_status": "PROVIDER_REPORTED",
                "independent_verification": "NOT_COMPLETE", "execution_ready": False,
                "evidence_locator": {"table_index": table_index, "row_index": row_index},
                "raw_row": list(row), "missing_fields": [],
            }
            if "announcement_date" in fields:
                record["announcement_date"] = _day(value("announcement_date"), "announcement_date")
            else:
                record["missing_fields"].append("announcement_date")
            if "year" in fields and _clean(value("year")) not in (reported_date[:4], reported_date[:4] + "年"):
                raise ActionParseError("YEAR_DATE_CONFLICT")
            if kind == "CASH_DIVIDEND":
                record["record_date"] = _day(value("record_date"), "record_date")
                record["payment_date"] = _day(value("payment_date"), "payment_date")
                cash, quoted, unit = _cash(value("cash"), cash_header)
                record.update(per_share_cash=cash, quoted_cash_amount=quoted,
                              quoted_cash_unit_shares=unit, currency="CNY",
                              cash_basis="GROSS_PROVIDER_REPORTED_TAX_NOT_VERIFIED")
                if not record["record_date"] <= record["ex_date"] <= record["payment_date"]:
                    raise ActionParseError("CONFLICTING_DIVIDEND_DATES")
                if record["announcement_date"] and record["announcement_date"] > record["record_date"]:
                    raise ActionParseError("ANNOUNCEMENT_AFTER_RECORD_DATE")
            else:
                ratio, before, after = _split(value("ratio"))
                record.update(split_ratio=ratio, split_before=before, split_after=after,
                              split_type=_clean(value("split_type")) if "split_type" in fields else None,
                              split_ratio_definition="NEW_SHARES_PER_OLD_SHARE")
                record["missing_fields"].extend(["ex_date", "effective_date"])
                if record["announcement_date"] and record["announcement_date"] > reported_date:
                    raise ActionParseError("ANNOUNCEMENT_AFTER_REPORTED_DATE")
            key = (kind, reported_date)
            comparable = {k: v for k, v in record.items() if k not in ("evidence_locator", "raw_row")}
            if key in seen:
                if seen[key] != comparable:
                    raise ActionParseError("CONFLICTING_DUPLICATE_ACTION")
                raise ActionParseError("DUPLICATE_ACTION_REQUIRES_REVIEW")
            seen[key] = comparable
            actions.append(record)
            counts["rows"] += 1
        if counts["empty_claim"] and counts["rows"]:
            raise ActionParseError("EMPTY_CLAIM_CONFLICTS_WITH_ACTIONS")

    warnings = ["AGGREGATOR_NOT_INDEPENDENTLY_VERIFIED", "FULL_HISTORY_COVERAGE_NOT_ESTABLISHED"]
    if identity != "PAGE_TITLE_MATCH":
        warnings.append("RESPONSE_IDENTITY_NOT_CONFIRMED_FROM_TABLES")
    if observed_at is None:
        warnings.append("OBSERVED_AT_NOT_SUPPLIED")
    if any("announcement_date" in row["missing_fields"] for row in actions):
        warnings.append("ANNOUNCEMENT_DATES_MISSING_NO_POINT_IN_TIME_SIGNALS")
    if any(row["action_type"] == "SPLIT" for row in actions):
        warnings.append("SPLIT_EX_AND_EFFECTIVE_DATES_UNKNOWN_REQUIRE_PRIMARY_EVIDENCE")
    if not sections:
        warnings.append("NO_ACTION_SCHEMA_FOUND")
    elif len(sections) < 2:
        warnings.append("ACTION_SECTION_MISSING")
    for section in sections.values():
        if not section["rows"]:
            warnings.append("EMPTY_TABLE_IS_NOT_VERIFIED_NO_ACTIONS")
    return {
        "symbol": symbol, "source": "eastmoney", "source_url": source_url,
        "document_id": document_id, "observed_at": observed_at,
        "identity_status": identity, "verification_status": "PROVIDER_REPORTED",
        "coverage_status": "ONE_DOCUMENT_ONLY_NOT_COMPLETE_HISTORY",
        "execution_ready": False, "verified_no_actions": False,
        "parser_version": "eastmoney-etf-actions-v2",
        "actions": sorted(actions, key=lambda row: (row["reported_date"], row["action_type"])),
        "sections": sections, "warnings": list(dict.fromkeys(warnings)),
    }
