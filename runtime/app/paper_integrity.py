"""Versioned input anchors for forward paper accounts; no network or writes.

Appending sessions is allowed. Rewriting inputs already used by the account is
not: in particular, a newly rebased qfq series must not manufacture paper P&L.
These hashes detect revisions, not whether the original source was correct.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date

VERSION = "paper-input-anchor-1"


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def _number(value, *, optional=False):
    if value is None and optional:
        return None
    if isinstance(value, bool):
        raise ValueError("模拟盘价格锚点不能包含布尔数值")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("模拟盘价格锚点必须是有限数值")
    return number


def build_anchor(dataset, as_of, start=None):
    """Hash all previously consumed sessions, not merely the latest close."""
    calendar = dataset["calendar"]
    if not calendar:
        raise ValueError("模拟盘行情日历为空；停止推进")
    start = start or calendar[0]
    if (calendar != sorted(set(calendar)) or start not in calendar or as_of not in calendar
            or start > as_of):
        raise ValueError("模拟盘行情锚点日历不完整；不得重写旧净值")
    date.fromisoformat(as_of)
    date.fromisoformat(start)
    days = [day for day in calendar if start <= day <= as_of]
    universe = sorted(dataset["series"])
    hashes = {}
    for symbol in universe:
        rows = []
        for day in days:
            try:
                bar = dataset["series"][symbol][day]
                feature = dataset["features"][symbol][day]
                prices = [_number(bar[key]) for key in ("open", "high", "low", "close")]
                if min(prices) <= 0:
                    raise ValueError("模拟盘价格必须为正")
                feature_close = _number(feature["close"])
                if feature_close <= 0:
                    raise ValueError("模拟盘因子价格必须为正")
                rows.append([day, *prices, _number(bar.get("volume"), optional=True),
                             _number(bar.get("amount"), optional=True),
                             bar.get("source"), bar.get("adjust_mode"),
                             feature_close, feature.get("source")])
            except (KeyError, TypeError, OverflowError):
                raise ValueError(f"模拟盘缺少 {symbol} {day} 的价格快照；停止推进") from None
        hashes[symbol] = _hash(rows)
    # Known record-date entitlements cannot change underneath an old ledger.
    bundle = dataset.get("corporate_action_bundle") or {}
    actions = sorted((event for event in bundle.get("events", [])
                      if event.get("record_date", "9999") <= as_of), key=lambda event: str(event.get("id")))
    anchor = {"version": VERSION, "start": start, "as_of": as_of, "sessions": len(days),
              "universe": universe, "symbol_sha256": hashes,
              "execution_adjust_mode": dataset["metadata"]["execution_adjust_mode"],
              "requested_execution_mode": dataset["metadata"].get("requested_execution_mode",
                                                                    dataset["metadata"]["execution_adjust_mode"]),
              "past_actions_sha256": _hash(actions)}
    anchor["sha256"] = _hash(anchor)
    return anchor


def verify_anchor(stored, dataset, as_of):
    if not isinstance(stored, dict) or stored.get("version") != VERSION or stored.get("as_of") != as_of:
        raise ValueError("模拟盘价格锚点缺失或版本不支持；停止推进，保留原账本")
    expected = {key: value for key, value in stored.items() if key != "sha256"}
    if stored.get("sha256") != _hash(expected):
        raise ValueError("模拟盘价格锚点校验失败；停止推进，保留原账本")
    # The paper engine persists cooldowns and schedules rebalancing using this
    # calendar's integer indexes. A prepended history must not shift their origin.
    if not dataset.get("calendar") or dataset["calendar"][0] != stored.get("start"):
        raise ValueError("模拟盘日历起点已变化；禁止移动调仓与冷静期索引，请先核验历史补采")
    current = build_anchor(dataset, as_of, stored["start"])
    if current["sha256"] != stored["sha256"]:
        changed = [symbol for symbol in sorted(set(current["universe"]) | set(stored["universe"]))
                   if current["symbol_sha256"].get(symbol) != stored["symbol_sha256"].get(symbol)]
        detail = ", ".join(changed) or "日历、来源或公司行动"
        raise ValueError(f"模拟盘历史输入已变化（{detail}）；可能涉及复权重算，停止推进且不重写净值，请先核验来源")
    return current


def recover_initial_anchor(conn, account, state, dataset, expected_pending):
    """Only recover an untraded initial account from its immutable run inputs.

    An account with any paper history needs its original snapshots, not today's
    retroactive hash. The recovered source and its limitations remain explicit.
    """
    mode = state.get("requested_execution_mode", state.get("execution_adjust_mode", "qfq"))
    if (mode != "qfq" or state.get("positions") or state.get("trade_seq", 0) != 0
            or state.get("cash") != account["initial_cash"]
            or state.get("pending_date") != account["as_of"]
            or state.get("pending_reason") != "FORWARD_PAPER_INITIAL_SIGNAL"
            or state.get("pending_active") is not True or state.get("pending") != expected_pending):
        raise ValueError("旧模拟盘缺少原始价格锚点，不能用今日快照补写有交易账本；请保留账户并核验")
    counts = conn.execute("""SELECT
        (SELECT COUNT(*) FROM etf_lab_paper_equity WHERE account_id=?),
        (SELECT COUNT(*) FROM etf_lab_paper_trades WHERE account_id=?)""",
        (account["id"], account["id"])).fetchone()
    if tuple(counts) != (1, 0):
        raise ValueError("旧模拟盘已有净值历史或成交但缺少价格锚点；禁止自动迁移")
    equity = conn.execute("""SELECT trade_date,equity,cash,exposure,drawdown,positions_json
                             FROM etf_lab_paper_equity WHERE account_id=?""",
                          (account["id"],)).fetchone()
    try:
        initial_matches = (equity["trade_date"] == account["as_of"]
                           and _number(equity["equity"]) == _number(account["initial_cash"])
                           and _number(equity["cash"]) == _number(account["initial_cash"])
                           and _number(equity["exposure"]) == 0
                           and _number(equity["drawdown"]) == 0
                           and json.loads(equity["positions_json"]) == {})
    except (TypeError, ValueError):
        initial_matches = False
    if not initial_matches:
        raise ValueError("旧模拟盘唯一净值与初始现金、日期或空仓状态不符；禁止自动迁移")
    run = conn.execute("""SELECT r.experiment_id,e.dataset_json FROM etf_lab_runs r
                          JOIN etf_lab_experiments e ON e.id=r.experiment_id WHERE r.id=?""",
                       (account["source_run_id"],)).fetchone()
    if not run or json.loads(run["dataset_json"]).get("end") != account["as_of"]:
        raise ValueError("旧模拟盘初始化日缺少对应实验快照；禁止用今日数据冒充原记录")
    inputs = conn.execute("""SELECT symbol,trade_date,data_json FROM etf_lab_input_bars
                            WHERE experiment_id=? AND trade_date<=? ORDER BY trade_date,symbol""",
                          (run["experiment_id"], account["as_of"])).fetchall()
    source = {"calendar": [], "series": {}, "features": {},
              "metadata": {"execution_adjust_mode": "qfq", "requested_execution_mode": "qfq"}}
    for item in inputs:
        payload = json.loads(item["data_json"])
        symbol, day = item["symbol"], item["trade_date"]
        source["calendar"].append(day)
        source["series"].setdefault(symbol, {})[day] = payload["execution_bar"]
        source["features"].setdefault(symbol, {})[day] = {
            "close": payload["feature_close"], "source": payload.get("feature_source")}
    source["calendar"] = sorted(set(source["calendar"]))
    if not source["calendar"]:
        raise ValueError("旧模拟盘实验输入快照为空；停止推进")
    anchor = build_anchor(source, account["as_of"])
    verify_anchor(anchor, dataset, account["as_of"])
    recovery = {"kind": "INITIAL_UNTRADED_SOURCE_SNAPSHOT_MATCH", "source_run_id": account["source_run_id"],
                "source_experiment_id": run["experiment_id"], "as_of": account["as_of"],
                "note": "仅初始化账户；原实验全窗口价格及保存的待执行权重匹配，不宣称恢复了不存在的日内快照。"}
    return anchor, recovery
