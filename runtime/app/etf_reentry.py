"""Optional, durable stop-exit eligibility reset. Pure state operations only.

Implements the frozen after_close_rearm research mechanism, never a new
allocation rule: removed target budgets stay cash and existing exits survive.
"""
from __future__ import annotations

import copy
from datetime import date

POLICY = "STOP_EXIT_ELIGIBILITY_RESET_V1"


def enabled(params):
    if "reentry_policy" not in params:
        return False
    if params["reentry_policy"] != POLICY:
        raise ValueError("未知 reentry_policy；禁止忽略或自动替换止损再入场规则")
    return True


def initialize(state, params):
    """Only call for a genuinely new simulation/account, never a resume."""
    if enabled(params):
        state["reentry_latches"] = {}


def _valid_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def validate_state(state, params, day=None):
    if not enabled(params):
        if "reentry_latches" in state:
            raise ValueError("止损再入场状态与参数不一致；禁止丢失策略规则后忽略既有记忆")
        return False
    latches = state.get("reentry_latches")
    if not isinstance(latches, dict):
        raise ValueError("止损再入场状态缺失；禁止无记忆续跑，请保留账户并检查其持久状态")
    for symbol, latch in latches.items():
        if not isinstance(symbol, str) or not isinstance(latch, dict):
            raise ValueError("止损再入场状态损坏")
        stage = latch.get("stage")
        if (stage not in ("WAIT_INELIGIBLE", "WAIT_RECOVERY") or "invalidated_date" not in latch
                or not _valid_date(latch.get("exit_date"))
                or not _valid_date(latch.get("exit_signal_date"))
                or latch["exit_signal_date"] >= latch["exit_date"]
                or (stage == "WAIT_INELIGIBLE" and latch.get("invalidated_date") is not None)
                or (stage == "WAIT_RECOVERY" and (
                    not _valid_date(latch.get("invalidated_date"))
                    or latch["invalidated_date"] < latch["exit_date"]))):
            raise ValueError("止损再入场状态损坏")
        if day is not None and (not _valid_date(day) or day < latch["exit_date"]
                                or (latch["invalidated_date"] is not None and day < latch["invalidated_date"])):
            raise ValueError("止损再入场日期不可倒退")
    return True


def after_close(state, day, features, params, fills):
    """Observe completed fills/current close, filter only future new buys.

The native engine must already have applied trades and independent cooldowns.
Only a completed full STOP_OR_TRAILING sale arms memory. Eligibility may fail
on that close but can recover only on a strictly later close.
"""
    if not validate_state(state, params, day):
        return []
    latches = state["reentry_latches"]
    events = []
    for fill in fills:
        symbol = fill["symbol"]
        if (fill["side"] == "SELL" and fill["reason"].startswith("STOP_OR_TRAILING:")
                and not state["positions"].get(symbol, {}).get("quantity", 0) and symbol not in latches):
            latches[symbol] = {"stage": "WAIT_INELIGIBLE", "exit_date": day,
                               "exit_signal_date": fill["signal_date"], "invalidated_date": None}
            events.append({"date": day, "kind": "REENTRY_LATCH_ARMED", "symbol": symbol,
                           "exit_signal_date": fill["signal_date"]})
    for symbol, latch in list(latches.items()):
        row = features[symbol]
        valid = bool(row["above_" + params["trend_filter"]] and row["momentum_60d"] > 0)
        if latch["stage"] == "WAIT_INELIGIBLE" and not valid:
            latch.update(stage="WAIT_RECOVERY", invalidated_date=day)
            events.append({"date": day, "kind": "REENTRY_ELIGIBILITY_INVALIDATED", "symbol": symbol})
        elif latch["stage"] == "WAIT_RECOVERY" and valid and day > latch["invalidated_date"]:
            events.append({"date": day, "kind": "REENTRY_LATCH_RELEASED", "symbol": symbol,
                           "exit_date": latch["exit_date"], "invalidated_date": latch["invalidated_date"]})
            latches.pop(symbol)
    if state.get("pending_active") and state.get("pending_kind", "REBALANCE") != "RISK_EXIT":
        original = dict(state["pending"])
        for symbol in latches:
            if symbol in state["pending"] and not state["positions"].get(symbol, {}).get("quantity", 0):
                weight = state["pending"].pop(symbol)
                events.append({"date": day, "kind": "REENTRY_PENDING_BUY_BLOCKED", "symbol": symbol,
                               "blocked_target_weight": weight, "latch": copy.deepcopy(latches[symbol])})
        if original != state["pending"]:
            events.append({"date": day, "kind": "REENTRY_PENDING_FILTER",
                           "targets_before": original, "targets_after": dict(state["pending"]),
                           "policy": "Removed budget remains cash; no substitutes or weight renormalization"})
    return events


def protocol():
    return {
        "policy": POLICY,
        "scope": "New defensive candidates only; paper uses its frozen parameters, never inferred from current UI settings",
        "arm": "Only a completed full STOP_OR_TRAILING sale; no partial, T+1/limit-blocked, ordinary or portfolio-drawdown sale",
        "release": "Original trend-filter AND positive 60-day momentum must become false at an observable close (exit-day allowed), then true at a later close",
        "execution": "Native fills/risk first; filter only future ordinary pending new buys; no substitute or weight renormalization; independent 10-day cooldown remains",
        "persistence": "reentry_latches in simulation/paper state; missing flagged-account memory blocks resume; no old account or historical fill rewrite",
        "limitations": ["May leave capital idle and miss a recovery", "Historical research is not blind or a return guarantee", "Eligibility reset does not replace stop-loss, trailing-stop, portfolio drawdown or transaction costs"],
    }
