"""Factor & strategy research catalogue and remote sandbox delegation.

Catalogue metadata and local SQLite summary persistence live here; all backtest
execution and factor evaluation run inside the Data Backend sandbox pool
(`/v1/backtest/sandbox/run`). Nothing in this module connects to a broker or
executes local AKQuant matching.
"""

from __future__ import annotations

import json
import math
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import DATA_LAKE, connect


STRATEGIES = (
    {
        "key": "ma_trend_20_60", "name": "20/60 日均线趋势", "category": "趋势",
        "description": "收盘后计算MA20/MA60；MA20高于MA60入场，反向退出，下一交易日开盘执行。",
        "implementation": "akquant_functional_ma", "factors": ("momentum_20d",),
        "risk": dict(stop_loss_pct=.07, take_profit_pct=.20, trailing_stop_pct=.08,
                     max_position_pct=.35, max_drawdown_pct=.16, max_daily_loss_pct=.035,
                     turnover_limit=8.0, liquidity_rule="近20日平均成交额不足2000万元时禁止产生新信号"),
    },
    {
        "key": "mean_reversion_z20", "name": "20 日价格偏离反转", "category": "均值回归",
        "description": "收盘低于MA20一个标准差时研究入场，回到均线退出，下一交易日开盘执行。",
        "implementation": "akquant_functional_zscore", "factors": ("price_reversion_z20", "volatility_20d"),
        "risk": dict(stop_loss_pct=.05, take_profit_pct=.10, trailing_stop_pct=.04,
                     max_position_pct=.25, max_drawdown_pct=.10, max_daily_loss_pct=.025,
                     turnover_limit=12.0, liquidity_rule="近20日平均成交额不足3000万元时禁止产生新信号"),
    },
    {
        "key": "breakout_20", "name": "20 日高点突破", "category": "突破",
        "description": "收盘突破此前20日收盘高点时入场，跌破10日收盘低点退出，下一交易日开盘执行。",
        "implementation": "akquant_functional_breakout", "factors": ("momentum_20d", "volume_acceleration_5d"),
        "risk": dict(stop_loss_pct=.06, take_profit_pct=.18, trailing_stop_pct=.07,
                     max_position_pct=.30, max_drawdown_pct=.14, max_daily_loss_pct=.03,
                     turnover_limit=10.0, liquidity_rule="突破日成交量需高于20日均量，否则不产生新信号"),
    },
)

FACTORS = (
    ("momentum_20d", "20 日动量", "动量", "Delta(Close, 20) / Delay(Close, 20)", 1,
     "20 日价格变化率，正向因子。"),
    ("price_reversion_z20", "20 日价格反转 Z 值", "反转", "(Ts_Mean(Close, 20) - Close) / Ts_Std(Close, 20)", 1,
     "价格越低于20日均线，数值越高。"),
    ("volatility_20d", "20 日实现波动", "风险", "Ts_Std(Close / Delay(Close, 1) - 1, 20)", -1,
     "日收益率20日标准差，风险惩罚方向。"),
    ("volume_acceleration_5d", "5 日量能加速度", "量价", "Delta(Volume, 5) / Ts_Mean(Volume, 20)", 1,
     "5日成交量变化相对20日均量。"),
)

FACTOR_PROFILES = {
    "momentum_20d": {
        "advantages": ["趋势延续期逻辑直观", "表达式简单、可审计", "与趋势策略容易组合"],
        "limitations": ["震荡期容易反复失效", "急跌时回撤可能放大", "对回看窗口较敏感"],
    },
    "price_reversion_z20": {
        "advantages": ["适合寻找短期过度悲观", "与逆向情绪纪律一致", "信号尺度经过波动标准化"],
        "limitations": ["下跌趋势中可能持续接刀", "均值本身会移动", "必须配合止损和基本面排雷"],
    },
    "volatility_20d": {
        "advantages": ["可直接作为风险惩罚项", "有助于控制组合波动", "不依赖价格绝对水平"],
        "limitations": ["低波动不等于低风险", "突发事件前可能失真", "单独使用通常不是买入信号"],
    },
    "volume_acceleration_5d": {
        "advantages": ["能识别资金关注度变化", "可作为突破信号确认", "和纯价格因子互补"],
        "limitations": ["放量也可能对应出货", "不同标的成交口径不完全一致", "容易受单日异常成交干扰"],
    },
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if hasattr(value, "item"):
        return _json_value(value.item())
    return str(value)


def seed_research_catalog() -> None:
    now = utcnow()
    with closing(connect()) as conn:
        for item in STRATEGIES:
            conn.execute(
                """INSERT INTO strategies(strategy_key,name,category,description,implementation,
                   source_framework,version,status,created_at,updated_at) VALUES(?,?,?,?,?,'AKQuant (Remote Sandbox)','0.1','RESEARCH',?,?)
                   ON CONFLICT(strategy_key) DO UPDATE SET name=excluded.name,description=excluded.description,
                   implementation=excluded.implementation,updated_at=excluded.updated_at""",
                (item["key"], item["name"], item["category"], item["description"], item["implementation"], now, now),
            )
            strategy_id = conn.execute("SELECT id FROM strategies WHERE strategy_key=?", (item["key"],)).fetchone()[0]
            risk = item["risk"]
            stress = json.dumps({"gap_down": "按-8%跳空重算", "liquidity_freeze": "无法成交时不假定红线成交",
                                 "correlation_spike": "相关性升至0.9时重算组合回撤"}, ensure_ascii=False)
            conn.execute(
                """INSERT INTO strategy_risk_policies(strategy_id,stop_loss_pct,take_profit_pct,trailing_stop_pct,
                   max_position_pct,max_drawdown_pct,max_daily_loss_pct,turnover_limit,liquidity_rule,
                   stress_rules_json,version,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'0.1',?)
                   ON CONFLICT(strategy_id) DO UPDATE SET stop_loss_pct=excluded.stop_loss_pct,
                   take_profit_pct=excluded.take_profit_pct,trailing_stop_pct=excluded.trailing_stop_pct,
                   max_position_pct=excluded.max_position_pct,max_drawdown_pct=excluded.max_drawdown_pct,
                   max_daily_loss_pct=excluded.max_daily_loss_pct,turnover_limit=excluded.turnover_limit,
                   liquidity_rule=excluded.liquidity_rule,stress_rules_json=excluded.stress_rules_json,
                   updated_at=excluded.updated_at""",
                (strategy_id, risk["stop_loss_pct"], risk["take_profit_pct"], risk["trailing_stop_pct"],
                 risk["max_position_pct"], risk["max_drawdown_pct"], risk["max_daily_loss_pct"],
                 risk["turnover_limit"], risk["liquidity_rule"], stress, now),
            )
        for key, name, family, expression, direction, description in FACTORS:
            conn.execute(
                """INSERT INTO factors(factor_key,name,family,expression,direction,description,
                   source_framework,version,status,created_at) VALUES(?,?,?,?,?,?,'AKQuant FactorEngine (Remote Sandbox)','0.1','RESEARCH',?)
                   ON CONFLICT(factor_key) DO UPDATE SET name=excluded.name,expression=excluded.expression,
                   description=excluded.description""", (key, name, family, expression, direction, description, now),
            )
        for item in STRATEGIES:
            strategy_id = conn.execute("SELECT id FROM strategies WHERE strategy_key=?", (item["key"],)).fetchone()[0]
            for factor_key in item["factors"]:
                factor_id = conn.execute("SELECT id FROM factors WHERE factor_key=?", (factor_key,)).fetchone()[0]
                conn.execute("INSERT OR REPLACE INTO strategy_factors(strategy_id,factor_id,weight,role) VALUES(?,?,1,'SIGNAL')",
                             (strategy_id, factor_id))
        conn.commit()


def run_backtest(strategy_key: str, symbol: str = "512400") -> dict:
    """Delegate single-asset strategy backtest to Data Backend sandbox and persist run summary locally."""
    from . import remote_backtest

    seed_research_catalog()
    with closing(connect()) as conn:
        row = conn.execute(
            """SELECT s.id, s.strategy_key FROM strategies s
               JOIN strategy_risk_policies r ON r.strategy_id = s.id
               WHERE s.strategy_key = ?""",
            (strategy_key,),
        ).fetchone()
        if not row:
            raise ValueError("未知策略")
        strategy_id = int(row["id"])
        started = utcnow()
        cursor = conn.execute(
            """INSERT INTO backtest_runs(strategy_id,asset_symbol,framework,started_at,status,config_json)
               VALUES(?,?,'AKQuant (Remote Sandbox)',?,'RUNNING',?)""",
            (strategy_id, symbol, started, json.dumps({"strategy_key": strategy_key, "symbol": symbol}, ensure_ascii=False)),
        )
        run_id = int(cursor.lastrowid)
        conn.commit()

    try:
        remote_out = remote_backtest.run_remote_sandbox(
            "research_backtest",
            parameters={"strategy_key": strategy_key, "symbol": symbol},
        )
        output = dict(remote_out) if isinstance(remote_out, dict) else {}
        output["run_id"] = run_id
        output.setdefault("strategy_key", strategy_key)
        output.setdefault("symbol", symbol)
        metrics = output.get("metrics") if isinstance(output.get("metrics"), dict) else {}
        curve = output.get("equity_curve") if isinstance(output.get("equity_curve"), list) else []
        benchmark_curve = output.get("benchmark_curve") if isinstance(output.get("benchmark_curve"), list) else []
        cfg_obj = output.get("config") if isinstance(output.get("config"), dict) else {"strategy_key": strategy_key, "symbol": symbol}
        raw_path = DATA_LAKE / "research" / "backtests" / f"backtest_{run_id}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        with closing(connect()) as conn:
            conn.execute(
                """UPDATE backtest_runs
                   SET finished_at=?, status='SUCCESS', data_start=?, data_end=?, config_json=?, metrics_json=?, equity_json=?, raw_path=?
                   WHERE id=?""",
                (
                    utcnow(),
                    output.get("data_start"),
                    output.get("data_end"),
                    json.dumps(cfg_obj, ensure_ascii=False),
                    json.dumps(metrics, ensure_ascii=False),
                    json.dumps({"strategy": curve, "benchmark": benchmark_curve}, ensure_ascii=False),
                    str(raw_path),
                    run_id,
                ),
            )
            conn.commit()
        _STRATEGY_CATALOG_MEM["sig"] = None
        return output
    except Exception as exc:
        with closing(connect()) as conn:
            conn.execute("UPDATE backtest_runs SET finished_at=?,status='FAILED',error=? WHERE id=?", (utcnow(), str(exc), run_id))
            conn.commit()
        raise


def run_factor(factor_key: str) -> dict:
    """Delegate cross-sectional research factor run to Data Backend sandbox and persist summary locally."""
    from . import remote_backtest

    seed_research_catalog()
    with closing(connect()) as conn:
        factor = conn.execute("SELECT * FROM factors WHERE factor_key=?", (factor_key,)).fetchone()
        if not factor:
            raise ValueError("未知因子")
        cursor = conn.execute(
            "INSERT INTO factor_runs(factor_id,universe,started_at,status,params_json) VALUES(?,?,?,'RUNNING',?)",
            (factor["id"], "", utcnow(), json.dumps({"forward_days": 5}, ensure_ascii=False)),
        )
        run_id = int(cursor.lastrowid)
        conn.commit()

    try:
        remote_out = remote_backtest.run_remote_sandbox(
            "research_factor",
            parameters={"factor_key": factor_key},
        )
        output = dict(remote_out) if isinstance(remote_out, dict) else {}
        output["run_id"] = run_id
        output.setdefault("factor_key", factor_key)
        output.setdefault("expression", factor["expression"])
        metrics = output.get("metrics") if isinstance(output.get("metrics"), dict) else {}
        metrics = {k: _json_value(v) for k, v in metrics.items()}
        output["metrics"] = metrics
        row_count = int(output.get("row_count") or 0)
        coverage = _json_value(output.get("coverage") if output.get("coverage") is not None else 1.0)
        universe_str = str(output.get("universe") or "")
        params_obj = output.get("config") if isinstance(output.get("config"), dict) else {"forward_days": 5}
        raw_path = DATA_LAKE / "research" / "factors" / f"factor_{run_id}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        with closing(connect()) as conn:
            conn.execute(
                """UPDATE factor_runs SET finished_at=?,status='SUCCESS',universe=?,row_count=?,ic=?,rank_ic=?,coverage=?,
                   params_json=?,metrics_json=?,raw_path=? WHERE id=?""",
                (
                    utcnow(),
                    universe_str,
                    row_count,
                    metrics.get("ic"),
                    metrics.get("rank_ic"),
                    coverage,
                    json.dumps(params_obj, ensure_ascii=False),
                    json.dumps(metrics, ensure_ascii=False),
                    str(raw_path),
                    run_id,
                ),
            )
            conn.commit()
        _STRATEGY_CATALOG_MEM["sig"] = None
        return output
    except Exception as exc:
        with closing(connect()) as conn:
            conn.execute("UPDATE factor_runs SET finished_at=?,status='FAILED',error=? WHERE id=?", (utcnow(), str(exc), run_id))
            conn.commit()
        raise


_REMOTE_STRATEGY_CATALOG_SYNCED: set[str] = set()
_REMOTE_STRATEGY_LAB_SYNCED = _REMOTE_STRATEGY_CATALOG_SYNCED


def _hydrate_strategy_catalog_from_backend_impl() -> bool:
    from .db import connect as _default_connect
    if connect is not _default_connect:
        return False
    from . import data_backend_client, on_demand_remote
    if not on_demand_remote.is_live_remote_enabled():
        return False
    ident = on_demand_remote._backend_identity()
    with closing(connect()) as conn:
        bt_cnt = int(conn.execute("SELECT COUNT(*) FROM backtest_runs").fetchone()[0])
        fr_cnt = int(conn.execute("SELECT COUNT(*) FROM factor_runs").fetchone()[0])
        st_cnt = int(conn.execute("SELECT COUNT(*) FROM strategies").fetchone()[0])
    if bt_cnt > 0 and fr_cnt > 0 and st_cnt >= 10:
        return False
    if ident in _REMOTE_STRATEGY_CATALOG_SYNCED and (bt_cnt > 0 or fr_cnt > 0):
        return False
    _REMOTE_STRATEGY_CATALOG_SYNCED.add(ident)

    try:
        res = data_backend_client.domain_strategy_catalog()
    except Exception:
        return False
    if not isinstance(res, dict):
        return False

    now_iso = utcnow()
    with closing(connect()) as conn, conn:
        for st in (res.get("strategies") or []):
            if not isinstance(st, dict) or not st.get("strategy_key"):
                continue
            skey = str(st["strategy_key"])
            conn.execute(
                """INSERT OR IGNORE INTO strategies
                   (strategy_key, name, category, description, implementation, source_framework, version, status, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    skey,
                    str(st.get("name") or skey),
                    str(st.get("category") or "趋势"),
                    str(st.get("description") or ""),
                    str(st.get("implementation") or "remote_sandbox"),
                    str(st.get("source_framework") or "AKQuant (Remote Sandbox)"),
                    str(st.get("version") or "0.1"),
                    str(st.get("status") or "RESEARCH"),
                    str(st.get("created_at") or now_iso),
                    str(st.get("updated_at") or now_iso),
                ),
            )
            sid_row = conn.execute("SELECT id FROM strategies WHERE strategy_key=?", (skey,)).fetchone()
            if sid_row and (st.get("stop_loss_pct") is not None or isinstance(st.get("risk_policy"), dict)):
                rp = st.get("risk_policy") if isinstance(st.get("risk_policy"), dict) else st
                stress_val = rp.get("stress_rules_json")
                if not isinstance(stress_val, str):
                    stress_val = json.dumps(rp.get("stress_rules") or {}, ensure_ascii=False)
                conn.execute(
                    """INSERT OR IGNORE INTO strategy_risk_policies
                       (strategy_id, stop_loss_pct, take_profit_pct, trailing_stop_pct, max_position_pct, max_drawdown_pct, max_daily_loss_pct, turnover_limit, liquidity_rule, stress_rules_json, version, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        int(sid_row[0]),
                        float(rp.get("stop_loss_pct") or 0.07),
                        float(rp.get("take_profit_pct") or 0.20),
                        float(rp.get("trailing_stop_pct") or 0.08),
                        float(rp.get("max_position_pct") or 0.35),
                        float(rp.get("max_drawdown_pct") or 0.16),
                        float(rp.get("max_daily_loss_pct") or 0.035),
                        rp.get("turnover_limit"),
                        str(rp.get("liquidity_rule") or ""),
                        stress_val,
                        str(rp.get("version") or "0.1"),
                        str(rp.get("updated_at") or now_iso),
                    ),
                )
        for rp in (res.get("strategy_risk_policies") or []):
            if not isinstance(rp, dict):
                continue
            sid = rp.get("strategy_id")
            if rp.get("strategy_key"):
                sr = conn.execute("SELECT id FROM strategies WHERE strategy_key=?", (str(rp["strategy_key"]),)).fetchone()
                if sr:
                    sid = int(sr[0])
            if sid is None:
                continue
            has_st = conn.execute("SELECT 1 FROM strategies WHERE id=?", (int(sid),)).fetchone()
            if not has_st:
                continue
            stress_val = rp.get("stress_rules_json") if isinstance(rp.get("stress_rules_json"), str) else json.dumps(rp.get("stress_rules") or {}, ensure_ascii=False)
            conn.execute(
                """INSERT OR IGNORE INTO strategy_risk_policies
                   (strategy_id, stop_loss_pct, take_profit_pct, trailing_stop_pct, max_position_pct, max_drawdown_pct, max_daily_loss_pct, turnover_limit, liquidity_rule, stress_rules_json, version, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    int(sid),
                    float(rp.get("stop_loss_pct") or 0.07),
                    float(rp.get("take_profit_pct") or 0.20),
                    float(rp.get("trailing_stop_pct") or 0.08),
                    float(rp.get("max_position_pct") or 0.35),
                    float(rp.get("max_drawdown_pct") or 0.16),
                    float(rp.get("max_daily_loss_pct") or 0.035),
                    rp.get("turnover_limit"),
                    str(rp.get("liquidity_rule") or ""),
                    stress_val,
                    str(rp.get("version") or "0.1"),
                    str(rp.get("updated_at") or now_iso),
                ),
            )

        for fc in (res.get("factors") or []):
            if not isinstance(fc, dict) or not fc.get("factor_key"):
                continue
            fkey = str(fc["factor_key"])
            conn.execute(
                """INSERT OR IGNORE INTO factors
                   (factor_key, name, family, expression, direction, description, source_framework, version, status, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    fkey,
                    str(fc.get("name") or fkey),
                    str(fc.get("family") or "动量"),
                    str(fc.get("expression") or ""),
                    int(fc.get("direction") if fc.get("direction") is not None else 1),
                    str(fc.get("description") or ""),
                    str(fc.get("source_framework") or "AKQuant FactorEngine (Remote Sandbox)"),
                    str(fc.get("version") or "0.1"),
                    str(fc.get("status") or "RESEARCH"),
                    str(fc.get("created_at") or now_iso),
                ),
            )

        strategy_id_by_key = {r[0]: int(r[1]) for r in conn.execute("SELECT strategy_key, id FROM strategies")}
        strategy_ids_present = set(strategy_id_by_key.values())
        factor_id_by_key = {r[0]: int(r[1]) for r in conn.execute("SELECT factor_key, id FROM factors")}
        factor_ids_present = set(factor_id_by_key.values())

        for fr in (res.get("factor_runs") or []):
            if not isinstance(fr, dict):
                continue
            fid = factor_id_by_key.get(str(fr.get("factor_key") or ""))
            if fid is None and fr.get("factor_id") is not None and int(fr["factor_id"]) in factor_ids_present:
                fid = int(fr["factor_id"])
            if fid is None:
                continue
            pjson = fr.get("params_json") if isinstance(fr.get("params_json"), str) else json.dumps(fr.get("params") or {}, ensure_ascii=False)
            m_obj = fr.get("metrics") if isinstance(fr.get("metrics"), dict) else None
            if m_obj is None and isinstance(fr.get("metrics_json"), str) and fr["metrics_json"].strip():
                try:
                    m_obj = json.loads(fr["metrics_json"])
                except ValueError:
                    m_obj = None
            if isinstance(m_obj, dict) and fr.get("equity_curve") and "equity_curve" not in m_obj:
                m_obj = {**m_obj, "equity_curve": fr["equity_curve"]}
            mjson = json.dumps(m_obj, ensure_ascii=False) if isinstance(m_obj, dict) else (fr.get("metrics_json") if isinstance(fr.get("metrics_json"), str) else None)
            cols = ["factor_id", "universe", "started_at", "finished_at", "status", "row_count", "ic", "rank_ic", "coverage", "params_json", "metrics_json", "raw_path", "error"]
            vals = [
                fid,
                str(fr.get("universe") or ""),
                str(fr.get("started_at") or now_iso),
                fr.get("finished_at"),
                str(fr.get("status") or "SUCCESS"),
                int(fr.get("row_count") or 0),
                fr.get("ic"),
                fr.get("rank_ic"),
                fr.get("coverage"),
                pjson,
                mjson,
                fr.get("raw_path"),
                fr.get("error"),
            ]
            if fr.get("id") is not None:
                cols.insert(0, "id")
                vals.insert(0, int(fr["id"]))
            conn.execute(f"INSERT OR IGNORE INTO factor_runs ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", vals)

        bt_list = (res.get("backtest_runs") if isinstance(res.get("backtest_runs"), list) else None) or (res.get("backtests") if isinstance(res.get("backtests"), list) else None) or []
        for bt in bt_list:
            if not isinstance(bt, dict):
                continue
            sid = strategy_id_by_key.get(str(bt.get("strategy_key") or ""))
            if sid is None and bt.get("strategy_id") is not None and int(bt["strategy_id"]) in strategy_ids_present:
                sid = int(bt["strategy_id"])
            if sid is None:
                continue
            cjson = bt.get("config_json") if isinstance(bt.get("config_json"), str) else json.dumps(bt.get("config") or {}, ensure_ascii=False)
            mjson = bt.get("metrics_json") if isinstance(bt.get("metrics_json"), str) else (json.dumps(bt["metrics"], ensure_ascii=False) if bt.get("metrics") is not None else None)
            ejson = bt.get("equity_json") if isinstance(bt.get("equity_json"), str) else (json.dumps(bt["equity"], ensure_ascii=False) if bt.get("equity") is not None else None)
            cols = ["strategy_id", "asset_symbol", "framework", "data_start", "data_end", "started_at", "finished_at", "status", "config_json", "metrics_json", "equity_json", "raw_path", "error"]
            vals = [
                sid,
                str(bt.get("asset_symbol") or "512400"),
                str(bt.get("framework") or "AKQuant (Remote Sandbox)"),
                bt.get("data_start"),
                bt.get("data_end"),
                str(bt.get("started_at") or now_iso),
                bt.get("finished_at"),
                str(bt.get("status") or "SUCCESS"),
                cjson,
                mjson,
                ejson,
                bt.get("raw_path"),
                bt.get("error"),
            ]
            if bt.get("id") is not None:
                cols.insert(0, "id")
                vals.insert(0, int(bt["id"]))
            conn.execute(f"INSERT OR IGNORE INTO backtest_runs ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", vals)
    return True


_STRATEGY_CATALOG_BG_RUNNING = False
_STRATEGY_CATALOG_MEM: dict = {"sig": None, "ts": 0.0, "payload": None}


def _ensure_remote_strategy_catalog_hydrated(non_blocking: bool = False) -> None:
    global _STRATEGY_CATALOG_BG_RUNNING
    from . import on_demand_remote
    if not non_blocking:
        on_demand_remote.hydrate_strategy_catalog_from_backend()
        return
    if not on_demand_remote.is_live_remote_enabled() or _STRATEGY_CATALOG_BG_RUNNING:
        return
    _STRATEGY_CATALOG_BG_RUNNING = True

    def _worker() -> None:
        global _STRATEGY_CATALOG_BG_RUNNING
        try:
            if on_demand_remote.hydrate_strategy_catalog_from_backend().get("status") == "OK":
                _STRATEGY_CATALOG_MEM["sig"] = None
        except Exception:
            pass
        finally:
            _STRATEGY_CATALOG_BG_RUNNING = False

    import threading as _th
    _th.Thread(target=_worker, name="strategy-catalog-hydrate", daemon=True).start()


_ensure_remote_strategy_lab_hydrated = _ensure_remote_strategy_catalog_hydrated


def strategy_catalog_payload(*, non_blocking: bool = False) -> dict:
    import time as _time
    from .db import DATA_LAKE as _dl, connect as _default_connect
    seed_research_catalog()
    _ensure_remote_strategy_catalog_hydrated(non_blocking=non_blocking)
    is_default = connect is _default_connect
    db_sig = None
    if is_default:
        try:
            with closing(connect()) as conn:
                db_sig = (
                    str(_dl),
                    conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM strategies").fetchone()[:2],
                    conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(MAX(finished_at), '') FROM backtest_runs").fetchone()[:3],
                    conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(MAX(finished_at), '') FROM factor_runs").fetchone()[:3],
                )
            if (
                _STRATEGY_CATALOG_MEM["payload"] is not None
                and _STRATEGY_CATALOG_MEM["sig"] == db_sig
                and (_time.monotonic() - float(_STRATEGY_CATALOG_MEM["ts"] or 0.0)) < 20.0
            ):
                return _STRATEGY_CATALOG_MEM["payload"]
        except Exception:
            db_sig = None
    with closing(connect()) as conn:
        strategies = [dict(row) for row in conn.execute(
            """SELECT s.*,r.stop_loss_pct,r.take_profit_pct,r.trailing_stop_pct,r.max_position_pct,
                      r.max_drawdown_pct,r.max_daily_loss_pct,r.turnover_limit,r.liquidity_rule,r.stress_rules_json,
                      b.metrics_json AS latest_metrics_json,b.asset_symbol AS latest_symbol,
                      b.equity_json AS latest_equity_json,b.config_json AS latest_config_json,b.id AS latest_run_id
               FROM strategies s JOIN strategy_risk_policies r ON r.strategy_id=s.id
               LEFT JOIN backtest_runs b ON b.id=(SELECT x.id FROM backtest_runs x
                   WHERE x.strategy_id=s.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1)
               ORDER BY s.id"""
        )]
        factors = [dict(row) for row in conn.execute(
            """SELECT f.*,(SELECT ic FROM factor_runs x WHERE x.factor_id=f.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1) AS ic,
                      (SELECT rank_ic FROM factor_runs x WHERE x.factor_id=f.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1) AS rank_ic,
                      (SELECT row_count FROM factor_runs x WHERE x.factor_id=f.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1) AS row_count,
                      (SELECT metrics_json FROM factor_runs x WHERE x.factor_id=f.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1) AS latest_metrics_json,
                      (SELECT raw_path FROM factor_runs x WHERE x.factor_id=f.id AND x.status='SUCCESS' ORDER BY x.id DESC LIMIT 1) AS latest_raw_path
               FROM factors f ORDER BY f.id"""
        )]
        recent = [dict(row) for row in conn.execute(
            """SELECT b.id,s.strategy_key,s.name AS strategy,b.asset_symbol,b.data_start,b.data_end,b.status,
                      b.metrics_json,b.equity_json,b.config_json,b.error,b.started_at
               FROM backtest_runs b JOIN strategies s ON s.id=b.strategy_id ORDER BY b.id DESC LIMIT 20"""
        )]
    from .backtest_workflow import catalogue
    universe = [item['local_symbol'] for item in catalogue() if item['eligible']]
    for item in strategies:
        item["latest_metrics"] = json.loads(item.pop("latest_metrics_json")) if item.get("latest_metrics_json") else None
        item["stress_rules"] = json.loads(item.pop("stress_rules_json"))
        item['latest_curve'] = json.loads(item.pop('latest_equity_json') or 'null')
        item['latest_config'] = json.loads(item.pop('latest_config_json') or 'null')
    for item in factors:
        item["latest_metrics"] = json.loads(item.pop("latest_metrics_json")) if item.get("latest_metrics_json") else None
        raw_path = item.pop("latest_raw_path", None)
        item["equity_curve"] = None
        if raw_path and Path(raw_path).exists():
            try:
                item["equity_curve"] = json.loads(Path(raw_path).read_text(encoding="utf-8")).get("equity_curve")
            except (OSError, json.JSONDecodeError):
                pass
        if item["equity_curve"] is None and isinstance(item.get("latest_metrics"), dict):
            item["equity_curve"] = item["latest_metrics"].get("equity_curve")
        item.update(FACTOR_PROFILES.get(item["factor_key"], {"advantages": [], "limitations": []}))
    for item in recent:
        item["metrics"] = json.loads(item.pop("metrics_json")) if item.get("metrics_json") else None
        item["equity"] = json.loads(item.pop("equity_json")) if item.get("equity_json") else None
        item['config'] = json.loads(item.pop('config_json') or 'null')
    framework = 'AKQuant (Remote Sandbox)'
    out = {
        "strategies": strategies,
        "factors": factors,
        "backtests": recent,
        "frameworks": [framework + ' FactorEngine', framework + ' run_backtest', "远端数据沙箱"],
        "order_execution": False,
        "universe": universe,
    }
    if db_sig is not None:
        import time as _time
        _STRATEGY_CATALOG_MEM["sig"] = db_sig
        _STRATEGY_CATALOG_MEM["ts"] = _time.monotonic()
        _STRATEGY_CATALOG_MEM["payload"] = out
    return out


strategy_lab_payload = strategy_catalog_payload
