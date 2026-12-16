"""Filings & Institutional Research Unified CLI & Proxy Engine (v1.0).

Provides:
1. Canonical cross-market symbol normalization (CN / HK / US / TW / KR / JP) with strict single-symbol guard.
2. Anti-scrape CLI flag & pagination/metric guards (rejects bulk flags, page > 3, > 8 metrics with exit code 2).
3. 5 orthogonal command groups (`filing`, `research`, `series`, `consensus`, `quota`) proxying cleanly
   through `app.data_backend_client` (carrying authenticated account token + `X-Rooftop-Device-Id`).
4. Standardized HTTP status / exit code mapping (`0 / 2 / 3 / 4 / 42 / 50`) and stop-on-429 envelope
   (`agent_action: "STOP_AND_SUMMARIZE"`).
5. Clean JSON (`--format json`) and Markdown (`--format md`) rendering with provenance and quota footer.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlencode

from . import data_backend_client

# ============================================================================
# Exit Codes & Guards
# ============================================================================

EXIT_OK = 0
EXIT_INVALID_ARGS = 2
EXIT_UNAUTHORIZED = 3
EXIT_NOT_FOUND = 4
EXIT_RATE_LIMITED = 42
EXIT_BACKEND_UNAVAILABLE = 50

MAX_PAGE = 3
MAX_METRICS = 8
DEFAULT_MAX_CHARS = 6000
MAX_ALLOWED_CHARS = 20000

FORBIDDEN_BULK_FLAGS = frozenset(
    {
        "--all",
        "--symbols-file",
        "--export-all",
        "--export-csv-all",
        "--full-text",
        "--raw-pdf-bulk",
        "--dump",
    }
)

FORBIDDEN_BULK_PARAM_KEYS = frozenset(
    {
        "all",
        "symbols_file",
        "export_all",
        "export_csv_all",
        "full_text",
        "raw_pdf_bulk",
        "dump",
    }
)

VALID_PERIOD_TYPES = ("annual", "quarterly", "all")
VALID_BASES = ("calendar", "fiscal")
VALID_FILING_SECTIONS = (
    "highlights",
    "mda",
    "segment_revenue",
    "guidance",
    "risk_factors",
    "balance_sheet",
    "income_statement",
    "cashflow",
    "inventory_notes",
    "capex_notes",
)
VALID_RESEARCH_READ_MODES = ("summary", "key_tables", "section")
VALID_SERIES_FREQS = ("D", "W", "M", "Q", "Y")
CLI_COMMAND_GROUPS = ("filing", "research", "series", "consensus", "quota")

FILINGS_RESEARCH_ACTIONS = (
    "filing_list",
    "filing_summary",
    "filing_metrics",
    "filing_section",
    "filing_search",
    "research_search",
    "research_read",
    "series_search",
    "series_get",
    "consensus_timeline",
    "quota_status",
)

HTTP_ROUTE_TO_ACTION: Dict[str, str] = {
    "/api/filings/list": "filing_list",
    "/api/filings/summary": "filing_summary",
    "/api/filings/metrics": "filing_metrics",
    "/api/filings/section": "filing_section",
    "/api/filings/search": "filing_search",
    "/api/research/search": "research_search",
    "/api/research/read": "research_read",
    "/api/series/search": "series_search",
    "/api/series/get": "series_get",
    "/api/consensus/timeline": "consensus_timeline",
    "/api/quota/status": "quota_status",
}


class CliValidationError(ValueError):
    """Structured client-side argument/policy validation error (exit code 2 / HTTP 400)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INVALID_ARGUMENT",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = str(message)
        self.code = str(code or "INVALID_ARGUMENT")
        self.extra = dict(extra or {})

    def to_payload(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "ok": False,
            "code": self.code,
            "error": self.code,
            "message": self.message,
            "http_status": 400,
            "exit_code": EXIT_INVALID_ARGS,
        }
        out.update(self.extra)
        return out


# ============================================================================
# Canonical Symbol Normalizer (CN / HK / US / TW / KR / JP)
# ============================================================================

_MULTI_SEP_RE = re.compile(r"[,;|\s]")
_SIX_DIGIT_RE = re.compile(r"^\d{6}$")
_FIVE_DIGIT_RE = re.compile(r"^\d{5}$")
_HK_DIGITS_RE = re.compile(r"^\d{1,5}$")
_KR_DIGITS_RE = re.compile(r"^\d{1,6}$")
_TW_CODE_RE = re.compile(r"^[0-9A-Z]{4,6}$")
_JP_CODE_RE = re.compile(r"^[0-9A-Z]{4,5}$")
_US_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.-]{0,11}$")

_EXCHANGE_SUFFIXES = frozenset(
    {
        "SH",
        "SS",
        "SHSE",
        "SSE",
        "SZ",
        "SZSE",
        "BJ",
        "BJSE",
        "HK",
        "HKEX",
        "TW",
        "TWO",
        "TWSE",
        "KR",
        "KS",
        "KQ",
        "KRX",
        "JP",
        "T",
        "TYO",
        "TSE",
        "US",
    }
)


def _cn_exchange_for_six_digits(code: str) -> Optional[str]:
    if code.startswith(("4", "8", "920")):
        return "BJSE"
    if code.startswith(("6", "9")):
        return "SHSE"
    if code.startswith(("0", "2", "3")):
        return "SZSE"
    return None


def canonicalize_symbol(raw: Any) -> str:
    """Normalize a single cross-market ticker into RoofTop canonical `<MKT>.<CODE>` format.

    Examples:
        - `600519` / `600519.SH` -> `SHSE.600519`
        - `000001` / `000001.SZ` -> `SZSE.000001`
        - `430047` / `830799` -> `BJSE.430047` / `BJSE.830799`
        - `00700` / `0700.HK` / `HK.00700` -> `HK.00700`
        - `2330.TW` / `TW.2330` -> `TW.2330`
        - `000660.KR` / `000660.KS` / `KR.000660` -> `KR.000660`
        - `8035.JP` / `8035.T` / `JP.8035` -> `JP.8035`
        - `MU` / `US.MU` / `NVDA` -> `US.MU` / `US.NVDA`

    Raises `ValueError` (specifically `CliValidationError`) on empty or multi-symbol inputs.
    """
    if raw is None:
        raise CliValidationError("symbol 不能为空", code="INVALID_SYMBOL")
    s = str(raw).strip()
    if not s:
        raise CliValidationError("symbol 不能为空", code="INVALID_SYMBOL")
    if _MULTI_SEP_RE.search(s):
        raise CliValidationError(
            f"每次仅支持单个标的代码，禁止多标的批量查询: {raw!r}",
            code="MULTI_SYMBOL_NOT_ALLOWED",
        )

    up = s.upper()

    # 1. Explicit prefix: `<MKT>.<CODE>`
    if "." in up:
        prefix, rest = up.split(".", 1)
        if prefix in ("SHSE", "SSE", "SH"):
            if not _SIX_DIGIT_RE.match(rest):
                raise CliValidationError(f"无效的沪市 A 股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"SHSE.{rest}"
        if prefix in ("SZSE", "SZ"):
            if not _SIX_DIGIT_RE.match(rest):
                raise CliValidationError(f"无效的深市 A 股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"SZSE.{rest}"
        if prefix in ("BJSE", "BJ"):
            if not _SIX_DIGIT_RE.match(rest):
                raise CliValidationError(f"无效的北交所代码: {raw!r}", code="INVALID_SYMBOL")
            return f"BJSE.{rest}"
        if prefix in ("HK", "HKEX"):
            if not _HK_DIGITS_RE.match(rest):
                raise CliValidationError(f"无效的港股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"HK.{rest.zfill(5)}"
        if prefix in ("TW", "TWSE"):
            if not _TW_CODE_RE.match(rest):
                raise CliValidationError(f"无效的台股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"TW.{rest}"
        if prefix in ("KR", "KRX"):
            if not _KR_DIGITS_RE.match(rest):
                raise CliValidationError(f"无效的韩股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"KR.{rest.zfill(6)}"
        if prefix in ("JP", "TSE"):
            if not _JP_CODE_RE.match(rest):
                raise CliValidationError(f"无效的日股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"JP.{rest}"
        if prefix == "US":
            if not _US_TICKER_RE.match(rest):
                raise CliValidationError(f"无效的美股代码: {raw!r}", code="INVALID_SYMBOL")
            return f"US.{rest}"

        # 2. Explicit suffix: `<CODE>.<MKT>`
        head, suffix = up.rsplit(".", 1)
        if suffix in _EXCHANGE_SUFFIXES:
            if suffix in ("SH", "SS", "SHSE", "SSE"):
                if not _SIX_DIGIT_RE.match(head):
                    raise CliValidationError(f"无效的沪市 A 股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"SHSE.{head}"
            if suffix in ("SZ", "SZSE"):
                if not _SIX_DIGIT_RE.match(head):
                    raise CliValidationError(f"无效的深市 A 股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"SZSE.{head}"
            if suffix in ("BJ", "BJSE"):
                if not _SIX_DIGIT_RE.match(head):
                    raise CliValidationError(f"无效的北交所代码: {raw!r}", code="INVALID_SYMBOL")
                return f"BJSE.{head}"
            if suffix in ("HK", "HKEX"):
                if not _HK_DIGITS_RE.match(head):
                    raise CliValidationError(f"无效的港股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"HK.{head.zfill(5)}"
            if suffix in ("TW", "TWO", "TWSE"):
                if not _TW_CODE_RE.match(head):
                    raise CliValidationError(f"无效的台股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"TW.{head}"
            if suffix in ("KR", "KS", "KQ", "KRX"):
                if not _KR_DIGITS_RE.match(head):
                    raise CliValidationError(f"无效的韩股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"KR.{head.zfill(6)}"
            if suffix in ("JP", "T", "TYO", "TSE"):
                if not _JP_CODE_RE.match(head):
                    raise CliValidationError(f"无效的日股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"JP.{head}"
            if suffix == "US":
                if not _US_TICKER_RE.match(head):
                    raise CliValidationError(f"无效的美股代码: {raw!r}", code="INVALID_SYMBOL")
                return f"US.{head}"

        # 3. Dotted US share class ticker like `BRK.B`, `BF.B`
        if _US_TICKER_RE.match(up):
            return f"US.{up}"
        raise CliValidationError(f"无法识别的标的代码: {raw!r}", code="INVALID_SYMBOL")

    # 4. Bare code without dot
    if _SIX_DIGIT_RE.match(up):
        exch = _cn_exchange_for_six_digits(up)
        if exch:
            return f"{exch}.{up}"
        raise CliValidationError(f"无法识别的 6 位数字代码（请附市场后缀）: {raw!r}", code="INVALID_SYMBOL")

    if _FIVE_DIGIT_RE.match(up):
        return f"HK.{up}"

    if _US_TICKER_RE.match(up):
        return f"US.{up}"

    raise CliValidationError(
        f"无法识别或缺少市场标识的标的代码: {raw!r}（示例: 600519, 00700, 2330.TW, 000660.KR, 8035.JP, MU）",
        code="INVALID_SYMBOL",
    )


# ============================================================================
# Anti-Scrape & Argument Validators
# ============================================================================


def detect_forbidden_bulk_flag(argv: Sequence[str]) -> Optional[str]:
    """Return the first forbidden bulk/export flag found in raw CLI argv, or None."""
    for token in argv:
        tok = str(token or "").strip()
        if not tok.startswith("--"):
            continue
        flag_name = tok.split("=", 1)[0].lower()
        if flag_name in FORBIDDEN_BULK_FLAGS:
            return flag_name
    return None


def check_forbidden_bulk_params(params: Mapping[str, Any]) -> None:
    """Reject forbidden bulk/export parameters passed via MCP or HTTP."""
    for key in FORBIDDEN_BULK_PARAM_KEYS:
        val = params.get(key)
        if val is None or val is False or val == "" or val == 0:
            continue
        if isinstance(val, str) and val.strip().lower() in ("", "0", "false", "no"):
            continue
        flag = "--" + key.replace("_", "-")
        raise CliValidationError(
            f"禁止使用批量抓取或全量导出参数: {flag}（仅允许按单标的/有限分页增量查阅）",
            code="FORBIDDEN_BULK_FLAG",
            extra={"flag": flag},
        )


def validate_page(raw_page: Any, *, default: int = 1, max_page: int = MAX_PAGE) -> int:
    if raw_page is None or raw_page == "":
        return default
    try:
        page = int(raw_page)
    except (TypeError, ValueError):
        raise CliValidationError(f"page 必须为正整数，收到: {raw_page!r}", code="INVALID_PAGINATION") from None
    if page < 1 or page > max_page:
        raise CliValidationError(
            f"page 必须在 1..{max_page} 范围内（禁止深度翻页抓取），收到: {page}",
            code="PAGINATION_LIMIT_EXCEEDED",
            extra={"max_page": max_page},
        )
    return page


def validate_int_range(
    raw_val: Any,
    field_name: str,
    *,
    default: int,
    minimum: int = 1,
    maximum: int = 50,
) -> int:
    if raw_val is None or raw_val == "":
        return default
    try:
        val = int(raw_val)
    except (TypeError, ValueError):
        raise CliValidationError(f"{field_name} 必须为整数，收到: {raw_val!r}", code="INVALID_ARGUMENT") from None
    if val < minimum or val > maximum:
        raise CliValidationError(
            f"{field_name} 必须在 {minimum}..{maximum} 范围内，收到: {val}",
            code="INVALID_ARGUMENT",
        )
    return val


def validate_metrics(raw_metrics: Any, *, max_metrics: int = MAX_METRICS) -> List[str]:
    if isinstance(raw_metrics, (list, tuple)):
        items = [str(x).strip() for x in raw_metrics if str(x or "").strip()]
    elif isinstance(raw_metrics, str):
        items = [x.strip() for x in raw_metrics.split(",") if x.strip()]
    else:
        items = []

    deduped: List[str] = []
    seen = set()
    for item in items:
        if item not in seen:
            seen.add(item)
            deduped.append(item)

    if not deduped:
        raise CliValidationError("metrics 不能为空，至少指定 1 个财务指标", code="INVALID_ARGUMENT")
    if len(deduped) > max_metrics:
        raise CliValidationError(
            f"单次最多查询 {max_metrics} 个财务指标（当前 {len(deduped)} 个）",
            code="TOO_MANY_METRICS",
            extra={"max_metrics": max_metrics, "received_count": len(deduped)},
        )
    return deduped


def validate_single_id(raw_val: Any, field_name: str) -> str:
    s = str(raw_val or "").strip()
    if not s:
        raise CliValidationError(f"{field_name} 不能为空", code="INVALID_ARGUMENT")
    if _MULTI_SEP_RE.search(s):
        raise CliValidationError(
            f"{field_name} 每次仅支持单个标识，禁止逗号分隔批量查询: {raw_val!r}",
            code="INVALID_ARGUMENT",
        )
    return s


def validate_non_empty_text(raw_val: Any, field_name: str, *, max_len: int = 1000) -> str:
    s = str(raw_val or "").strip()
    if not s:
        raise CliValidationError(f"{field_name} 不能为空", code="INVALID_ARGUMENT")
    if len(s) > max_len:
        raise CliValidationError(f"{field_name} 长度不能超过 {max_len} 字符", code="INVALID_ARGUMENT")
    return s


def _normalize_csv_list(raw_val: Any) -> Optional[str]:
    if raw_val is None:
        return None
    if isinstance(raw_val, (list, tuple)):
        items = [str(x).strip() for x in raw_val if str(x or "").strip()]
    else:
        items = [x.strip() for x in str(raw_val).split(",") if x.strip()]
    return ",".join(items) if items else None


def _get_param(params: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in params and params[k] is not None and params[k] != "":
            return params[k]
    return default


# ============================================================================
# Backend Passthrough & Standardized Status / Exit-Code Mapping
# ============================================================================


def _lookup_header(headers: Mapping[str, str], target: str) -> Optional[str]:
    low = target.lower()
    for k, v in headers.items():
        if str(k).lower() == low:
            return str(v)
    return None


def _parse_retry_after(raw: Any) -> Optional[int]:
    if raw is None or raw == "":
        return None
    try:
        val = int(float(str(raw).strip()))
        return max(1, val)
    except (TypeError, ValueError):
        return None


def _normalize_backend_response(
    status_code: int,
    raw_payload: Any,
    resp_headers: Mapping[str, str],
) -> Tuple[Dict[str, Any], int, Dict[str, str], int]:
    """Convert raw backend `(status, payload, headers)` into `(payload, http_status, extra_headers, exit_code)`."""
    body: Dict[str, Any] = dict(raw_payload) if isinstance(raw_payload, dict) else {"data": raw_payload}
    extra_headers: Dict[str, str] = {}

    if 200 <= status_code < 300:
        body.setdefault("ok", True)
        return body, status_code, extra_headers, EXIT_OK

    if status_code == 429:
        retry_hdr = _lookup_header(resp_headers, "Retry-After")
        retry_sec = _parse_retry_after(body.get("retry_after_seconds"))
        if retry_sec is None:
            retry_sec = _parse_retry_after(retry_hdr)
        if retry_sec is not None:
            body["retry_after_seconds"] = retry_sec
            extra_headers["Retry-After"] = str(retry_sec)
        elif retry_hdr:
            extra_headers["Retry-After"] = retry_hdr
        body["ok"] = False
        body["http_status"] = 429
        body.setdefault("code", str(body.get("error") or "RATE_LIMIT_OR_QUOTA_EXCEEDED"))
        body.setdefault("error", str(body.get("code") or "RATE_LIMIT_OR_QUOTA_EXCEEDED"))
        body["agent_action"] = str(body.get("agent_action") or "STOP_AND_SUMMARIZE")
        body.setdefault(
            "message",
            "触发频控或今日配额已耗尽，请立即停止重试并基于已获取信息总结回答。",
        )
        body["exit_code"] = EXIT_RATE_LIMITED
        return body, 429, extra_headers, EXIT_RATE_LIMITED

    if status_code in (400, 422):
        body["ok"] = False
        body["http_status"] = status_code
        body.setdefault("code", str(body.get("error") or "INVALID_ARGUMENT"))
        body.setdefault("error", str(body.get("code") or "INVALID_ARGUMENT"))
        body["exit_code"] = EXIT_INVALID_ARGS
        return body, status_code, extra_headers, EXIT_INVALID_ARGS

    if status_code in (401, 402, 403):
        body["ok"] = False
        body["http_status"] = status_code
        body.setdefault("code", str(body.get("error") or "UNAUTHORIZED"))
        body.setdefault("error", str(body.get("code") or "UNAUTHORIZED"))
        body.setdefault("message", "未登录或当前账号无权限访问该数据接口。")
        body["exit_code"] = EXIT_UNAUTHORIZED
        return body, status_code, extra_headers, EXIT_UNAUTHORIZED

    if status_code == 404:
        body["ok"] = False
        body["http_status"] = 404
        body.setdefault("code", str(body.get("error") or "NOT_FOUND"))
        body.setdefault("error", str(body.get("code") or "NOT_FOUND"))
        body.setdefault("message", "未找到请求的财报、研报或指标序列。")
        body["exit_code"] = EXIT_NOT_FOUND
        return body, 404, extra_headers, EXIT_NOT_FOUND

    body["ok"] = False
    body["http_status"] = status_code
    body.setdefault("code", str(body.get("error") or "BACKEND_UNAVAILABLE"))
    body.setdefault("error", str(body.get("code") or "BACKEND_UNAVAILABLE"))
    body.setdefault("message", f"数据服务暂时不可用（HTTP {status_code}）。")
    body["exit_code"] = EXIT_BACKEND_UNAVAILABLE
    return body, status_code, extra_headers, EXIT_BACKEND_UNAVAILABLE


def call_backend_endpoint(
    backend_path: str,
    query_params: Optional[Dict[str, Any]] = None,
    *,
    timeout: float = 30.0,
) -> Tuple[Dict[str, Any], int, Dict[str, str], int]:
    """Proxy a GET request through `app.data_backend_client.request_raw` with auth + `X-Rooftop-Device-Id`."""
    clean_qs = {k: str(v) for k, v in (query_params or {}).items() if v is not None and str(v) != ""}
    full_path = f"{backend_path}?{urlencode(clean_qs)}" if clean_qs else backend_path
    try:
        status_code, payload, resp_headers = data_backend_client.request_raw(
            full_path,
            timeout=timeout,
            extra_headers={"X-Rooftop-Device-Id": data_backend_client.get_device_id()},
        )
    except data_backend_client.BackendError as exc:
        code = str(getattr(exc, "code", "") or "BACKEND_UNAVAILABLE")
        if code in ("HTTP_401", "HTTP_402", "HTTP_403", "MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED", "TRIAL_EXPIRED_ACCOUNT_DELETED"):
            http_st = 403 if code == "HTTP_403" else 401
            return (
                {
                    "ok": False,
                    "code": code,
                    "error": code,
                    "message": str(exc),
                    "http_status": http_st,
                    "exit_code": EXIT_UNAUTHORIZED,
                },
                http_st,
                {},
                EXIT_UNAUTHORIZED,
            )
        return (
            {
                "ok": False,
                "code": code,
                "error": code,
                "message": str(exc),
                "http_status": 503,
                "exit_code": EXIT_BACKEND_UNAVAILABLE,
            },
            503,
            {},
            EXIT_BACKEND_UNAVAILABLE,
        )
    except Exception as exc:
        return (
            {
                "ok": False,
                "code": "BACKEND_UNAVAILABLE",
                "error": "BACKEND_UNAVAILABLE",
                "message": f"数据服务连接失败: {exc}",
                "http_status": 503,
                "exit_code": EXIT_BACKEND_UNAVAILABLE,
            },
            503,
            {},
            EXIT_BACKEND_UNAVAILABLE,
        )

    return _normalize_backend_response(status_code, payload, resp_headers)


# ============================================================================
# Unified 11-Action Dispatcher (CLI + Sidecar HTTP + MCP Finance Library)
# ============================================================================


def execute_action(
    action: str,
    params: Optional[Mapping[str, Any]] = None,
    *,
    timeout: float = 30.0,
) -> Tuple[Dict[str, Any], int, Dict[str, str], int]:
    """Validate parameters and dispatch one of the 11 filings/research/series/consensus/quota actions."""
    act = str(action or "").strip().lower()
    p: Mapping[str, Any] = params if isinstance(params, Mapping) else {}

    try:
        check_forbidden_bulk_params(p)

        if act == "filing_list":
            symbol = canonicalize_symbol(_get_param(p, "symbol"))
            period_type = str(_get_param(p, "period_type", "period-type", default="all")).strip().lower()
            if period_type not in VALID_PERIOD_TYPES:
                raise CliValidationError(
                    f"period_type 无效: {period_type!r}（可选: {', '.join(VALID_PERIOD_TYPES)}）",
                    code="INVALID_ARGUMENT",
                )
            limit = validate_int_range(_get_param(p, "limit"), "limit", default=10, minimum=1, maximum=50)
            page = validate_page(_get_param(p, "page"), default=1)
            qs = {
                "symbol": symbol,
                "period_type": period_type,
                "from": _get_param(p, "from", "from_period", "start"),
                "to": _get_param(p, "to", "to_period", "end"),
                "limit": limit,
                "page": page,
            }
            return call_backend_endpoint("/v1/filings/list", qs, timeout=timeout)

        if act == "filing_summary":
            symbol = canonicalize_symbol(_get_param(p, "symbol"))
            period = validate_single_id(_get_param(p, "period"), "period")
            basis = str(_get_param(p, "basis", default="calendar")).strip().lower()
            if basis not in VALID_BASES:
                raise CliValidationError(
                    f"basis 无效: {basis!r}（可选: {', '.join(VALID_BASES)}）",
                    code="INVALID_ARGUMENT",
                )
            qs = {"symbol": symbol, "period": period, "basis": basis}
            return call_backend_endpoint("/v1/filings/summary", qs, timeout=timeout)

        if act == "filing_metrics":
            symbol = canonicalize_symbol(_get_param(p, "symbol"))
            metrics = validate_metrics(_get_param(p, "metrics"))
            basis = str(_get_param(p, "basis", default="calendar")).strip().lower()
            if basis not in VALID_BASES:
                raise CliValidationError(
                    f"basis 无效: {basis!r}（可选: {', '.join(VALID_BASES)}）",
                    code="INVALID_ARGUMENT",
                )
            qs = {
                "symbol": symbol,
                "metrics": ",".join(metrics),
                "from": _get_param(p, "from", "from_period", "start"),
                "to": _get_param(p, "to", "to_period", "end"),
                "basis": basis,
            }
            return call_backend_endpoint("/v1/filings/metrics", qs, timeout=timeout)

        if act == "filing_section":
            doc_token = validate_single_id(_get_param(p, "doc_token", "doc-token"), "doc_token")
            section = str(_get_param(p, "section", default="")).strip().lower()
            if section not in VALID_FILING_SECTIONS:
                raise CliValidationError(
                    f"section 无效: {section!r}（可选: {', '.join(VALID_FILING_SECTIONS)}）",
                    code="INVALID_ARGUMENT",
                )
            max_chars = validate_int_range(
                _get_param(p, "max_chars", "max-chars"),
                "max_chars",
                default=DEFAULT_MAX_CHARS,
                minimum=100,
                maximum=MAX_ALLOWED_CHARS,
            )
            qs = {"doc_token": doc_token, "section": section, "max_chars": max_chars}
            return call_backend_endpoint("/v1/filings/section", qs, timeout=timeout)

        if act == "filing_search":
            symbol = canonicalize_symbol(_get_param(p, "symbol"))
            query = validate_non_empty_text(_get_param(p, "query", "q"), "query")
            top_k = validate_int_range(_get_param(p, "top_k", "top-k"), "top_k", default=5, minimum=1, maximum=20)
            qs = {
                "symbol": symbol,
                "query": query,
                "from": _get_param(p, "from", "from_period", "start"),
                "to": _get_param(p, "to", "to_period", "end"),
                "top_k": top_k,
            }
            return call_backend_endpoint("/v1/filings/search", qs, timeout=timeout)

        if act == "research_search":
            query = validate_non_empty_text(_get_param(p, "query", "q"), "query")
            limit = validate_int_range(_get_param(p, "limit"), "limit", default=10, minimum=1, maximum=50)
            page = validate_page(_get_param(p, "page"), default=1)
            qs = {
                "query": query,
                "institutions": _normalize_csv_list(_get_param(p, "institutions")),
                "industry": _get_param(p, "industry"),
                "from": _get_param(p, "from", "from_date", "start"),
                "to": _get_param(p, "to", "to_date", "end"),
                "limit": limit,
                "page": page,
            }
            return call_backend_endpoint("/v1/research/search", qs, timeout=timeout)

        if act == "research_read":
            doc_token = validate_single_id(_get_param(p, "doc_token", "doc-token"), "doc_token")
            mode = str(_get_param(p, "mode", default="summary")).strip().lower()
            if mode not in VALID_RESEARCH_READ_MODES:
                raise CliValidationError(
                    f"mode 无效: {mode!r}（可选: {', '.join(VALID_RESEARCH_READ_MODES)}）",
                    code="INVALID_ARGUMENT",
                )
            section = _get_param(p, "section")
            if section is not None:
                section = str(section).strip() or None
            max_chars = validate_int_range(
                _get_param(p, "max_chars", "max-chars"),
                "max_chars",
                default=DEFAULT_MAX_CHARS,
                minimum=100,
                maximum=MAX_ALLOWED_CHARS,
            )
            qs = {
                "doc_token": doc_token,
                "mode": mode,
                "section": section,
                "max_chars": max_chars,
            }
            return call_backend_endpoint("/v1/research/read", qs, timeout=timeout)

        if act == "series_search":
            query = validate_non_empty_text(_get_param(p, "query", "q"), "query")
            limit = validate_int_range(_get_param(p, "limit"), "limit", default=10, minimum=1, maximum=50)
            page = validate_page(_get_param(p, "page"), default=1)
            qs = {
                "query": query,
                "industry": _get_param(p, "industry"),
                "limit": limit,
                "page": page,
            }
            return call_backend_endpoint("/v1/institution-series/search", qs, timeout=timeout)

        if act == "series_get":
            series_id = validate_single_id(_get_param(p, "series_id", "series-id", "id"), "series_id")
            raw_freq = _get_param(p, "freq")
            freq = None
            if raw_freq is not None and str(raw_freq).strip():
                freq = str(raw_freq).strip().upper()
                if freq not in VALID_SERIES_FREQS:
                    raise CliValidationError(
                        f"freq 无效: {raw_freq!r}（可选: {', '.join(VALID_SERIES_FREQS)}）",
                        code="INVALID_ARGUMENT",
                    )
            qs = {
                "series_id": series_id,
                "from": _get_param(p, "from", "from_date", "start"),
                "to": _get_param(p, "to", "to_date", "end"),
                "freq": freq,
            }
            return call_backend_endpoint("/v1/institution-series/get", qs, timeout=timeout)

        if act == "consensus_timeline":
            topic = validate_non_empty_text(_get_param(p, "topic", "query", "q"), "topic")
            limit = validate_int_range(_get_param(p, "limit"), "limit", default=20, minimum=1, maximum=50)
            qs = {
                "topic": topic,
                "institutions": _normalize_csv_list(_get_param(p, "institutions")),
                "from": _get_param(p, "from", "from_date", "start"),
                "to": _get_param(p, "to", "to_date", "end"),
                "limit": limit,
            }
            return call_backend_endpoint("/v1/consensus/timeline", qs, timeout=timeout)

        if act == "quota_status":
            return call_backend_endpoint("/v1/quota/status", {}, timeout=timeout)

        raise CliValidationError(
            f"不支持的操作: {act!r}（可选: {', '.join(FILINGS_RESEARCH_ACTIONS)}）",
            code="UNKNOWN_ACTION",
        )
    except CliValidationError as exc:
        return exc.to_payload(), 400, {}, EXIT_INVALID_ARGS


def dispatch_http_query(
    route_path: str,
    query_dict: Mapping[str, Sequence[str]],
    *,
    timeout: float = 30.0,
) -> Tuple[Dict[str, Any], int, Dict[str, str]]:
    """Sidecar HTTP helper: map `/api/filings/*`, `/api/research/*`, `/api/series/*`, `/api/consensus/timeline`, `/api/quota/status`."""
    action = HTTP_ROUTE_TO_ACTION.get(route_path)
    if not action:
        return {"ok": False, "code": "NOT_FOUND", "error": "not found"}, 404, {}
    flat: Dict[str, Any] = {}
    for k, vals in query_dict.items():
        if vals:
            flat[str(k)] = vals[0]
    payload, http_status, extra_headers, _exit_code = execute_action(action, flat, timeout=timeout)
    return payload, http_status, extra_headers


# ============================================================================
# Markdown Renderer (`--format md`)
# ============================================================================


def _escape_md_cell(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, (dict, list)):
        text = json.dumps(val, ensure_ascii=False)
    else:
        text = str(val)
    text = text.replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()
    if len(text) > 160:
        text = text[:157] + "..."
    return text


def _render_md_table(rows: Sequence[Mapping[str, Any]], max_cols: int = 8) -> List[str]:
    if not rows:
        return []
    preferred = [
        "symbol",
        "fiscal_period",
        "calendar_period",
        "period",
        "publish_date",
        "date",
        "institution",
        "title",
        "metric",
        "value",
        "unit",
        "currency",
        "doc_token",
        "series_id",
        "stance",
        "target_price",
        "rating",
        "score",
        "excerpt",
        "summary",
    ]
    seen_keys: List[str] = []
    for r in rows:
        if isinstance(r, Mapping):
            for k in r.keys():
                if k not in seen_keys:
                    seen_keys.append(str(k))
    ordered = [k for k in preferred if k in seen_keys] + [k for k in seen_keys if k not in preferred]
    cols = ordered[:max_cols]
    if not cols:
        return []
    lines = [
        "| " + " | ".join(cols) + " |",
        "| " + " | ".join(["---"] * len(cols)) + " |",
    ]
    for r in rows:
        if not isinstance(r, Mapping):
            continue
        lines.append("| " + " | ".join(_escape_md_cell(r.get(c)) for c in cols) + " |")
    return lines


def _extract_quota_footer(payload: Mapping[str, Any]) -> Optional[str]:
    q = payload.get("quota") if isinstance(payload.get("quota"), Mapping) else None
    if q is None and any(k in payload for k in ("daily_remaining", "remaining", "daily_limit", "limit", "daily_used", "used")):
        q = payload
    if not isinstance(q, Mapping):
        return None
    limit = q.get("daily_limit")
    if limit is None:
        limit = q.get("limit")
    if limit is None:
        limit = q.get("total")
    if limit is None:
        limit = q.get("daily_quota")

    remaining = q.get("daily_remaining")
    if remaining is None:
        remaining = q.get("remaining")
    if remaining is None:
        remaining = q.get("left")

    used = q.get("daily_used")
    if used is None:
        used = q.get("used")

    if remaining is None and limit is not None and used is not None:
        try:
            remaining = max(0, int(limit) - int(used))
        except (TypeError, ValueError):
            remaining = None

    if remaining is not None and limit is not None:
        return f"剩余今日配额: {remaining}/{limit}"
    if remaining is not None:
        return f"剩余今日配额: {remaining}"
    if used is not None and limit is not None:
        return f"今日配额已用: {used}/{limit}"
    return None


def _collect_provenance_fields(payload: Mapping[str, Any]) -> List[Tuple[str, Any]]:
    keys = (
        "symbol",
        "company_name",
        "title",
        "institution",
        "fiscal_period",
        "calendar_period",
        "period",
        "basis",
        "publish_date",
        "currency",
        "accounting_standard",
        "doc_token",
        "series_id",
        "series_name",
        "unit",
        "frequency",
        "section",
    )
    sources: List[Mapping[str, Any]] = [payload]
    for sub_k in ("provenance", "meta", "filing", "document", "series", "report"):
        sub = payload.get(sub_k)
        if isinstance(sub, Mapping):
            sources.append(sub)
    found: List[Tuple[str, Any]] = []
    seen = set()
    for k in keys:
        for src in sources:
            val = src.get(k)
            if val is not None and val != "" and k not in seen:
                seen.add(k)
                found.append((k, val))
                break
    return found


def render_markdown(payload: Mapping[str, Any], *, action: str = "") -> str:
    """Render any CLI response or error payload into clean Markdown with provenance & quota footer."""
    lines: List[str] = []
    ok = payload.get("ok") is not False

    if not ok:
        http_status = payload.get("http_status")
        code = payload.get("code") or payload.get("error") or "ERROR"
        msg = payload.get("message") or str(code)
        if http_status == 429:
            lines.append("## 请求受限 (HTTP 429)")
        else:
            lines.append(f"## 请求失败 ({code})")
        lines.append("")
        lines.append(f"- **code**: `{code}`")
        if http_status:
            lines.append(f"- **http_status**: `{http_status}`")
        if payload.get("agent_action"):
            lines.append(f"- **agent_action**: `{payload['agent_action']}`")
        if payload.get("retry_after_seconds") is not None:
            lines.append(f"- **retry_after_seconds**: `{payload['retry_after_seconds']}`")
        if payload.get("flag"):
            lines.append(f"- **flag**: `{payload['flag']}`")
        lines.append(f"- **message**: {msg}")
        footer = _extract_quota_footer(payload)
        if footer:
            lines.extend(["", "---", footer])
        return "\n".join(lines)

    title = payload.get("title") or payload.get("topic") or payload.get("series_name") or (action or "RoofTop Research")
    lines.append(f"## {title}")

    prov = _collect_provenance_fields(payload)
    if prov:
        lines.append("")
        lines.append("### 元数据与溯源 (Provenance)")
        for k, v in prov:
            lines.append(f"- **{k}**: `{v}`")

    # Narrative / summary / section body
    for text_key, heading in (
        ("summary", "摘要"),
        ("content", "正文节选"),
        ("text", "正文节选"),
        ("highlights", "核心要点"),
    ):
        val = payload.get(text_key)
        if isinstance(val, str) and val.strip():
            lines.extend(["", f"### {heading}", "", val.strip()])
        elif isinstance(val, list) and val and all(isinstance(x, str) for x in val):
            lines.extend(["", f"### {heading}", ""])
            for bullet in val:
                lines.append(f"- {bullet}")

    # Tabular sections
    list_fields = (
        ("items", "结果列表"),
        ("filings", "财报列表"),
        ("reports", "研报列表"),
        ("results", "检索命中"),
        ("hits", "检索命中"),
        ("series", "指标序列"),
        ("points", "时间序列数据"),
        ("observations", "时间序列数据"),
        ("timeline", "观点演化时间线"),
        ("metrics", "财务指标"),
        ("key_tables", "关键数据表"),
    )
    rendered_any_table = False
    for key, heading in list_fields:
        val = payload.get(key)
        if isinstance(val, list) and val and isinstance(val[0], Mapping):
            tbl = _render_md_table(val)
            if tbl:
                lines.extend(["", f"### {heading}", "", *tbl])
                rendered_any_table = True
        elif isinstance(val, Mapping) and val:
            dict_rows = [{"metric": str(mk), "value": mv} for mk, mv in val.items()]
            tbl = _render_md_table(dict_rows)
            if tbl:
                lines.extend(["", f"### {heading}", "", *tbl])
                rendered_any_table = True

    if not rendered_any_table and not any(payload.get(k) for k in ("summary", "content", "text", "highlights")):
        extra_rows = [
            {"field": str(k), "value": v}
            for k, v in payload.items()
            if k not in ("ok", "quota") and not isinstance(v, (list, dict))
        ]
        if extra_rows:
            lines.extend(["", *_render_md_table(extra_rows)])

    footer = _extract_quota_footer(payload)
    if footer:
        lines.extend(["", "---", footer])
    return "\n".join(lines)


# ============================================================================
# CLI Parser & Execution
# ============================================================================


class _StructuredArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises `CliValidationError` instead of calling `sys.exit(2)` with plain stderr."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise CliValidationError(message, code="INVALID_ARGUMENT")


def _add_format_arg(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--format",
        dest="output_format",
        choices=["json", "md"],
        default=None,
        help="输出格式：json（默认）或 md",
    )


def build_parser() -> argparse.ArgumentParser:
    p = _StructuredArgumentParser(
        prog="rooftop-lab",
        description="RoofTop Lab Filings & Institutional Research Unified CLI v1.0",
    )
    p.add_argument(
        "--format",
        dest="global_format",
        choices=["json", "md"],
        default=None,
        help="全局输出格式：json（默认）或 md",
    )
    groups = p.add_subparsers(dest="group", required=True)

    # 1. filing
    filing_p = groups.add_parser("filing", help="上市公司财报与财务指标查询（CN/HK/US/TW/KR/JP）")
    filing_sub = filing_p.add_subparsers(dest="subcommand", required=True)

    q = filing_sub.add_parser("list", help="列出单标的财报目录")
    q.add_argument("--symbol", required=True, help="单标的代码（如 600519, 00700, 2330.TW, 000660.KR, 8035.JP, MU）")
    q.add_argument("--period-type", dest="period_type", choices=VALID_PERIOD_TYPES, default="all")
    q.add_argument("--from", dest="from_val", default=None, help="起始报告期（如 2022Q1）")
    q.add_argument("--to", dest="to_val", default=None, help="截止报告期（如 2026Q4）")
    q.add_argument("--limit", type=int, default=10)
    q.add_argument("--page", type=int, default=1, help="页码（1..3）")
    _add_format_arg(q)

    q = filing_sub.add_parser("summary", help="获取单标的指定报告期财报摘要")
    q.add_argument("--symbol", required=True)
    q.add_argument("--period", required=True, help="报告期（如 2026Q2 或 2025FY）")
    q.add_argument("--basis", choices=VALID_BASES, default="calendar")
    _add_format_arg(q)

    q = filing_sub.add_parser("metrics", help="获取单标的多期核心财务指标（单次 <= 8 项）")
    q.add_argument("--symbol", required=True)
    q.add_argument("--metrics", required=True, help="逗号分隔的指标名（最多 8 个）")
    q.add_argument("--from", dest="from_val", default=None)
    q.add_argument("--to", dest="to_val", default=None)
    q.add_argument("--basis", choices=VALID_BASES, default="calendar")
    _add_format_arg(q)

    q = filing_sub.add_parser("section", help="按 doc_token 节选阅读财报特定章节")
    q.add_argument("--doc-token", dest="doc_token", required=True)
    q.add_argument("--section", required=True, choices=VALID_FILING_SECTIONS)
    q.add_argument("--max-chars", dest="max_chars", type=int, default=DEFAULT_MAX_CHARS)
    _add_format_arg(q)

    q = filing_sub.add_parser("search", help="在单标的财报语料中按关键词语义检索")
    q.add_argument("--symbol", required=True)
    q.add_argument("--query", required=True)
    q.add_argument("--from", dest="from_val", default=None)
    q.add_argument("--to", dest="to_val", default=None)
    q.add_argument("--top-k", dest="top_k", type=int, default=5)
    _add_format_arg(q)

    # 2. research
    res_p = groups.add_parser("research", help="机构研报检索与节选阅读")
    res_sub = res_p.add_subparsers(dest="subcommand", required=True)

    q = res_sub.add_parser("search", help="检索券商与机构研究报告")
    q.add_argument("--query", required=True)
    q.add_argument("--institutions", default=None, help="逗号分隔机构列表")
    q.add_argument("--industry", default=None)
    q.add_argument("--from", dest="from_val", default=None, help="起始日期 YYYY-MM-DD")
    q.add_argument("--to", dest="to_val", default=None, help="截止日期 YYYY-MM-DD")
    q.add_argument("--limit", type=int, default=10)
    q.add_argument("--page", type=int, default=1, help="页码（1..3）")
    _add_format_arg(q)

    q = res_sub.add_parser("read", help="按 doc_token 节选阅读单篇研报")
    q.add_argument("--doc-token", dest="doc_token", required=True)
    q.add_argument("--mode", choices=VALID_RESEARCH_READ_MODES, default="summary")
    q.add_argument("--section", default=None)
    q.add_argument("--max-chars", dest="max_chars", type=int, default=DEFAULT_MAX_CHARS)
    _add_format_arg(q)

    # 3. series
    ser_p = groups.add_parser("series", help="机构景气/行业高频指标序列检索与获取")
    ser_sub = ser_p.add_subparsers(dest="subcommand", required=True)

    q = ser_sub.add_parser("search", help="搜索可用机构指标序列")
    q.add_argument("--query", required=True)
    q.add_argument("--industry", default=None)
    q.add_argument("--limit", type=int, default=10)
    q.add_argument("--page", type=int, default=1, help="页码（1..3）")
    _add_format_arg(q)

    q = ser_sub.add_parser("get", help="获取单条机构指标时间序列")
    q.add_argument("--series-id", dest="series_id", required=True)
    q.add_argument("--from", dest="from_val", default=None, help="起始日期 YYYY-MM-DD")
    q.add_argument("--to", dest="to_val", default=None, help="截止日期 YYYY-MM-DD")
    q.add_argument("--freq", default=None, help="重采样频率 D|W|M|Q|Y")
    _add_format_arg(q)

    # 4. consensus
    con_p = groups.add_parser("consensus", help="机构共识观点时间线追踪")
    con_sub = con_p.add_subparsers(dest="subcommand", required=True)

    q = con_sub.add_parser("timeline", help="查询某研究主题的机构观点演化时间线")
    q.add_argument("--topic", required=True)
    q.add_argument("--institutions", default=None)
    q.add_argument("--from", dest="from_val", default=None)
    q.add_argument("--to", dest="to_val", default=None)
    q.add_argument("--limit", type=int, default=20)
    _add_format_arg(q)

    # 5. quota
    quo_p = groups.add_parser("quota", help="查询当前账号与设备共享配额状态")
    quo_sub = quo_p.add_subparsers(dest="subcommand", required=True)
    q = quo_sub.add_parser("status", help="查看今日剩余配额与速率限制")
    _add_format_arg(q)

    return p


def _detect_requested_format(argv: Sequence[str], default_format: str = "json") -> str:
    for idx, tok in enumerate(argv):
        s = str(tok or "").strip()
        if s.startswith("--format="):
            val = s.split("=", 1)[1].strip().lower()
            if val in ("json", "md"):
                return val
        elif s == "--format" and idx + 1 < len(argv):
            val = str(argv[idx + 1] or "").strip().lower()
            if val in ("json", "md"):
                return val
    return default_format


def _emit_output(payload: Mapping[str, Any], output_format: str, *, action: str = "") -> str:
    if output_format == "md":
        return render_markdown(payload, action=action)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def run_cli(argv: Optional[Sequence[str]] = None, *, default_format: str = "json") -> Tuple[int, str, Dict[str, Any]]:
    """Execute CLI arguments and return `(exit_code, formatted_text, payload_dict)`."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    pre_format = _detect_requested_format(raw_argv, default_format=default_format)

    # 1. Explicit anti-scrape bulk flag guard BEFORE argparse
    bad_flag = detect_forbidden_bulk_flag(raw_argv)
    if bad_flag is not None:
        err = CliValidationError(
            f"禁止使用批量抓取或全量导出参数: {bad_flag}（仅允许按单标的/有限分页增量查阅）",
            code="FORBIDDEN_BULK_FLAG",
            extra={"flag": bad_flag},
        )
        payload = err.to_payload()
        return EXIT_INVALID_ARGS, _emit_output(payload, pre_format), payload

    # 2. Parse structured arguments
    parser_obj = build_parser()
    try:
        ns = parser_obj.parse_args(raw_argv)
    except CliValidationError as exc:
        payload = exc.to_payload()
        return EXIT_INVALID_ARGS, _emit_output(payload, pre_format), payload

    out_fmt = ns.output_format or ns.global_format or default_format
    action = f"{ns.group}_{ns.subcommand}"

    params: Dict[str, Any] = {}
    for attr, dest in (
        ("symbol", "symbol"),
        ("period_type", "period_type"),
        ("period", "period"),
        ("basis", "basis"),
        ("metrics", "metrics"),
        ("doc_token", "doc_token"),
        ("section", "section"),
        ("max_chars", "max_chars"),
        ("query", "query"),
        ("top_k", "top_k"),
        ("institutions", "institutions"),
        ("industry", "industry"),
        ("mode", "mode"),
        ("series_id", "series_id"),
        ("freq", "freq"),
        ("topic", "topic"),
        ("from_val", "from"),
        ("to_val", "to"),
        ("limit", "limit"),
        ("page", "page"),
    ):
        val = getattr(ns, attr, None)
        if val is not None:
            params[dest] = val

    payload, _http_status, _extra_headers, exit_code = execute_action(action, params)
    text = _emit_output(payload, out_fmt, action=action)
    return exit_code, text, payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass
    try:
        exit_code, text, _payload = run_cli(argv)
        if text:
            print(text)
        return exit_code
    except SystemExit as exc:
        # Preserve `--help` exit 0 cleanly
        code = exc.code
        return int(code) if isinstance(code, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
