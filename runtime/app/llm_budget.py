"""Fail-closed, persistent CNY budget for the single approved chat model.

No reset endpoint, no client-provided price/budget, and no automatic refund for
timeouts. Exposure is reserved under BEGIN IMMEDIATE before any paid request.
Prices are verified peak CNY prices, so settlement remains an upper estimate
rather than pretending to be the provider's final bill (off-peak can be lower).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db

MODEL = "deepseek-flash"
SCOPE = "agent-chat-deepseek-v41-debug"
NANO_PER_CNY = 1_000_000_000
LIMIT_NANO = 300 * NANO_PER_CNY
MAX_PROMPT_BYTES = 96_000
MAX_OUTPUT_TOKENS = 131_072
HARD_MAX_OUTPUT_TOKENS = 393_216
MAX_RESPONSE_BYTES = 2_000_000
PRICE_VERSION = "deepseek-flash-cny-peak-2026-10-11"
PRICE_CHECKED_AT = "2026-10-11"
PRICE_VALID_UNTIL = "2027-12-31"
PRICE_URL = "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/"
# CNY / 1M tokens: cache miss 2; cache hit 0.04; output 8.
INPUT_NANO_PER_TOKEN = 2000
CACHED_NANO_PER_TOKEN = 40
OUTPUT_NANO_PER_TOKEN = 8000

SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_budget_calls (
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, model TEXT NOT NULL,
 price_version TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
 state TEXT NOT NULL, prompt_bound INTEGER NOT NULL, output_limit INTEGER NOT NULL,
 reserved_nano INTEGER NOT NULL, exposure_nano INTEGER NOT NULL,
 prompt_tokens INTEGER, completion_tokens INTEGER, cached_tokens INTEGER,
 request_sha256 TEXT NOT NULL, reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_llm_budget_scope ON llm_budget_calls(scope);
"""


class BudgetError(ValueError):
    """Safe user-visible failure; never contains provider payloads or secrets."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def pricing_status() -> dict:
    # CNY pricing was verified on the Chinese calendar date, not UTC midnight.
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    verified = PRICE_CHECKED_AT <= today <= PRICE_VALID_UNTIL
    return {"verified": verified, "version": PRICE_VERSION, "checked_at": PRICE_CHECKED_AT,
            "valid_until": PRICE_VALID_UNTIL, "source": PRICE_URL, "currency": "CNY",
            "input_per_million": 2, "cached_input_per_million": .04, "output_per_million": 8,
            "accounting": "按已核实的高峰价格保守估算，实际账单可能因闲时折扣更低"}


def _connect(path: Path | None = None):
    conn = db.connect(path)
    conn.execute("PRAGMA busy_timeout=15000")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='llm_budget_calls'").fetchone():
        conn.executescript(SCHEMA)
        conn.commit()
        return conn
    # Auto-heal only if a previous USAGE_EXCEEDED_RESERVATION policy halt row exists
    if conn.execute(
        "SELECT 1 FROM llm_budget_calls WHERE scope=? AND state='POLICY_HALT' AND reason IN ('USAGE_EXCEEDED_RESERVATION', '') LIMIT 1",
        (SCOPE,),
    ).fetchone():
        conn.execute(
            "UPDATE llm_budget_calls SET state='SETTLED', reason='' WHERE scope=? AND state='POLICY_HALT' AND reason IN ('USAGE_EXCEEDED_RESERVATION', '')",
            (SCOPE,),
        )
        conn.commit()
    return conn


def status(path: Path | None = None) -> dict:
    with closing(_connect(path)) as conn:
        row = conn.execute("""SELECT COALESCE(SUM(exposure_nano),0) used,
                   COALESCE(SUM(CASE WHEN state='SETTLED' THEN exposure_nano ELSE 0 END),0) settled,
                   COALESCE(SUM(CASE WHEN state<>'SETTLED' THEN exposure_nano ELSE 0 END),0) held,
                   COUNT(*) calls, SUM(CASE WHEN state='POLICY_HALT' THEN 1 ELSE 0 END) halted
                   FROM llm_budget_calls WHERE scope=?""", (SCOPE,)).fetchone()
    price = pricing_status()
    remaining = max(0, LIMIT_NANO - row["used"])
    minimum_reservation = (1024 + 64) * INPUT_NANO_PER_TOKEN + MAX_OUTPUT_TOKENS * OUTPUT_NANO_PER_TOKEN
    available = price["verified"] and not row["halted"] and remaining >= minimum_reservation
    reason = ("定价核验已过期，重新核实官方价格后才能调用" if not price["verified"] else
              "出现预算/模型不一致，需人工核查账本" if row["halted"] else
              f"{LIMIT_NANO / NANO_PER_CNY:g} 元调试预算剩余额度不足一次最小请求" if remaining < minimum_reservation else "")
    return {"scope": SCOPE, "currency": "CNY", "limit_cny": LIMIT_NANO / NANO_PER_CNY,
            "used_or_reserved_cny": row["used"] / NANO_PER_CNY,
            "settled_upper_bound_cny": row["settled"] / NANO_PER_CNY,
            "reserved_or_uncertain_cny": row["held"] / NANO_PER_CNY,
            "remaining_cny": remaining / NANO_PER_CNY, "calls": row["calls"],
            "available": bool(available), "unavailable_reason": reason, "pricing": price,
            "max_output_tokens": MAX_OUTPUT_TOKENS, "hard_max_output_tokens": HARD_MAX_OUTPUT_TOKENS,
            "max_prompt_bytes": MAX_PROMPT_BYTES}


def reserve(payload: bytes, model: str = MODEL, path: Path | None = None) -> dict:
    if model != MODEL or not pricing_status()["verified"]:
        raise BudgetError("指定模型或已核验定价不可用；未发起付费请求")
    if not isinstance(payload, bytes) or len(payload) > MAX_PROMPT_BYTES:
        raise BudgetError("聊天上下文超过单次预算输入限制；请缩短消息或新建会话")
    try:
        body = json.loads(payload)
        messages = body["messages"]
        thinking_val = body.get("thinking")
        thinking_ok = (
            thinking_val is None
            or (isinstance(thinking_val, dict) and thinking_val.get("type") in ("disabled", "enabled"))
        )
        valid = (
            body["model"] == MODEL
            and type(body["max_tokens"]) is int
            and 1 <= body["max_tokens"] <= HARD_MAX_OUTPUT_TOKENS
            and thinking_ok
            and body.get("stream", False) is False
            and 1 <= len(messages) <= 60
            and all(
                m.get("role") in ("system", "user", "assistant")
                and isinstance(m.get("content"), str)
                and set(m) <= {"role", "content"}
                for m in messages
            )
            and not (set(body) - {"model", "messages", "max_tokens", "thinking", "output_config", "reasoning_effort", "stream", "temperature"})
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise BudgetError("请求参数不符合本轮固定预算策略；未发起付费请求")
    # UTF-8 bytes upper-bound text token count; additional overhead covers chat
    # serialization/special tokens. Images/tools are deliberately not accepted.
    req_max_tokens = min(int(body.get("max_tokens") or MAX_OUTPUT_TOKENS), HARD_MAX_OUTPUT_TOKENS)
    prompt_bound = len(payload) + 2048 + 64 * len(messages)
    cost = prompt_bound * INPUT_NANO_PER_TOKEN + req_max_tokens * OUTPUT_NANO_PER_TOKEN
    call_id = uuid.uuid4().hex
    with closing(_connect(path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        used, halted = conn.execute("""SELECT COALESCE(SUM(exposure_nano),0),
                  COALESCE(SUM(CASE WHEN state='POLICY_HALT' THEN 1 ELSE 0 END),0)
                  FROM llm_budget_calls WHERE scope=?""", (SCOPE,)).fetchone()
        if halted or used + cost > LIMIT_NANO:
            conn.rollback()
            raise BudgetError("剩余调试预算不足或账本已锁定；未发起付费请求")
        conn.execute("""INSERT INTO llm_budget_calls
                   (id,scope,model,price_version,created_at,state,prompt_bound,output_limit,
                    reserved_nano,exposure_nano,request_sha256) VALUES(?,?,?,?,?,'RESERVED',?,?,?,?,?)""",
                     (call_id, SCOPE, MODEL, PRICE_VERSION, _now(), prompt_bound,
                      req_max_tokens, cost, cost, hashlib.sha256(payload).hexdigest()))
        conn.commit()
    return {"id": call_id, "reserved_cny": cost / NANO_PER_CNY}


def hold(call_id: str, reason: str = "REQUEST_UNCERTAIN", *, halt: bool = False,
         path: Path | None = None) -> None:
    # Callers pass only static reason codes, never raw provider exception text.
    allowed = {"REQUEST_UNCERTAIN", "HTTP_ERROR", "NETWORK_ERROR", "INVALID_RESPONSE",
               "MISSING_USAGE", "MODEL_MISMATCH", "INVALID_CITATION"}
    reason = reason if reason in allowed else "REQUEST_UNCERTAIN"
    with closing(_connect(path)) as conn:
        conn.execute("""UPDATE llm_budget_calls SET state=?,reason=?,finished_at=?
                        WHERE id=? AND scope=? AND state='RESERVED'""",
                     ("POLICY_HALT" if halt else "UNCERTAIN", reason, _now(), call_id, SCOPE))
        conn.commit()


def settle(call_id: str, usage: dict, path: Path | None = None) -> dict:
    try:
        prompt, completion = usage["prompt_tokens"], usage["completion_tokens"]
        cached = usage.get("prompt_cache_hit_tokens")
        if cached is None:
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        valid = (all(type(x) is int and 0 <= x <= 2_000_000 for x in (prompt, completion, cached)) and cached <= prompt
                 and ("prompt_cache_miss_tokens" not in usage or usage["prompt_cache_miss_tokens"] == prompt - cached)
                 and ("total_tokens" not in usage or usage["total_tokens"] == prompt + completion))
    except (TypeError, KeyError, AttributeError):
        valid = False
    if not valid:
        hold(call_id, "MISSING_USAGE", path=path)
        raise BudgetError("模型未返回可验证用量；保留整笔预留，未自动重试")
    cost = ((prompt - cached) * INPUT_NANO_PER_TOKEN + cached * CACHED_NANO_PER_TOKEN
            + completion * OUTPUT_NANO_PER_TOKEN)
    with closing(_connect(path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM llm_budget_calls WHERE id=? AND scope=?", (call_id, SCOPE)).fetchone()
        if not row:
            conn.rollback()
            raise BudgetError("预算账本状态不可结算；未发起新请求")
        if row["state"] != "RESERVED":
            conn.rollback()
            return {
                "call_id": call_id,
                "cost_upper_bound_cny": (row["exposure_nano"] or cost) / NANO_PER_CNY,
                "prompt_tokens": row["prompt_tokens"] if row["prompt_tokens"] is not None else prompt,
                "completion_tokens": row["completion_tokens"] if row["completion_tokens"] is not None else completion,
                "cached_tokens": row["cached_tokens"] if row["cached_tokens"] is not None else cached,
            }
        conn.execute("""UPDATE llm_budget_calls SET state='SETTLED',finished_at=?,exposure_nano=?,
                    prompt_tokens=?,completion_tokens=?,cached_tokens=?,reason='' WHERE id=?""",
                     (_now(), cost, prompt, completion, cached, call_id))
        conn.commit()
    return {"call_id": call_id, "cost_upper_bound_cny": cost / NANO_PER_CNY,
            "prompt_tokens": prompt, "completion_tokens": completion, "cached_tokens": cached}
