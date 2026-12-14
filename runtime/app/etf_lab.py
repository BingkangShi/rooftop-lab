"""A-share ETF research and forward paper ledger client schema & remote sandbox adapter.

Schema, UI read payloads, and backend hydration remain on the client; all grid
search, holdout simulation, and paper stepping execute inside the Data Backend
remote sandbox (`/v1/backtest/sandbox/run`).
"""
from __future__ import annotations

import argparse
import json
import math
import threading
from contextlib import closing
from datetime import datetime, timezone

from .db import connect

VERSION = "etf-lab-1.7"
LEGACY_FEATURE_BASIS = "CURRENT_QFQ_SNAPSHOT"
UNIVERSE = ("588200", "516650", "510300", "512760", "159559",
            "159516", "159937", "512400", "562500", "510500")
NAMES = {"588200": "科创芯片ETF嘉实", "516650": "有色金属ETF华夏",
         "510300": "沪深300ETF", "512760": "芯片ETF国泰", "159559": "机器人ETF景顺",
         "159516": "半导体设备ETF国泰", "159937": "黄金ETF博时",
         "512400": "有色金属ETF南方", "562500": "机器人ETF华夏", "510500": "中证500ETF"}
SECTORS = {"588200": "SEMICONDUCTOR", "512760": "SEMICONDUCTOR", "159516": "SEMICONDUCTOR",
           "516650": "METALS", "512400": "METALS", "562500": "ROBOTICS", "159559": "ROBOTICS",
           "159937": "GOLD", "510300": "BROAD_EQUITY", "510500": "BROAD_EQUITY"}
STYLES = {
    "defensive": {
        "name": "稳健：低波动与趋势确认", "target_annual_return": .05,
        "description": "低波动优先，在中期趋势转正后分散持有；保留现金缓冲。",
        "advantages": ["分散三至四个标的并保留现金", "用低波动和回撤约束追涨"],
        "limitations": ["科技快速上涨时可能落后", "低波动不是本金保证"],
        "factor_weights": {"momentum_60d": .20, "momentum_120d": .15,
                           "low_volatility_20d": .45, "near_high_60d": .20},
        "risk": {"stop_loss": .07, "trailing_stop": .10, "max_drawdown": .16,
                 "max_position": .35, "max_exposure": .85, "cooldown_days": 10},
    },
    "balanced": {
        "name": "均衡：多周期动量轮动", "target_annual_return": .15,
        "description": "以中期动量为主，短期动量和低波动为辅，轮动两至三个ETF。",
        "advantages": ["兼顾趋势和风险惩罚", "降低单一动量窗口的依赖"],
        "limitations": ["震荡行情会反复调仓", "行业ETF相关性可能突然升高"],
        "factor_weights": {"momentum_20d": .20, "momentum_60d": .45,
                           "momentum_120d": .20, "low_volatility_20d": .15},
        "risk": {"stop_loss": .10, "trailing_stop": .14, "max_drawdown": .23,
                 "max_position": .50, "max_exposure": .98, "cooldown_days": 10},
    },
    "aggressive": {
        "name": "进取：强趋势与相对强度", "target_annual_return": .30,
        "description": "集中于已形成上升趋势、相对强度领先的ETF；不使用杠杆。",
        "advantages": ["强趋势中资金利用率高", "权重与退出纪律均可审计"],
        "limitations": ["集中与回撤风险较高", "30%仅为检验目标，不能保证实现"],
        "factor_weights": {"momentum_20d": .35, "momentum_60d": .30,
                           "momentum_120d": .20, "near_high_60d": .15},
        "risk": {"stop_loss": .12, "trailing_stop": .18, "max_drawdown": .30,
                 "max_position": .98, "max_exposure": .98, "cooldown_days": 10},
    },
}
DEFAULT_COSTS = {"commission_rate": .0003, "minimum_commission": 5.0,
                 "slippage_bps": 5.0, "sell_stamp_tax_rate": 0.0}
_RUN_LOCK = threading.Lock()
_PAPER_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS etf_lab_experiments(
 id INTEGER PRIMARY KEY, experiment_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
 status TEXT NOT NULL, protocol_json TEXT NOT NULL, dataset_json TEXT NOT NULL,
 error TEXT, completed_at TEXT);
CREATE TABLE IF NOT EXISTS etf_lab_runs(
 id INTEGER PRIMARY KEY, experiment_id INTEGER NOT NULL, model_key TEXT NOT NULL,
 phase TEXT NOT NULL, candidate_key TEXT NOT NULL, status TEXT NOT NULL,
 parameters_json TEXT NOT NULL, risk_json TEXT NOT NULL, costs_json TEXT NOT NULL,
 metrics_json TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS etf_lab_trades(
 id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, seq INTEGER NOT NULL,
 signal_date TEXT NOT NULL, trade_date TEXT NOT NULL, symbol TEXT NOT NULL,
 side TEXT NOT NULL, quantity INTEGER NOT NULL, reference_price REAL NOT NULL,
 fill_price REAL NOT NULL, commission REAL NOT NULL, slippage_cost REAL NOT NULL,
 cash_after REAL NOT NULL, reason TEXT NOT NULL, UNIQUE(run_id,seq));
CREATE TABLE IF NOT EXISTS etf_lab_equity(
 run_id INTEGER NOT NULL, trade_date TEXT NOT NULL, equity REAL NOT NULL,
 cash REAL NOT NULL, exposure REAL NOT NULL, drawdown REAL NOT NULL,
 positions_json TEXT NOT NULL, PRIMARY KEY(run_id,trade_date));
CREATE TABLE IF NOT EXISTS etf_lab_events(
 id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, trade_date TEXT NOT NULL,
 kind TEXT NOT NULL, details_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS etf_lab_input_bars(
 experiment_id INTEGER NOT NULL, symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
 data_json TEXT NOT NULL, PRIMARY KEY(experiment_id,symbol,trade_date));
CREATE TABLE IF NOT EXISTS etf_lab_paper_accounts(
 id INTEGER PRIMARY KEY, model_key TEXT NOT NULL, source_run_id INTEGER NOT NULL,
 created_at TEXT NOT NULL, status TEXT NOT NULL, as_of TEXT NOT NULL,
 initial_cash REAL NOT NULL, parameters_json TEXT NOT NULL, risk_json TEXT NOT NULL,
 costs_json TEXT NOT NULL, state_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS etf_lab_paper_equity(
 account_id INTEGER NOT NULL, trade_date TEXT NOT NULL, equity REAL NOT NULL,
 cash REAL NOT NULL, exposure REAL NOT NULL, drawdown REAL NOT NULL,
 positions_json TEXT NOT NULL, PRIMARY KEY(account_id,trade_date));
CREATE TABLE IF NOT EXISTS etf_lab_paper_trades(
 id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, seq INTEGER NOT NULL,
 trade_json TEXT NOT NULL, UNIQUE(account_id,seq));
CREATE TABLE IF NOT EXISTS etf_lab_paper_events(
 account_id INTEGER NOT NULL, trade_date TEXT NOT NULL, seq INTEGER NOT NULL,
 event_json TEXT NOT NULL, PRIMARY KEY(account_id,trade_date,seq));
"""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def ensure_schema():
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def validate_execution_mode(execution_mode):
    if execution_mode not in ("qfq", "none", "verified_none"):
        raise ValueError("execution_mode只能明确选择qfq、none或verified_none；默认qfq，不自动切换")
    return execution_mode


def _validate_initial_cash(initial_cash):
    val = float(initial_cash)
    if not math.isfinite(val) or not 1000 <= val <= 1e9:
        raise ValueError("初始研究资金须为1000至10亿元之间的有限数")
    return val


def _decode_run(row):
    result = dict(row)
    for key in ("parameters", "risk", "costs", "metrics"):
        result[key] = json.loads(result.pop(key + "_json"))
    return result


_REMOTE_ETF_LAB_SYNCED: set[str] = set()


def _as_json_str(obj, key, default_val):
    raw = obj.get(key + "_json")
    if isinstance(raw, str) and raw.strip():
        return raw
    val = obj.get(key, default_val)
    return val if isinstance(val, str) else json.dumps(val if val is not None else default_val, ensure_ascii=False, sort_keys=True)


def _ingest_etf_lab_remote_payload(res: dict) -> None:
    if not isinstance(res, dict):
        return
    ensure_schema()
    exps = list(res.get("experiments") or [])
    if isinstance(res.get("experiment"), dict):
        exps.append(res["experiment"])
    if isinstance(res.get("latest"), dict) and res["latest"].get("id") is not None:
        exps.append(res["latest"])

    runs = list(res.get("runs") or [])
    if isinstance(res.get("run"), dict):
        runs.append(res["run"])
    if isinstance(res.get("latest"), dict):
        for r in (res["latest"].get("runs") or []):
            if isinstance(r, dict):
                runs.append(r)
        for m in (res["latest"].get("models") or []) + (res["latest"].get("benchmarks") or []):
            if isinstance(m, dict) and m.get("id") is not None:
                runs.append(m)

    equity_rows = list(res.get("equity") or [])
    trade_rows = list(res.get("trades") or [])
    event_rows = list(res.get("events") or [])
    for r in runs:
        if not isinstance(r, dict) or r.get("id") is None:
            continue
        rid = int(r["id"])
        for pt in (r.get("curve") or r.get("equity") or []):
            if isinstance(pt, dict) and (pt.get("trade_date") or pt.get("date")):
                equity_rows.append({
                    "run_id": rid,
                    "trade_date": str(pt.get("trade_date") or pt.get("date"))[:10],
                    "equity": float(pt.get("equity") if pt.get("equity") is not None else pt.get("value", 0.0)),
                    "cash": float(pt.get("cash") or 0.0),
                    "exposure": float(pt.get("exposure") or 0.0),
                    "drawdown": float(pt.get("drawdown") or 0.0),
                    "positions_json": pt.get("positions_json") if isinstance(pt.get("positions_json"), str) else json.dumps(pt.get("positions") or {}, ensure_ascii=False),
                })
        for tr in (r.get("trades") or []):
            if isinstance(tr, dict):
                trade_rows.append({**tr, "run_id": int(tr.get("run_id") or rid)})
        for ev in (r.get("events") or []):
            if isinstance(ev, dict):
                event_rows.append({
                    "id": ev.get("id"),
                    "run_id": int(ev.get("run_id") or rid),
                    "trade_date": str(ev.get("trade_date") or ev.get("date") or "")[:10],
                    "kind": str(ev.get("kind") or "INFO"),
                    "details_json": ev.get("details_json") if isinstance(ev.get("details_json"), str) else json.dumps(ev, ensure_ascii=False),
                })

    paper_accounts = list(res.get("paper_accounts") or res.get("accounts") or [])
    if isinstance(res.get("paper"), dict) and isinstance(res["paper"].get("accounts"), list):
        paper_accounts.extend(res["paper"]["accounts"])
    paper_equity = list(res.get("paper_equity") or [])
    paper_trades = list(res.get("paper_trades") or [])
    paper_events = list(res.get("paper_events") or [])

    with closing(connect()) as conn, conn:
        for e in exps:
            if not isinstance(e, dict) or e.get("id") is None:
                continue
            eid = int(e["id"])
            ekey = str(e.get("experiment_key") or f"remote-exp-{eid}")
            if not e.get("protocol_json") and not isinstance(e.get("protocol"), dict):
                if "protocol" not in e and "dataset" not in e:
                    continue
            conn.execute(
                """INSERT OR IGNORE INTO etf_lab_experiments
                   (id, experiment_key, created_at, status, protocol_json, dataset_json, error, completed_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    eid,
                    ekey,
                    str(e.get("created_at") or _now()),
                    str(e.get("status") or "COMPLETE"),
                    _as_json_str(e, "protocol", {}),
                    _as_json_str(e, "dataset", {}),
                    e.get("error"),
                    e.get("completed_at"),
                ),
            )
        for r in runs:
            if not isinstance(r, dict) or r.get("id") is None or r.get("experiment_id") is None:
                continue
            conn.execute(
                """INSERT OR IGNORE INTO etf_lab_runs
                   (id, experiment_id, model_key, phase, candidate_key, status, parameters_json, risk_json, costs_json, metrics_json, error, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    int(r["id"]),
                    int(r["experiment_id"]),
                    str(r.get("model_key") or "balanced"),
                    str(r.get("phase") or "HOLDOUT"),
                    str(r.get("candidate_key") or r.get("model_key") or "cand"),
                    str(r.get("status") or "COMPLETE"),
                    _as_json_str(r, "parameters", {}),
                    _as_json_str(r, "risk", {}),
                    _as_json_str(r, "costs", DEFAULT_COSTS),
                    _as_json_str(r, "metrics", {}),
                    r.get("error"),
                    str(r.get("created_at") or _now()),
                ),
            )
        for eq in equity_rows:
            if not isinstance(eq, dict) or eq.get("run_id") is None or not (eq.get("trade_date") or eq.get("date")):
                continue
            td = str(eq.get("trade_date") or eq.get("date"))[:10]
            eq_val = float(eq.get("equity") if eq.get("equity") is not None else eq.get("value", 0.0))
            conn.execute(
                """INSERT OR IGNORE INTO etf_lab_equity
                   (run_id, trade_date, equity, cash, exposure, drawdown, positions_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    int(eq["run_id"]),
                    td,
                    eq_val,
                    float(eq.get("cash") or 0.0),
                    float(eq.get("exposure") or 0.0),
                    float(eq.get("drawdown") or 0.0),
                    _as_json_str(eq, "positions", {}),
                ),
            )
        for tr in trade_rows:
            if not isinstance(tr, dict) or tr.get("run_id") is None or tr.get("seq") is None:
                continue
            conn.execute(
                """INSERT OR IGNORE INTO etf_lab_trades
                   (run_id, seq, signal_date, trade_date, symbol, side, quantity, reference_price, fill_price, commission, slippage_cost, cash_after, reason)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    int(tr["run_id"]),
                    int(tr["seq"]),
                    str(tr.get("signal_date") or tr.get("trade_date") or ""),
                    str(tr.get("trade_date") or ""),
                    str(tr.get("symbol") or ""),
                    str(tr.get("side") or "BUY"),
                    int(tr.get("quantity") or 0),
                    float(tr.get("reference_price") or tr.get("fill_price") or 0.0),
                    float(tr.get("fill_price") or 0.0),
                    float(tr.get("commission") or 0.0),
                    float(tr.get("slippage_cost") or 0.0),
                    float(tr.get("cash_after") or 0.0),
                    str(tr.get("reason") or "SIGNAL"),
                ),
            )
        for ev in event_rows:
            if not isinstance(ev, dict) or ev.get("run_id") is None or not (ev.get("trade_date") or ev.get("date")):
                continue
            td = str(ev.get("trade_date") or ev.get("date"))[:10]
            det_str = ev.get("details_json") if isinstance(ev.get("details_json"), str) else json.dumps(ev.get("details") if isinstance(ev.get("details"), dict) else ev, ensure_ascii=False)
            if ev.get("id") is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO etf_lab_events(id, run_id, trade_date, kind, details_json) VALUES (?,?,?,?,?)",
                    (int(ev["id"]), int(ev["run_id"]), td, str(ev.get("kind") or "INFO"), det_str),
                )
            else:
                exists_ev = conn.execute(
                    "SELECT 1 FROM etf_lab_events WHERE run_id=? AND trade_date=? AND kind=? LIMIT 1",
                    (int(ev["run_id"]), td, str(ev.get("kind") or "INFO")),
                ).fetchone()
                if not exists_ev:
                    conn.execute(
                        "INSERT INTO etf_lab_events(run_id, trade_date, kind, details_json) VALUES (?,?,?,?)",
                        (int(ev["run_id"]), td, str(ev.get("kind") or "INFO"), det_str),
                    )

        local_pa_cnt = int(conn.execute("SELECT COUNT(*) FROM etf_lab_paper_accounts").fetchone()[0])
        if local_pa_cnt == 0 or res.get("force_paper_upsert"):
            for pa in paper_accounts:
                if not isinstance(pa, dict) or pa.get("id") is None:
                    continue
                aid = int(pa["id"])
                conn.execute(
                    """INSERT OR REPLACE INTO etf_lab_paper_accounts
                       (id, model_key, source_run_id, created_at, status, as_of, initial_cash, parameters_json, risk_json, costs_json, state_json)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        aid,
                        str(pa.get("model_key") or "balanced"),
                        int(pa.get("source_run_id") or 0),
                        str(pa.get("created_at") or _now()),
                        str(pa.get("status") or "ACTIVE"),
                        str(pa.get("as_of") or ""),
                        float(pa.get("initial_cash") or 9000.0),
                        _as_json_str(pa, "parameters", {}),
                        _as_json_str(pa, "risk", {}),
                        _as_json_str(pa, "costs", DEFAULT_COSTS),
                        _as_json_str(pa, "state", {}),
                    ),
                )
                for peq in (pa.get("curve") or []):
                    if isinstance(peq, dict) and (peq.get("trade_date") or peq.get("date")):
                        paper_equity.append({**peq, "account_id": aid})
                for seq_idx, ptr in enumerate(pa.get("trades") or []):
                    if isinstance(ptr, dict):
                        paper_trades.append({
                            "account_id": aid,
                            "seq": int(ptr.get("seq") if ptr.get("seq") is not None else seq_idx),
                            "trade_json": ptr.get("trade_json") if isinstance(ptr.get("trade_json"), str) else json.dumps(ptr, ensure_ascii=False),
                        })
                for seq_idx, pev in enumerate(pa.get("events") or []):
                    if isinstance(pev, dict):
                        paper_events.append({
                            "account_id": aid,
                            "trade_date": str(pev.get("trade_date") or pev.get("date") or pa.get("as_of") or "")[:10],
                            "seq": int(pev.get("seq") if pev.get("seq") is not None else seq_idx),
                            "event_json": pev.get("event_json") if isinstance(pev.get("event_json"), str) else json.dumps(pev, ensure_ascii=False),
                        })
            for peq in paper_equity:
                if not isinstance(peq, dict) or peq.get("account_id") is None or not (peq.get("trade_date") or peq.get("date")):
                    continue
                conn.execute(
                    """INSERT OR REPLACE INTO etf_lab_paper_equity
                       (account_id, trade_date, equity, cash, exposure, drawdown, positions_json)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        int(peq["account_id"]),
                        str(peq.get("trade_date") or peq.get("date"))[:10],
                        float(peq.get("equity") if peq.get("equity") is not None else peq.get("value", 0.0)),
                        float(peq.get("cash") or 0.0),
                        float(peq.get("exposure") or 0.0),
                        float(peq.get("drawdown") or 0.0),
                        _as_json_str(peq, "positions", {}),
                    ),
                )
            for ptr in paper_trades:
                if not isinstance(ptr, dict) or ptr.get("account_id") is None or ptr.get("seq") is None:
                    continue
                tjson = ptr.get("trade_json") if isinstance(ptr.get("trade_json"), str) else json.dumps(ptr.get("trade") or ptr, ensure_ascii=False)
                conn.execute(
                    "INSERT OR REPLACE INTO etf_lab_paper_trades(account_id, seq, trade_json) VALUES (?,?,?)",
                    (int(ptr["account_id"]), int(ptr["seq"]), tjson),
                )
            for pev in paper_events:
                if not isinstance(pev, dict) or pev.get("account_id") is None or not pev.get("trade_date") or pev.get("seq") is None:
                    continue
                ejson = pev.get("event_json") if isinstance(pev.get("event_json"), str) else json.dumps(pev.get("event") or pev, ensure_ascii=False)
                conn.execute(
                    "INSERT OR REPLACE INTO etf_lab_paper_events(account_id, trade_date, seq, event_json) VALUES (?,?,?,?)",
                    (int(pev["account_id"]), str(pev["trade_date"])[:10], int(pev["seq"]), ejson),
                )


def _ensure_remote_etf_portfolio_research_hydrated(*, experiment_id: int | None = None, run_id: int | None = None) -> None:
    from .db import connect as _default_connect
    if connect is not _default_connect:
        return
    from . import on_demand_remote
    on_demand_remote.hydrate_etf_portfolio_research_from_backend(experiment_id=experiment_id, run_id=run_id)


_ensure_remote_etf_lab_hydrated = _ensure_remote_etf_portfolio_research_hydrated


def run_research(initial_cash=9000., max_candidates=24, selected_styles=None, execution_mode="qfq", *, defensive_reentry_rearm=False):
    """Delegate ETF Lab grid research to Data Backend remote sandbox (`/v1/backtest/sandbox/run`)."""
    from . import remote_backtest

    if type(defensive_reentry_rearm) is not bool:
        raise ValueError("defensive_reentry_rearm必须是布尔值")
    cash_val = _validate_initial_cash(initial_cash)
    maximum = min(24, max(1, int(max_candidates)))
    styles = list(STYLES) if selected_styles is None else list(selected_styles)
    if not styles or any(s not in STYLES for s in styles):
        raise ValueError("必须选择已定义的投资风格")
    mode = validate_execution_mode(execution_mode)

    if not _RUN_LOCK.acquire(blocking=False):
        raise ValueError("ETF研究正在运行，请等待当前任务完成")
    try:
        ensure_schema()
        res = remote_backtest.run_remote_sandbox(
            "etf_lab_research",
            parameters={
                "initial_cash": cash_val,
                "max_candidates": maximum,
                "selected_styles": styles,
                "execution_mode": mode,
                "defensive_reentry_rearm": defensive_reentry_rearm,
            },
            timeout=170.0,
        )
        if isinstance(res, dict):
            _ingest_etf_lab_remote_payload(res)
            exp_id = res.get("id") or (res.get("experiment") or {}).get("id")
            if exp_id is not None:
                try:
                    return experiment_payload(int(exp_id))
                except Exception:
                    return res
        return res
    finally:
        _RUN_LOCK.release()


def run_payload(run_id):
    ensure_schema()
    _ensure_remote_etf_portfolio_research_hydrated(run_id=int(run_id))
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM etf_lab_runs WHERE id=?", (int(run_id),)).fetchone()
        if not row:
            raise ValueError("不存在该ETF研究记录")
        result = _decode_run(row)
        result["curve"] = [dict(r) for r in conn.execute("SELECT trade_date date,equity value,equity,cash,exposure,drawdown FROM etf_lab_equity WHERE run_id=? ORDER BY trade_date", (run_id,))]
        result["trades"] = [dict(r) for r in conn.execute("SELECT * FROM etf_lab_trades WHERE run_id=? ORDER BY seq", (run_id,))]
        result["events"] = [json.loads(r[0]) for r in conn.execute("SELECT details_json FROM etf_lab_events WHERE run_id=? ORDER BY id", (run_id,))]
        receivables = {e["date"]: e["receivables"] for e in result["events"] if e.get("kind") == "CORPORATE_LEDGER_BALANCE"}
        for item in result["curve"]:
            item["receivables"] = receivables.get(item["date"], 0.)
    return result


def experiment_payload(experiment_id):
    ensure_schema()
    _ensure_remote_etf_portfolio_research_hydrated(experiment_id=int(experiment_id))
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM etf_lab_experiments WHERE id=?", (experiment_id,)).fetchone()
        if not row:
            raise ValueError("不存在该实验")
        result = dict(row)
        result["protocol"] = json.loads(result.pop("protocol_json"))
        result["dataset"] = json.loads(result.pop("dataset_json"))
        result["input_snapshot_rows"] = conn.execute("SELECT COUNT(*) FROM etf_lab_input_bars WHERE experiment_id=?", (experiment_id,)).fetchone()[0]
        if result["status"] == "ARCHIVED_RESEARCH":
            from .etf_study_archive import verify_saved_archive
            result.update(verify_saved_archive(conn, row))
        runs = [_decode_run(r) for r in conn.execute("SELECT * FROM etf_lab_runs WHERE experiment_id=? ORDER BY id", (experiment_id,))]
    result["runs"] = runs
    result["cost_sensitivity_note"] = "整手、现金及含费成本止损会改变成交路径；加大费用后的收益不保证单调降低。"
    saved_styles = result["protocol"].get("styles", STYLES)
    result["models"] = [{**saved_styles[r["model_key"]], **run_payload(r["id"])}
                        for r in runs if r["phase"] == "HOLDOUT"]
    result["benchmarks"] = [run_payload(r["id"]) for r in runs if r["phase"] == "BENCHMARK"]
    for model in result["models"]:
        model["factor_weights"] = model["parameters"]["factor_weights"]
        if result["benchmarks"]:
            benchmark = result["benchmarks"][0]
            values = {row["date"]: row["value"] for row in benchmark["curve"]}
            for row in model["curve"]:
                row["benchmark"] = values.get(row["date"])
            model["benchmark_name"] = "沪深300ETF买入持有（同费用/整手）"
            model["metrics"]["benchmark_return"] = benchmark["metrics"]["total_return"]
    return result


def lab_payload(limit=12, execution_mode="qfq"):
    from . import on_demand_remote, remote_backtest

    validate_execution_mode(execution_mode)
    ensure_schema()
    _ensure_remote_etf_portfolio_research_hydrated()
    with closing(connect()) as conn:
        experiments = [dict(r) for r in conn.execute("SELECT id,created_at,status,error FROM etf_lab_experiments ORDER BY id DESC LIMIT ?", (min(100, max(1, int(limit))),))]
        latest = conn.execute("SELECT id FROM etf_lab_experiments WHERE status!='ARCHIVED_RESEARCH' ORDER BY id DESC LIMIT 1").fetchone()
    latest_payload = experiment_payload(latest["id"]) if latest else None
    if latest_payload and isinstance(latest_payload.get("dataset"), dict) and latest_payload["dataset"]:
        data = latest_payload["dataset"]
        data_status, data_error = "READY_FOR_RESEARCH", None
    elif remote_backtest.has_remote_sandbox() or on_demand_remote.is_live_remote_enabled(need_market=True):
        data = {}
        data_status, data_error = "READY_FOR_RESEARCH", None
    else:
        data = {}
        data_status, data_error = "INCOMPLETE", "请先连接数据后端沙箱后运行 ETF 组合研究"
    return {
        "version": VERSION,
        "analysis_only": True,
        "order_execution_enabled": False,
        "universe": [{"symbol": s, "name": NAMES[s]} for s in UNIVERSE],
        "styles": [dict(v, key=k) for k, v in STYLES.items()],
        "default_costs": DEFAULT_COSTS,
        "default_execution_mode": "qfq",
        "data_status": data_status,
        "data_error": data_error,
        "data": data,
        "experiments": experiments,
        "running": _RUN_LOCK.locked(),
        "latest": latest_payload,
    }


def paper_payload():
    ensure_schema()
    _ensure_remote_etf_lab_hydrated()
    accounts = []
    with closing(connect()) as conn:
        for row in conn.execute("SELECT * FROM etf_lab_paper_accounts WHERE status='ACTIVE' ORDER BY id"):
            account = dict(row)
            for key in ("parameters", "risk", "costs", "state"):
                account[key] = json.loads(account.pop(key + "_json"))
            source = conn.execute("SELECT e.id,e.protocol_json FROM etf_lab_runs r JOIN etf_lab_experiments e ON e.id=r.experiment_id WHERE r.id=?", (account["source_run_id"],)).fetchone()
            source_protocol = json.loads(source["protocol_json"]) if source else {}
            account.update(
                source_experiment_id=source["id"] if source else None,
                source_engine=source_protocol.get("source_engine", source_protocol.get("version")),
                research_type=source_protocol.get("research_type", "GRID_RESEARCH") if source else None,
            )
            account["curve"] = [dict(r) for r in conn.execute("SELECT trade_date date,equity value,equity,cash,exposure,drawdown FROM etf_lab_paper_equity WHERE account_id=? ORDER BY trade_date", (account["id"],))]
            account["trades"] = [json.loads(r[0]) for r in conn.execute("SELECT trade_json FROM etf_lab_paper_trades WHERE account_id=? ORDER BY seq", (account["id"],))]
            account["events"] = [json.loads(r[0]) for r in conn.execute("SELECT event_json FROM etf_lab_paper_events WHERE account_id=? ORDER BY trade_date,seq", (account["id"],))]
            receivables = {e["date"]: e["receivables"] for e in account["events"] if e.get("kind") == "CORPORATE_LEDGER_BALANCE"}
            for item in account["curve"]:
                item["receivables"] = receivables.get(item["date"], 0.)
            accounts.append(account)
    return {
        "analysis_only": True,
        "mode": "FORWARD_PAPER_ONLY",
        "accounts": accounts,
        "note": "新模拟盘从创建时的最新收盘开始，仅新增交易日才成交。",
    }


def step_paper(model_key=None, reset=False, initial_cash=9000., execution_mode="qfq"):
    """Delegate ETF Lab paper stepping to Data Backend remote sandbox (`/v1/backtest/sandbox/run`)."""
    from . import remote_backtest

    if not _PAPER_LOCK.acquire(blocking=False):
        raise ValueError("模拟盘正在更新")
    try:
        cash_val = _validate_initial_cash(initial_cash)
        if not isinstance(reset, bool):
            raise ValueError("reset必须是布尔值")
        mode = validate_execution_mode(execution_mode)
        models = [model_key] if model_key else list(STYLES)
        if any(s not in STYLES for s in models):
            raise ValueError("未知投资风格")
        ensure_schema()
        res = remote_backtest.run_remote_sandbox(
            "etf_lab_paper",
            parameters={
                "model_key": model_key,
                "reset": reset,
                "initial_cash": cash_val,
                "execution_mode": mode,
            },
            timeout=120.0,
        )
        if isinstance(res, dict):
            _ingest_etf_lab_remote_payload({**res, "force_paper_upsert": True})
            if "accounts" in res and "mode" in res:
                return res
        return paper_payload()
    finally:
        _PAPER_LOCK.release()


def main(argv=None):
    parser = argparse.ArgumentParser(description="ETF research client CLI; never submits real orders")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--paper", action="store_true")
    parser.add_argument("--initial-cash", type=float, default=9000.)
    parser.add_argument("--max-candidates", type=int, default=24)
    parser.add_argument("--defensive-reentry-rearm", action="store_true")
    parser.add_argument("--execution-mode", choices=("qfq", "none", "verified_none"), default="qfq")
    args = parser.parse_args(argv)
    if args.defensive_reentry_rearm and (not args.run or args.paper):
        parser.error("--defensive-reentry-rearm 仅能与 --run 单独研究模式使用；不能改动既有模拟盘")
    if args.run:
        result = run_research(args.initial_cash, args.max_candidates, execution_mode=args.execution_mode,
                              defensive_reentry_rearm=args.defensive_reentry_rearm)
        print(_json({"experiment_id": result.get("id"), "status": result.get("status"), "data": result.get("dataset"),
                     "models": [{"style": m["model_key"], "run_id": m["id"], "metrics": m["metrics"]} for m in result.get("models", [])]}))
    elif args.paper:
        result = step_paper(initial_cash=args.initial_cash, execution_mode=args.execution_mode)
        print(_json({"mode": result["mode"], "accounts": [{"id": a["id"], "style": a["model_key"], "as_of": a["as_of"], "trades": len(a["trades"])} for a in result["accounts"]]}))
    else:
        result = lab_payload(execution_mode=args.execution_mode)
        print(_json({"data_status": result["data_status"], "error": result["data_error"], "experiments": result["experiments"]}))


if __name__ == "__main__":
    main()
