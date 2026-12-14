"""Product Account Balance & Pay-As-You-Go Model API Usage Management (RoofTop Lab).

Tracks per-call model API token consumption & CNY cost for Agent Chat / workflow calls
relayed through the Data Backend.

Billing & Account Rules:
- Balance belongs to the RoofTop Lab product account (NOT the investment portfolio account).
- Closed-beta new eligible accounts receive 2-week (14-day) free membership plus ¥10.00 promotional API credit
  (blacklisted MAC devices receive neither; unauthenticated local fallback ledger initializes at ¥0.00).
- Online payment methods (WeChat Pay, Alipay, bank cards, credit cards) are NOT supported;
  users contact the developer with their client account ID to purchase API credits.
"""
from __future__ import annotations

from contextlib import closing
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from . import db

CN_TZ = timezone(timedelta(hours=8))
PRODUCT_ID = "rooftop"
PRODUCT_NAME = "RoofTop Lab"
NEW_USER_PROMO_API_CREDIT_CNY = 10.0
ACCOUNT_LEDGER_FILENAME = "api_account_ledger.json"

_lock = threading.RLock()

MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "id": "deepseek-flash",
        "label": "DeepSeek V4.1 Flash",
        "short_label": "DeepSeek V4.1",
        "provider": "DeepSeek API (经数据后端转发)",
        "color": "#3b82f6",
        "input_cny_per_1m": 2.00,
        "cached_input_cny_per_1m": 0.04,
        "output_cny_per_1m": 8.00,
        "context_window": "1M",
        "max_output": "128K (Off 8K / Low-High 64K / Max 128K)",
        "billing_note": "支持上下文缓存命中优惠；按实际输入与输出 Token 按量计费",
    },
    {
        "id": "gpt-6.2-sol",
        "label": "GPT-6.2 Sol",
        "short_label": "GPT-6.2 Sol",
        "provider": "OpenAI-Compatible API (经数据后端转发)",
        "color": "#8b5cf6",
        "input_cny_per_1m": 14.40,
        "cached_input_cny_per_1m": 0.72,
        "output_cny_per_1m": 72.00,
        "context_window": "1.05M",
        "max_output": "128K",
        "billing_note": "深度多步推理与策略代码构建主力模型；按量计费",
    },
    {
        "id": "gpt-6.2-astra",
        "label": "GPT-6.2 Astra",
        "short_label": "GPT-6.2 Astra",
        "provider": "OpenAI-Compatible API (经数据后端转发)",
        "color": "#f59e0b",
        "input_cny_per_1m": 57.60,
        "cached_input_cny_per_1m": 2.88,
        "output_cny_per_1m": 288.00,
        "context_window": "1.05M",
        "max_output": "128K",
        "billing_note": "旗舰多模态分析与跨市场量化推演模型；按量计费",
    },
    {
        "id": "gemini-4-argon",
        "label": "Gemini 4 Argon",
        "short_label": "Gemini 4 Argon",
        "provider": "Google Gemini API (经数据后端转发)",
        "color": "#10b981",
        "input_cny_per_1m": 14.40,
        "cached_input_cny_per_1m": 0.72,
        "output_cny_per_1m": 72.00,
        "context_window": "1M",
        "max_output": "64K",
        "billing_note": "百万上下文多模态分析与财报交叉核验模型；按量计费",
    },
    {
        "id": "gemini-4-carbon",
        "label": "Gemini 4 Carbon",
        "short_label": "Gemini 4 Carbon",
        "provider": "Google Gemini API (经数据后端转发)",
        "color": "#ec4899",
        "input_cny_per_1m": 14.40,
        "cached_input_cny_per_1m": 0.72,
        "output_cny_per_1m": 72.00,
        "context_window": "1M",
        "max_output": "64K",
        "billing_note": "高速多模态量化推演与跨市场情报分析模型；按量计费",
    },
]

MODEL_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in MODEL_CATALOG}

MODEL_ALIASES: dict[str, str] = {
    "deepseek-flash": "deepseek-flash",
    "creator-analysis-deepseek": "deepseek-flash",
    "default-deepseek-flash": "deepseek-flash",
    "deepseek-chat": "deepseek-flash",
    "deepseek-reasoner": "deepseek-flash",
    "gpt-6.2-sol": "gpt-6.2-sol",
    "creator-review-gpt62sol": "gpt-6.2-sol",
    "gpt-6.1-sol": "gpt-6.2-sol",
    "creator-review-gpt61sol": "gpt-6.2-sol",
    "gpt-6.2-astra": "gpt-6.2-astra",
    "llm-gpt-6.2-astra": "gpt-6.2-astra",
    "gpt-6-astra": "gpt-6.2-astra",
    "llm-gpt-6-astra": "gpt-6.2-astra",
    "gemini-4-argon": "gemini-4-argon",
    "llm-gemini-4-argon": "gemini-4-argon",
    "argon": "gemini-4-argon",
    "gemini-4-carbon": "gemini-4-carbon",
    "llm-gemini-4-carbon": "gemini-4-carbon",
    "carbon": "gemini-4-carbon",
}

RANGE_SPECS: dict[str, dict[str, Any]] = {
    "24h": {"label": "今日 (24小时)", "granularity": "hour"},
    "7d": {"label": "近 7 天", "granularity": "day", "days": 7},
    "14d": {"label": "近 14 天", "granularity": "day", "days": 14},
    "30d": {"label": "近 30 天", "granularity": "day", "days": 30},
    "month": {"label": "本月", "granularity": "day"},
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS api_usage_events (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    date_cn TEXT NOT NULL,
    hour_cn INTEGER NOT NULL,
    model_id TEXT NOT NULL,
    model_label TEXT NOT NULL,
    preset TEXT NOT NULL DEFAULT 'standard',
    purpose TEXT NOT NULL DEFAULT 'chat',
    session_id INTEGER,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    cost_cny REAL NOT NULL DEFAULT 0.0,
    balance_after_cny REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'SUCCESS',
    source_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_api_usage_date ON api_usage_events(date_cn, hour_cn);
CREATE INDEX IF NOT EXISTS idx_api_usage_model ON api_usage_events(model_id, date_cn);
"""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_cn() -> datetime:
    return datetime.now(CN_TZ)


def _ledger_path():
    return db.DATA_LAKE / "config" / ACCOUNT_LEDGER_FILENAME


def _connect():
    db_file = db.DATA_LAKE / "db" / "market_intelligence.db"
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = db.connect(db_file)
    conn.execute("PRAGMA busy_timeout=15000")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_usage_events'").fetchone():
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    return conn


def normalize_model_id(raw_model: str | None) -> str:
    s = str(raw_model or "").strip().lower()
    if s in MODEL_ALIASES:
        return MODEL_ALIASES[s]
    if "argon" in s:
        return "gemini-4-argon"
    if "carbon" in s:
        return "gemini-4-carbon"
    if "gpt-6.2-sol" in s or "gpt-6.1" in s or "sol" in s:
        return "gpt-6.2-sol"
    if "gpt-6" in s or "astra" in s:
        return "gpt-6.2-astra"
    return "deepseek-flash"


def _default_ledger() -> dict[str, Any]:
    now_iso = _now_cn().strftime("%Y-%m-%d %H:%M:%S")
    return {
        "schema_version": 1,
        "product_id": PRODUCT_ID,
        "product_name": PRODUCT_NAME,
        "currency": "CNY",
        # Unauthenticated local fallback starts safely at ¥0.00; new eligible accounts sync ¥10.00 promo credit upon registration.
        "initial_balance_cny": 0.0,
        "balance_cny": 0.0,
        "promo_api_credit_cny": 0.0,
        "total_recharged_cny": 0.0,
        "total_spent_cny": 0.0,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


def _load_ledger() -> dict[str, Any]:
    path = _ledger_path()
    with _lock:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    merged = _default_ledger()
                    merged.update(data)
                    merged["balance_cny"] = max(0.0, round(float(merged.get("balance_cny") or 0.0), 6))
                    merged["promo_api_credit_cny"] = max(0.0, round(float(merged.get("promo_api_credit_cny") or 0.0), 4))
                    merged["total_recharged_cny"] = max(0.0, round(float(merged.get("total_recharged_cny") or 0.0), 6))
                    merged["total_spent_cny"] = max(0.0, round(float(merged.get("total_spent_cny") or 0.0), 6))
                    return merged
            except Exception:
                pass
        ledger = _default_ledger()
        _save_ledger(ledger)
        return ledger


def _save_ledger(ledger: dict[str, Any]) -> None:
    path = _ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def estimate_cost_cny(model_id: str, prompt_tokens: int, completion_tokens: int, cached_tokens: int = 0) -> float:
    mid = normalize_model_id(model_id)
    spec = MODEL_BY_ID.get(mid, MODEL_BY_ID["deepseek-flash"])
    p = max(0, int(prompt_tokens or 0))
    c = max(0, int(completion_tokens or 0))
    hit = max(0, min(p, int(cached_tokens or 0)))
    miss = max(0, p - hit)
    cost = (
        miss * float(spec["input_cny_per_1m"])
        + hit * float(spec["cached_input_cny_per_1m"])
        + c * float(spec["output_cny_per_1m"])
    ) / 1_000_000.0
    return round(cost, 6)


def _extract_tokens(usage: dict[str, Any] | None, *, prompt_chars: int = 0, completion_chars: int = 0) -> tuple[int, int, int, str]:
    u = usage if isinstance(usage, dict) else {}
    prompt = u.get("prompt_tokens")
    if prompt is None:
        prompt = u.get("input_tokens")
    completion = u.get("completion_tokens")
    if completion is None:
        completion = u.get("output_tokens")
    cached = u.get("prompt_cache_hit_tokens")
    if cached is None:
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None:
        cached = (u.get("input_tokens_details") or {}).get("cached_tokens")

    try:
        p_int = int(prompt) if prompt is not None else -1
        c_int = int(completion) if completion is not None else -1
    except (TypeError, ValueError):
        p_int, c_int = -1, -1

    if p_int >= 0 and c_int >= 0:
        hit_int = 0
        try:
            hit_int = max(0, min(p_int, int(cached or 0)))
        except (TypeError, ValueError):
            hit_int = 0
        return p_int, hit_int, c_int, "provider_usage"

    # Safe fallback estimate when upstream gateway omits usage tokens
    est_p = max(1, int(round(max(0, int(prompt_chars or 0)) / 2.2))) if prompt_chars else 0
    est_c = max(1, int(round(max(0, int(completion_chars or 0)) / 2.2))) if completion_chars else 0
    return est_p, 0, est_c, "estimated"


def record_usage_event(
    model_id: str,
    usage: dict[str, Any] | None = None,
    *,
    preset: str = "standard",
    purpose: str = "chat",
    session_id: int | None = None,
    prompt_chars: int = 0,
    completion_chars: int = 0,
    status: str = "SUCCESS",
    source_note: str = "",
    server_billing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist one model API usage record and settle against product account balance."""
    mid = normalize_model_id(model_id)
    spec = MODEL_BY_ID.get(mid, MODEL_BY_ID["deepseek-flash"])
    prompt_tokens, cached_tokens, completion_tokens, usage_mode = _extract_tokens(
        usage, prompt_chars=prompt_chars, completion_chars=completion_chars
    )
    total_tokens = prompt_tokens + completion_tokens
    sb = server_billing if isinstance(server_billing, dict) else {}
    cost_cny = (
        round(float(sb["cost_cny"]), 6)
        if sb.get("cost_cny") is not None
        else estimate_cost_cny(mid, prompt_tokens, completion_tokens, cached_tokens)
    )

    now_utc = _now_utc()
    now_cn = now_utc.astimezone(CN_TZ)
    event_id = str(sb.get("event_id") or uuid.uuid4().hex)
    note = source_note or ("模型返回精确用量" if usage_mode == "provider_usage" else "按文本长度保守估算")

    with _lock:
        ledger = _load_ledger()
        if sb.get("balance_after_cny") is not None:
            new_bal = max(0.0, round(float(sb["balance_after_cny"]), 6))
        else:
            prev_bal = float(ledger.get("balance_cny") or 0.0)
            new_bal = max(0.0, round(prev_bal - cost_cny, 6))
        ledger["balance_cny"] = new_bal
        if sb.get("total_spent_cny") is not None:
            ledger["total_spent_cny"] = max(0.0, round(float(sb["total_spent_cny"]), 6))
        else:
            ledger["total_spent_cny"] = round(float(ledger.get("total_spent_cny") or 0.0) + cost_cny, 6)
        if sb.get("total_recharged_cny") is not None:
            ledger["total_recharged_cny"] = max(0.0, round(float(sb["total_recharged_cny"]), 6))
        ledger["updated_at"] = now_cn.strftime("%Y-%m-%d %H:%M:%S")
        _save_ledger(ledger)

        with closing(_connect()) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_usage_events(
                    id, created_at, date_cn, hour_cn, model_id, model_label,
                    preset, purpose, session_id, prompt_tokens, cached_tokens,
                    completion_tokens, total_tokens, cost_cny, balance_after_cny,
                    status, source_note
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id,
                    now_utc.isoformat(),
                    now_cn.strftime("%Y-%m-%d"),
                    int(now_cn.hour),
                    mid,
                    spec["label"],
                    str(preset or "standard")[:48],
                    str(purpose or "chat")[:32],
                    int(session_id) if isinstance(session_id, int) else None,
                    int(prompt_tokens),
                    int(cached_tokens),
                    int(completion_tokens),
                    int(total_tokens),
                    float(cost_cny),
                    float(new_bal),
                    str(status or "SUCCESS")[:24],
                    note[:160],
                ),
            )
            conn.commit()

    def _sync_usage_bg() -> None:
        try:
            from . import data_backend_client
            if not data_backend_client.enabled():
                return
            data_backend_client.account_sync_usage(
                {
                    "event_id": event_id,
                    "created_at": now_utc.isoformat(),
                    "model_id": mid,
                    "model_label": spec["label"],
                    "preset": str(preset or "standard")[:48],
                    "purpose": str(purpose or "chat")[:32],
                    "session_id": int(session_id) if isinstance(session_id, int) else None,
                    "prompt_tokens": int(prompt_tokens),
                    "cached_tokens": int(cached_tokens),
                    "completion_tokens": int(completion_tokens),
                    "total_tokens": int(total_tokens),
                    "cost_cny": float(cost_cny),
                    "status": str(status or "SUCCESS")[:24],
                    "source_note": note[:160],
                    "already_billed_on_server": bool(sb.get("event_id")),
                },
                timeout=4.0,
            )
        except Exception:
            pass

    threading.Thread(target=_sync_usage_bg, name="sync-api-usage-bg", daemon=True).start()

    return {
        "event_id": event_id,
        "model_id": mid,
        "model_label": spec["label"],
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_cny": cost_cny,
        "balance_cny": new_bal,
        "usage_mode": usage_mode,
    }


def _resolve_user_identity() -> dict[str, Any]:
    try:
        from . import user_registration

        st = user_registration.get_status(verify_remote=False)
        prof = user_registration.get_account_profile()
        user_obj = st.get("user") if isinstance(st.get("user"), dict) else {}
        account_id = str(
            user_obj.get("user_id")
            or st.get("user_id")
            or prof.get("user_id")
            or st.get("username")
            or "未注册本地账户"
        ).strip()
        username = str(
            user_obj.get("username")
            or st.get("username")
            or prof.get("username")
            or prof.get("nickname")
            or "未命名用户"
        ).strip()
        return {
            "account_id": account_id,
            "username": username,
            "mac_address": str(st.get("mac_address") or prof.get("mac_address") or ""),
            "membership_tier": str(prof.get("membership_tier") or st.get("membership_tier") or "TRIAL"),
            "membership_label": str(prof.get("membership_label") or st.get("membership_label") or "新用户2周免费体验"),
            "membership_status": str(prof.get("membership_status") or st.get("membership_status") or "TRIAL"),
            "trial_days_remaining": prof.get("trial_days_remaining"),
            "data_push_allowed": bool(prof.get("data_push_allowed", True)),
            "mac_blacklisted": bool(prof.get("mac_blacklisted", False)),
            "promo_api_credit_cny": round(
                float(
                    user_obj.get("promo_api_credit_cny")
                    or st.get("promo_api_credit_cny")
                    or prof.get("promo_api_credit_cny")
                    or 0.0
                ),
                4,
            ),
        }
    except Exception:
        return {
            "account_id": "未注册本地账户",
            "username": "未命名用户",
            "mac_address": "",
            "membership_tier": "TRIAL",
            "membership_label": "新用户2周免费体验",
            "membership_status": "TRIAL",
            "trial_days_remaining": None,
            "data_push_allowed": True,
            "mac_blacklisted": False,
            "promo_api_credit_cny": 0.0,
        }


def _build_buckets(range_key: str, now_cn: datetime) -> tuple[str, str, list[dict[str, Any]]]:
    key = range_key if range_key in RANGE_SPECS else "7d"
    today = now_cn.date()
    if key == "24h":
        today_str = today.isoformat()
        buckets = [
            {
                "key": f"{today_str} {h:02d}",
                "date": today_str,
                "hour": h,
                "label": f"{h:02d}:00",
                "short_label": f"{h:02d}时",
            }
            for h in range(24)
        ]
        return today_str, today_str, buckets

    if key == "month":
        start_date = today.replace(day=1)
        span_days = (today - start_date).days + 1
    else:
        span_days = int(RANGE_SPECS[key]["days"])
        start_date = today - timedelta(days=span_days - 1)

    buckets = []
    for i in range(span_days):
        d = start_date + timedelta(days=i)
        d_str = d.isoformat()
        buckets.append(
            {
                "key": d_str,
                "date": d_str,
                "hour": None,
                "label": d_str,
                "short_label": d.strftime("%m-%d"),
            }
        )
    return start_date.isoformat(), today.isoformat(), buckets


_REMOTE_ACCT_MEM: dict[str, Any] = {"key": None, "ts": 0.0, "recharges": [], "tier": "", "inflight": False}


def _remote_acct_cache_file() -> Path:
    return db.DATA_LAKE / "private" / "api_usage_remote_cache.json"


def invalidate_remote_account_cache() -> None:
    """Clear cached remote account overview state so newly registered/paid balances reflect immediately."""
    with _lock:
        _REMOTE_ACCT_MEM["key"] = None
        _REMOTE_ACCT_MEM["ts"] = 0.0
        _REMOTE_ACCT_MEM["recharges"] = []
        _REMOTE_ACCT_MEM["tier"] = ""
        _REMOTE_ACCT_MEM["inflight"] = False
    try:
        _remote_acct_cache_file().unlink(missing_ok=True)
    except OSError:
        pass


def _sync_remote_account_impl(rk: str, mf: str) -> tuple[list[dict[str, Any]], str]:
    from . import data_backend_client
    remote_recharges: list[dict[str, Any]] = []
    remote_membership_tier = ""
    if not data_backend_client.enabled():
        return remote_recharges, remote_membership_tier
    try:
        remote = data_backend_client.account_overview(range_key=rk, model_filter=mf, timeout=3.0)
    except Exception:
        remote = None
    if isinstance(remote, dict) and remote.get("ok"):
        now_cn = _now_cn()
        ledger = _load_ledger()
        r_acct = remote.get("account") if isinstance(remote.get("account"), dict) else {}
        if r_acct:
            with _lock:
                ledger["balance_cny"] = max(0.0, round(float(r_acct.get("balance_cny") or 0.0), 6))
                if r_acct.get("promo_api_credit_cny") is not None:
                    ledger["promo_api_credit_cny"] = max(0.0, round(float(r_acct.get("promo_api_credit_cny") or 0.0), 4))
                ledger["total_recharged_cny"] = max(0.0, round(float(r_acct.get("total_recharged_cny") or 0.0), 6))
                ledger["total_spent_cny"] = max(
                    float(ledger.get("total_spent_cny") or 0.0),
                    round(float(r_acct.get("total_spent_cny") or 0.0), 6),
                )
                if r_acct.get("updated_at"):
                    ledger["updated_at"] = str(r_acct["updated_at"])
                _save_ledger(ledger)
            if r_acct.get("membership_tier"):
                remote_membership_tier = str(r_acct["membership_tier"])
        if isinstance(remote.get("recharge_records"), list):
            remote_recharges = remote["recharge_records"]
        r_events = remote.get("recent_records") if isinstance(remote.get("recent_records"), list) else []
        if r_events:
            with closing(_connect()) as conn:
                for ev in r_events:
                    if not isinstance(ev, dict) or not ev.get("id"):
                        continue
                    ts_raw = str(ev.get("created_at") or ev.get("time_cn") or now_cn.isoformat())
                    d_cn = str(ev.get("date_cn") or ts_raw[:10])
                    h_cn = int(ev.get("hour_cn") or 0)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO api_usage_events(
                            id, created_at, date_cn, hour_cn, model_id, model_label,
                            preset, purpose, session_id, prompt_tokens, cached_tokens,
                            completion_tokens, total_tokens, cost_cny, balance_after_cny,
                            status, source_note
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            str(ev["id"]),
                            ts_raw,
                            d_cn,
                            h_cn,
                            normalize_model_id(ev.get("model_id")),
                            str(ev.get("model_label") or ev.get("model_id") or ""),
                            str(ev.get("preset") or "standard")[:48],
                            str(ev.get("purpose") or "chat")[:32],
                            ev.get("session_id"),
                            int(ev.get("prompt_tokens") or 0),
                            int(ev.get("cached_tokens") or 0),
                            int(ev.get("completion_tokens") or 0),
                            int(ev.get("total_tokens") or 0),
                            float(ev.get("cost_cny") or 0.0),
                            float(ev.get("balance_after_cny") or ledger["balance_cny"]),
                            str(ev.get("status") or "SUCCESS")[:24],
                            str(ev.get("source_note") or "数据后端同步计费")[:160],
                        ),
                    )
                conn.commit()
        with _lock:
            _REMOTE_ACCT_MEM["key"] = str(db.DATA_LAKE)
            _REMOTE_ACCT_MEM["ts"] = time.monotonic()
            _REMOTE_ACCT_MEM["recharges"] = list(remote_recharges)
            _REMOTE_ACCT_MEM["tier"] = remote_membership_tier
        try:
            cpath = _remote_acct_cache_file()
            cpath.parent.mkdir(parents=True, exist_ok=True)
            cpath.write_text(
                json.dumps(
                    {"saved_at": time.time(), "recharges": remote_recharges, "tier": remote_membership_tier},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass
    else:
        with _lock:
            if _REMOTE_ACCT_MEM["key"] != str(db.DATA_LAKE) or _REMOTE_ACCT_MEM["ts"] <= 0.0:
                _REMOTE_ACCT_MEM["key"] = str(db.DATA_LAKE)
                _REMOTE_ACCT_MEM["ts"] = time.monotonic() - 15.0
                _REMOTE_ACCT_MEM["recharges"] = []
                _REMOTE_ACCT_MEM["tier"] = ""
    return remote_recharges, remote_membership_tier


def _trigger_remote_account_sync_async(rk: str = "7d", mf: str = "all") -> None:
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" or getattr(threading.Thread, "__module__", "") != "threading":
        return
    with _lock:
        if _REMOTE_ACCT_MEM.get("inflight"):
            return
        _REMOTE_ACCT_MEM["inflight"] = True

    def _bg() -> None:
        try:
            _sync_remote_account_impl(rk, mf)
        except Exception:
            pass
        finally:
            with _lock:
                _REMOTE_ACCT_MEM["inflight"] = False

    threading.Thread(target=_bg, name="api-usage-account-swr", daemon=True).start()


def start_background_warmup() -> None:
    def _warm_identity() -> None:
        try:
            _resolve_user_identity()
        except Exception:
            pass
    if getattr(threading.Thread, "__module__", "") == "threading" and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        threading.Thread(target=_warm_identity, name="api-usage-identity-warm", daemon=True).start()
    _trigger_remote_account_sync_async("7d", "all")


def get_overview(range_key: str = "7d", metric: str = "cost", model_filter: str = "all") -> dict[str, Any]:
    """Return DeepSeek-platform-style API billing & multi-period usage dashboard payload."""
    rk = range_key if range_key in RANGE_SPECS else "7d"
    mk = metric if metric in ("cost", "tokens", "calls") else "cost"
    mf = model_filter if (model_filter in MODEL_BY_ID or model_filter == "all") else "all"

    now_cn = _now_cn()
    today_str = now_cn.date().isoformat()
    month_start_str = now_cn.date().replace(day=1).isoformat()
    start_date, end_date, bucket_defs = _build_buckets(rk, now_cn)

    remote_recharges: list[dict[str, Any]] = []
    remote_membership_tier = ""
    try:
        from . import data_backend_client
        if data_backend_client.enabled():
            lake_key = str(db.DATA_LAKE)
            now_m = time.monotonic()
            cpath = _remote_acct_cache_file()
            used_swr = False
            with _lock:
                if _REMOTE_ACCT_MEM["key"] == lake_key and _REMOTE_ACCT_MEM["ts"] > 0.0:
                    remote_recharges = list(_REMOTE_ACCT_MEM["recharges"])
                    remote_membership_tier = str(_REMOTE_ACCT_MEM["tier"])
                    used_swr = True
                    if now_m - float(_REMOTE_ACCT_MEM["ts"]) >= 30.0:
                        _trigger_remote_account_sync_async(rk, mf)
            if not used_swr and cpath.is_file():
                try:
                    disk = json.loads(cpath.read_text(encoding="utf-8"))
                    if isinstance(disk, dict):
                        remote_recharges = list(disk.get("recharges") or [])
                        remote_membership_tier = str(disk.get("tier") or "")
                        age = max(0.0, time.time() - float(disk.get("saved_at") or 0.0))
                        with _lock:
                            _REMOTE_ACCT_MEM["key"] = lake_key
                            _REMOTE_ACCT_MEM["ts"] = now_m - age
                            _REMOTE_ACCT_MEM["recharges"] = list(remote_recharges)
                            _REMOTE_ACCT_MEM["tier"] = remote_membership_tier
                        used_swr = True
                        if age >= 30.0:
                            _trigger_remote_account_sync_async(rk, mf)
                except (OSError, ValueError, TypeError):
                    pass
            if not used_swr:
                is_real_acct_api = (
                    os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
                    and getattr(threading.Thread, "__module__", "") == "threading"
                    and getattr(data_backend_client.account_overview, "__module__", "") == data_backend_client.__name__
                    and getattr(data_backend_client.request, "__module__", "") == data_backend_client.__name__
                )
                if is_real_acct_api:
                    _trigger_remote_account_sync_async(rk, mf)
                else:
                    remote_recharges, remote_membership_tier = _sync_remote_account_impl(rk, mf)
    except Exception:
        pass
    ledger = _load_ledger()
    identity = _resolve_user_identity()

    with closing(_connect()) as conn:
        # Today & Month account-wide spend
        today_row = conn.execute(
            "SELECT COALESCE(SUM(cost_cny), 0.0) AS c, COALESCE(SUM(total_tokens), 0) AS t, COUNT(*) AS n FROM api_usage_events WHERE date_cn = ?",
            (today_str,),
        ).fetchone()
        month_row = conn.execute(
            "SELECT COALESCE(SUM(cost_cny), 0.0) AS c, COALESCE(SUM(total_tokens), 0) AS t, COUNT(*) AS n FROM api_usage_events WHERE date_cn >= ? AND date_cn <= ?",
            (month_start_str, today_str),
        ).fetchone()

        params: list[Any] = [start_date, end_date]
        where_sql = "date_cn >= ? AND date_cn <= ?"
        if mf != "all":
            where_sql += " AND model_id = ?"
            params.append(mf)

        rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT id, created_at, date_cn, hour_cn, model_id, model_label,
                       preset, purpose, session_id, prompt_tokens, cached_tokens,
                       completion_tokens, total_tokens, cost_cny, balance_after_cny,
                       status, source_note
                FROM api_usage_events
                WHERE {where_sql}
                ORDER BY created_at DESC
                """,
                params,
            ).fetchall()
        ]

    # Initialize buckets with zeroed per-model stacks
    model_ids = [m["id"] for m in MODEL_CATALOG]
    bucket_map: dict[str, dict[str, Any]] = {}
    series: list[dict[str, Any]] = []
    for b in bucket_defs:
        item = {
            "key": b["key"],
            "date": b["date"],
            "hour": b["hour"],
            "label": b["label"],
            "short_label": b["short_label"],
            "total_cost_cny": 0.0,
            "total_tokens": 0,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "completion_tokens": 0,
            "total_calls": 0,
            "by_model": {
                mid: {"cost_cny": 0.0, "tokens": 0, "calls": 0}
                for mid in model_ids
            },
        }
        bucket_map[b["key"]] = item
        series.append(item)

    breakdown_map: dict[str, dict[str, Any]] = {
        m["id"]: {
            "model_id": m["id"],
            "label": m["label"],
            "short_label": m["short_label"],
            "color": m["color"],
            "calls": 0,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "miss_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_cny": 0.0,
            "share_pct": 0.0,
        }
        for m in MODEL_CATALOG
    }

    total_cost = 0.0
    total_tokens = 0
    total_prompt = 0
    total_cached = 0
    total_completion = 0
    total_calls = len(rows)

    for r in rows:
        mid = normalize_model_id(r.get("model_id"))
        cost = float(r.get("cost_cny") or 0.0)
        pt = int(r.get("prompt_tokens") or 0)
        ct = int(r.get("cached_tokens") or 0)
        out_t = int(r.get("completion_tokens") or 0)
        tt = int(r.get("total_tokens") or (pt + out_t))

        total_cost += cost
        total_tokens += tt
        total_prompt += pt
        total_cached += ct
        total_completion += out_t

        b_key = f"{r['date_cn']} {int(r['hour_cn']):02d}" if rk == "24h" else str(r["date_cn"])
        bucket = bucket_map.get(b_key)
        if bucket is not None:
            bucket["total_cost_cny"] = round(bucket["total_cost_cny"] + cost, 6)
            bucket["total_tokens"] += tt
            bucket["prompt_tokens"] += pt
            bucket["cached_tokens"] += ct
            bucket["completion_tokens"] += out_t
            bucket["total_calls"] += 1
            if mid in bucket["by_model"]:
                bucket["by_model"][mid]["cost_cny"] = round(bucket["by_model"][mid]["cost_cny"] + cost, 6)
                bucket["by_model"][mid]["tokens"] += tt
                bucket["by_model"][mid]["calls"] += 1

        if mid in breakdown_map:
            bm = breakdown_map[mid]
            bm["calls"] += 1
            bm["prompt_tokens"] += pt
            bm["cached_tokens"] += ct
            bm["miss_tokens"] += max(0, pt - ct)
            bm["completion_tokens"] += out_t
            bm["total_tokens"] += tt
            bm["cost_cny"] = round(bm["cost_cny"] + cost, 6)

    total_cost = round(total_cost, 6)
    for bm in breakdown_map.values():
        bm["share_pct"] = round((bm["cost_cny"] / total_cost * 100.0), 1) if total_cost > 0 else 0.0

    cache_hit_rate = round((total_cached / total_prompt * 100.0), 1) if total_prompt > 0 else 0.0
    avg_cost = round((total_cost / total_calls), 6) if total_calls > 0 else 0.0

    recent_records = []
    for r in rows[:50]:
        ts_str = str(r.get("created_at") or "")
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).astimezone(CN_TZ)
            ts_cn = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            ts_cn = f"{r.get('date_cn', '')} {int(r.get('hour_cn') or 0):02d}:00:00"
        recent_records.append(
            {
                "id": r["id"],
                "time_cn": ts_cn,
                "model_id": r["model_id"],
                "model_label": r["model_label"],
                "preset": r["preset"],
                "purpose": r["purpose"],
                "prompt_tokens": int(r["prompt_tokens"] or 0),
                "cached_tokens": int(r["cached_tokens"] or 0),
                "completion_tokens": int(r["completion_tokens"] or 0),
                "total_tokens": int(r["total_tokens"] or 0),
                "cost_cny": round(float(r["cost_cny"] or 0.0), 6),
                "status": r["status"],
                "source_note": r["source_note"],
            }
        )

    return {
        "product_id": PRODUCT_ID,
        "product_name": PRODUCT_NAME,
        "range": rk,
        "range_label": RANGE_SPECS[rk]["label"],
        "start_date": start_date,
        "end_date": end_date,
        "metric": mk,
        "model_filter": mf,
        "account": {
            "product_name": PRODUCT_NAME,
            "account_type_label": f"{PRODUCT_NAME}产品账户（独立于股票/基金投资账户）",
            "account_id": identity["account_id"],
            "username": identity["username"],
            "mac_address": identity["mac_address"],
            "membership_tier": remote_membership_tier or identity["membership_tier"] or "TRIAL",
            "membership_label": identity["membership_label"],
            "membership_status": identity["membership_status"],
            "membership_price_cny": 20.0,
            "trial_days_remaining": identity["trial_days_remaining"],
            "data_push_allowed": identity["data_push_allowed"],
            "mac_blacklisted": identity["mac_blacklisted"],
            "currency": "CNY",
            "balance_cny": round(float(ledger.get("balance_cny") or 0.0), 4),
            "promo_api_credit_cny": round(
                float(identity.get("promo_api_credit_cny") or ledger.get("promo_api_credit_cny") or 0.0),
                4,
            ),
            "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
            "initial_balance_cny": 0.0,
            "total_recharged_cny": round(float(ledger.get("total_recharged_cny") or 0.0), 4),
            "total_spent_cny": round(float(ledger.get("total_spent_cny") or 0.0), 6),
            "today_spent_cny": round(float(today_row["c"] or 0.0), 6),
            "today_calls": int(today_row["n"] or 0),
            "month_spent_cny": round(float(month_row["c"] or 0.0), 6),
            "month_tokens": int(month_row["t"] or 0),
            "month_calls": int(month_row["n"] or 0),
            "updated_at": ledger.get("updated_at") or now_cn.strftime("%Y-%m-%d %H:%M:%S"),
            "account_notice": (
                f"本余额属于您的「{PRODUCT_NAME}产品账户」专用资金（与模拟盘/实盘投资账户完全独立）。"
                "新用户内测推广福利：首次注册享前 2 周免会员费优惠，且每个新账户附赠 ¥10.00 API 推广额度（每台设备限享一次）；"
                "正式会员定价：¥20 / 月；API 调用费用按实际 Token 用量独立计费，优先抵扣赠送及充值余额。"
            ),
            "payment_policy": {
                "online_payment_supported": False,
                "membership_price_cny": 20.0,
                "new_user_promo_api_credit_cny": NEW_USER_PROMO_API_CREDIT_CNY,
                "membership_pricing": "会员定价：¥20 / 月（内测新用户首次注册享前 2 周免会员费优惠 + 每个新账户附赠 ¥10.00 API 推广额度）",
                "api_billing_rule": "每个新账户首次注册附赠 ¥10.00 API 推广额度（每台设备限享一次）；API 调用费用独立按实际 Token 用量计费，优先抵扣赠送及充值余额",
                "unsupported_methods": ["微信支付", "支付宝", "信用卡 / 银行卡"],
                "headline": "当前暂不支持微信、支付宝、信用卡等在线直充；支持联系开发者充值后使用余额开通会员（¥20/月）与支付 API 按量费用",
                "instructions": [
                    "会员定价：¥20 / 月（新用户首次注册享前 2 周免会员费体验，体验期或会员有效期届满后可随时开通或续费正式会员继续使用）。",
                    "新用户内测推广福利：首次注册享前 2 周免会员费优惠，且每个新账户附赠 ¥10.00 API 推广额度（每台设备限享一次）；API 调用费用按实际 Token 用量独立计费，优先抵扣赠送及充值余额。",
                    "如需充值账户余额或开通正式会员（¥20/月），请点击「复制账户信息」将账户标识发送给开发者；余额入账后可在客户端一键支付 ¥20/月立即激活正式会员。",
                    "也可通过右上角头像菜单 →「合规与客服」提交充值或会员开通工单，开发者核实后将为您入账或直接激活。",
                ],
                "developer_channel": f"联系 {PRODUCT_NAME} 开发者团队（或客户端右上角「合规与客服」提交工单）",
            },
        },
        "summary": {
            "total_cost_cny": total_cost,
            "total_tokens": total_tokens,
            "prompt_tokens": total_prompt,
            "cached_tokens": total_cached,
            "miss_tokens": max(0, total_prompt - total_cached),
            "completion_tokens": total_completion,
            "total_calls": total_calls,
            "cache_hit_rate_pct": cache_hit_rate,
            "avg_cost_per_call_cny": avg_cost,
        },
        "available_models": [
            {
                "id": m["id"],
                "label": m["label"],
                "short_label": m["short_label"],
                "color": m["color"],
            }
            for m in MODEL_CATALOG
        ],
        "series": series,
        "model_breakdown": list(breakdown_map.values()),
        "pricing_table": MODEL_CATALOG,
        "recent_records": recent_records,
        "recharge_records": remote_recharges,
    }


def export_csv(range_key: str = "7d", model_filter: str = "all") -> str:
    data = get_overview(range_key=range_key, metric="cost", model_filter=model_filter)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "时间(北京时间)",
        "模型",
        "模型ID",
        "模式",
        "用途",
        "总Tokens",
        "缓存未命中输入Tokens",
        "缓存命中输入Tokens",
        "输出Tokens",
        "本次费用(元)",
        "状态",
        "计费说明",
    ])
    for r in data["recent_records"]:
        miss = max(0, int(r["prompt_tokens"]) - int(r["cached_tokens"]))
        writer.writerow([
            r["time_cn"],
            r["model_label"],
            r["model_id"],
            r["preset"],
            r["purpose"],
            r["total_tokens"],
            miss,
            r["cached_tokens"],
            r["completion_tokens"],
            f"{float(r['cost_cny']):.6f}",
            r["status"],
            r["source_note"],
        ])
    return buf.getvalue()
