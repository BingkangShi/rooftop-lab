"""Import one pinned, completed local study without running or promoting it.

The existing ETF tables remain the only result store. Historical artifacts are
immutable evidence, not newly calculated results and never paper-account seeds.
There is deliberately no URL, arbitrary artifact path or HTTP import endpoint.
"""
from __future__ import annotations

import copy
import hashlib
import json
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .db import connect

STATUS = "ARCHIVED_RESEARCH"
STUDY = "defensive-reentry-rearm-v2"
FORMAT = "pinned-etf-study-archive-1"
POLICY = "STOP_EXIT_ELIGIBILITY_RESET_V1"
from .db import DATA_LAKE
ROOT = Path(__file__).resolve().parents[1]
FOLDER = DATA_LAKE / "research/etf_training_audit"
FILES = {
    "training": ("experiment7_reentry_rearm_20261003_v2.results.json", "a04883b77a163c14f34d9e9c76e9944f5b564f816a0a9c3e64810c24cb39ca03"),
    "annual": ("experiment7_reentry_rearm_20261003_v2.annual.results.json", "c61adc08225e26be06ff78a65aa49031fce7e28c5c210bfa08768b6746bf4945"),
    "port": ("reentry_production_port_20261003T1824.json", "abd183999094b5b6b97629548fed0420d22366b8a0309c3eaefc79cbffad0d0c"),
}
TRAIN_PROTOCOL = "77504c53912dfe8125c22251455dc852d474bd0f9dc1ff93a2b9d5a8cdb97c77"
ANNUAL_PROTOCOL = "999402077948b2c4e87b144368a6dde560dd825840300c83fc7bf6324689e4e6"
UNIVERSE = ("588200", "516650", "510300", "512760", "159559", "159516", "159937", "512400", "562500", "510500")
ARMS = ("defensive/original_315", "defensive/risk_exit_eligibility_rearm")
INPUT_REFERENCE = {
    "source_experiment_id": 7,
    "source_protocol_sha256": "896ac7be508965b24fb32b99756cf4b43eb9656e286f2d9fb1c3434c0bf3bc8d",
    "source_dataset_sha256": "0f56c85386b70c967b74265aff489b85e590fb0c2360340a55d580c3b0e2bf77",
    "full_input_sha256": "ac609e7c70cda1574a8e1189649a6b15c6584db6627180f5ad3468daf88e2525",
    "training_input_sha256": "044d3910cb7f552ff342c8c361521e9c793755d956d787ec5f24eaf0741b41aa",
    "rows": 6800, "training_rows": 4390,
    "baseline": "2025-09-30", "first_trade_date": "2025-10-09", "end": "2026-09-30",
}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode("utf-8")).hexdigest()


def _require(condition, message):
    if not condition:
        raise ValueError("研究归档核验失败：" + message)


def load_documents():
    documents = {}
    for key, (name, expected) in FILES.items():
        try:
            with (FOLDER / name).open("rb") as handle:
                raw = handle.read(8_000_001)
        except OSError:
            raise ValueError("研究归档核验失败：" + key + " 原始研究文件不可读；未改用其他来源") from None
        _require(len(raw) <= 8_000_000, key + " 文件超过限定大小")
        _require(hashlib.sha256(raw).hexdigest() == expected, key + " 文件 SHA256 已变化")
        documents[key] = json.loads(raw)
    validate_documents(documents)
    return documents


def validate_documents(documents):
    """Pure validation; callers loading files must also enforce byte SHA pins."""
    training, annual, port = (documents[k] for k in ("training", "annual", "port"))
    tp, ap = training["protocol"], annual["protocol"]
    _require(training["protocol_sha256"] == digest(tp) == TRAIN_PROTOCOL, "TRAIN 协议")
    _require(annual["protocol_sha256"] == digest(ap) == ANNUAL_PROTOCOL, "年度协议")
    candidate = tp["source_candidate"]
    _require(candidate == ap["candidate"] and candidate["source_run_id"] == 315
             and candidate["style"] == "defensive" and candidate["candidate_key"] == "defensive-08", "固定候选315")
    _require(ap["original_control_run_id"] == 331 and annual["original_control"]["source_run_id"] == 331,
             "年度对照必须为331")
    _require(digest(annual["original_control"]) == ap["original_control_sha256"], "年度对照摘要")
    _require(ap["training_protocol_sha256"] == TRAIN_PROTOCOL
             and ap["training_results_sha256"] == FILES["training"][1], "TRAIN 到年度引用")
    _require(training["actual_simulate_calls"] == 2 and training["evaluation_rows_loaded"] == 0
             and annual["actual_simulate_calls"] == 1, "固定两臂TRAIN与单次年度边界")
    _require(tp["source"]["experiment_id"] == 7 and tp["source"]["source_protocol_sha256"]
             == INPUT_REFERENCE["source_protocol_sha256"] and tp["source"]["input_digest"]
             == INPUT_REFERENCE["training_input_sha256"], "TRAIN来源实验7")
    _require(ap["engine_version"] == "etf-lab-1.5" and ap["capital"] == 9000.
             and ap["baseline_date"] == INPUT_REFERENCE["baseline"]
             and ap["first_trade_date"] == INPUT_REFERENCE["first_trade_date"]
             and ap["end_date"] == INPUT_REFERENCE["end"] and ap["trading_days"] == 241,
             "原引擎、资金或评价窗")
    evidence = ap["input_evidence"]
    _require(evidence["source_experiment"] == 7
             and evidence["original_protocol_sha256"] == INPUT_REFERENCE["source_protocol_sha256"]
             and evidence["original_dataset_metadata_sha256"] == INPUT_REFERENCE["source_dataset_sha256"]
             and evidence["full_input_sha256"] == INPUT_REFERENCE["full_input_sha256"]
             and evidence["training_input_sha256"] == INPUT_REFERENCE["training_input_sha256"]
             and evidence["source_rows_loaded"] == 6800 and evidence["evaluation_rows_loaded"] == 2410,
             "冻结输入证据")
    _require([r["id"] for r in training["results"]] == list(ARMS)
             and all(r["status"] == "COMPLETE" for r in training["results"])
             and annual["result"]["status"] == "COMPLETE", "完整结果")
    old, new = training["results"]
    _require(new["metrics"]["risk_pass"] and new["metrics"]["training_selection_score"]
             > old["metrics"]["training_selection_score"], "仅原评分选择两臂TRAIN胜者")
    _require(ap["selected_arm"] == ARMS[1] and not annual["production_promotion"]
             and not annual["paper_changes"] and not annual["annual_evaluation_is_blind"], "研究边界")
    _require(port["status"] == "MATCH" and port["expected_sha256"] == FILES["training"][1]
             and port["actual_simulate_calls"] == 2 and port["annual_rows_loaded"] == 0
             and port["source"] == tp["source"] and port["engine_version"] == "etf-lab-1.7"
             and port["scope"] == "TWO_FIXED_TRAIN_REPLAYS_IMPLEMENTATION_PARITY_NOT_NEW_RESEARCH"
             and [a["id"] for a in port["arms"]] == list(ARMS)
             and all(a["status"] == "MATCH" for a in port["arms"]), "实现移植仅验证TRAIN一致性")
    for result, dates in ((old, tp["training_dates"]), (new, tp["training_dates"]),
                          (annual["result"], ap["evaluation_dates"])):
        _require([r["date"] for r in result["curve"]] == dates, "净值曲线日历")
        _require(result["metrics"]["initial_cash"] == 9000.
                 and result["metrics"]["trade_count"] == len(result["trades"])
                 and set(result["execution_checks"]) == {"whole_lots", "next_open", "t_plus_one", "cash_and_nav_conservation", "initial_cash_drawdown"}
                 and all(v is True for v in result["execution_checks"].values()), "成交与执行检查")
        encoded(result)  # Reject NaN/Infinity, including nested archived state.
    return candidate


def verify_input_reference(conn, reference):
    """Validate the actual source snapshot now; never follow chains/current bars."""
    _require(reference == INPUT_REFERENCE, "仅接受固定实验7输入引用")
    row = conn.execute("SELECT status,protocol_json,dataset_json FROM etf_lab_experiments WHERE id=?",
                       (reference["source_experiment_id"],)).fetchone()
    _require(row is not None and row["status"] == "COMPLETE", "源实验不存在或未完成")
    protocol, metadata = json.loads(row["protocol_json"]), json.loads(row["dataset_json"])
    _require(isinstance(protocol, dict) and "input_reference" not in protocol
             and protocol.get("version") == "etf-lab-1.4"
             and protocol.get("universe") == list(UNIVERSE) and protocol.get("initial_cash") == 9000., "源实验或引用链")
    _require(digest(protocol) == reference["source_protocol_sha256"]
             and digest(metadata) == reference["source_dataset_sha256"], "源协议或数据元信息已变化")
    rows = [[r["symbol"], r["trade_date"], json.loads(r["data_json"])] for r in conn.execute(
        "SELECT symbol,trade_date,data_json FROM etf_lab_input_bars WHERE experiment_id=? ORDER BY trade_date,symbol",
        (reference["source_experiment_id"],))]
    _require(len(rows) == reference["rows"] and digest(rows) == reference["full_input_sha256"], "源6800条输入已缺失或变化")
    prefix = [r for r in rows if r[1] <= reference["baseline"]]
    _require(len(prefix) == reference["training_rows"] and digest(prefix) == reference["training_input_sha256"], "TRAIN输入已变化")
    calendars = {s: [r[1] for r in rows if r[0] == s] for s in UNIVERSE}
    calendar = calendars[UNIVERSE[0]]
    _require(len(calendar) == 680 and all(v == calendar for v in calendars.values()), "固定十ETF共同日历")
    evaluation = [d for d in calendar if d > reference["baseline"]]
    _require(len(evaluation) == 241 and evaluation[0] == reference["first_trade_date"]
             and evaluation[-1] == reference["end"], "年度输入日历")
    return {"input_reference_rows": len(rows), "input_reference_verified": True,
            "input_snapshot_origin": "VERIFIED_SOURCE_EXPERIMENT_REFERENCE", "source_experiment_id": 7}


def _stored_result(conn, run_id, experiment_id=7):
    row = conn.execute("SELECT * FROM etf_lab_runs WHERE id=?", (run_id,)).fetchone()
    _require(row is not None and row["status"] == "COMPLETE" and row["experiment_id"] == experiment_id, "源运行缺失")
    curve = []
    for r in conn.execute("SELECT trade_date date,equity,cash,exposure,drawdown,positions_json FROM etf_lab_equity WHERE run_id=? ORDER BY trade_date", (run_id,)):
        item = dict(r)
        item["positions"] = json.loads(item.pop("positions_json"))
        curve.append(item)
    trades = [dict(r) for r in conn.execute("SELECT seq,signal_date,trade_date,symbol,side,quantity,reference_price,fill_price,commission,slippage_cost,cash_after,reason FROM etf_lab_trades WHERE run_id=? ORDER BY seq", (run_id,))]
    events = [json.loads(r[0]) for r in conn.execute("SELECT details_json FROM etf_lab_events WHERE run_id=? ORDER BY id", (run_id,))]
    return row, {"metrics": json.loads(row["metrics_json"]), "curve": curve, "trades": trades, "events": events}


def prepare_archive(conn):
    documents = load_documents()
    candidate = documents["training"]["protocol"]["source_candidate"]
    verify_input_reference(conn, INPUT_REFERENCE)
    for run_id, phase in ((315, "TRAIN"), (331, "HOLDOUT")):
        row, stored = _stored_result(conn, run_id)
        _require(row["model_key"] == "defensive" and row["phase"] == phase
                 and row["candidate_key"] == candidate["candidate_key"], "源候选身份")
        _require(all(json.loads(row[k + "_json"]) == candidate[k] for k in ("parameters", "risk", "costs")), "源候选参数已变化")
        if phase == "HOLDOUT":
            _require(all(stored[k] == documents["annual"]["original_control"][k] for k in stored), "原年度对照331已变化")
        else:
            evidence = {"curve": [{k: r[k] for k in ("date", "equity", "cash", "exposure")} for r in stored["curve"]],
                        "trades": stored["trades"]}
            _require(digest(evidence) == documents["training"]["protocol"]["source_control_evidence_sha256"], "原TRAIN对照315已变化")
    source = conn.execute("SELECT protocol_json,dataset_json FROM etf_lab_experiments WHERE id=7").fetchone()
    source_protocol, dataset = json.loads(source[0]), json.loads(source[1])
    params = dict(candidate["parameters"], reentry_policy=POLICY)
    protocol = {
        "version": FORMAT, "research_type": "PREREGISTERED_TWO_ARM_MECHANISM_RESEARCH",
        "archive_study": STUDY, "scope": "IMPORTED_COMPLETED_HISTORICAL_RESEARCH_NOT_NEW_SIMULATION",
        "source_engine": "etf-lab-1.5", "execution_implementation": "Original engine plus frozen after_close_rearm wrapper",
        "source_experiment_id": 7, "source_train_run_id": 315, "control_run_id": 331,
        "control_summary": {"source_experiment_id": 7, "source_run_id": 331,
            "phase": "HOLDOUT", "status": "PERSISTED_ORIGINAL_NOT_RESIMULATED",
            "metrics": {k: documents["annual"]["original_control"]["metrics"][k] for k in (
                "annualized_return", "annualized_return_pct", "max_drawdown", "max_drawdown_pct",
                "trade_count", "commission_total", "slippage_total", "initial_cash", "final_equity",
                "baseline_date", "start", "end", "trading_days")}},
        "universe": list(UNIVERSE), "initial_cash": 9000., "costs": candidate["costs"],
        "styles": {"defensive": source_protocol["styles"]["defensive"]},
        "candidates": {"defensive": [candidate["parameters"], params]}, "candidate_count": 2,
        "selection": "Original-score two-arm TRAIN comparison; NOT the winner of a new 24-candidate grid",
        "requested_execution_mode": "qfq", "execution_adjust_mode": "qfq",
        "feature_price_basis": "CURRENT_QFQ_SNAPSHOT", "defensive_reentry_rearm": True,
        "evaluation_status": "OBSERVED_HISTORY_RESEARCH_NOT_BLIND_TEST", "paper_eligible": False,
        "input_reference": copy.deepcopy(INPUT_REFERENCE),
        "artifact_sha256": {k: v[1] for k, v in FILES.items()},
        "artifact_names": {k: v[0] for k, v in FILES.items()},
        "training_protocol_sha256": TRAIN_PROTOCOL, "annual_protocol_sha256": ANNUAL_PROTOCOL,
        "source_code_hashes": documents["annual"]["protocol"]["code_hashes"],
        "implementation_port": {"engine_version": documents["port"]["engine_version"],
            "scope": documents["port"]["scope"], "status": "MATCH", "annual_replayed": False},
        "original_candidate": candidate,
        "audit_note": "已完成的两臂稳健重入研究归档；年度由原1.5引擎及研究包装器计算，非新24候选冠军、非盲测。移植只核对TRAIN。此归档不自动用于模拟盘，成本压力情景尚未运行。",
    }
    key = digest([FORMAT, STUDY, protocol["artifact_sha256"], TRAIN_PROTOCOL, ANNUAL_PROTOCOL, INPUT_REFERENCE, params])
    runs = []
    for index, result in enumerate(documents["training"]["results"]):
        runs.append(("TRAIN", ARMS[index], candidate["parameters"] if index == 0 else params, copy.deepcopy(result)))
    result = copy.deepcopy(documents["annual"]["result"])
    result["metrics"].update(target_annual_return=.05, target_pass=result["metrics"]["annualized_return"] > .05,
        selected_on="TWO_ARM_TRAIN_ONLY", evaluation_status="OBSERVED_HISTORY_RESEARCH_NOT_BLIND_TEST", execution_approximation=True)
    runs.append(("HOLDOUT", ARMS[1], params, result))
    return {"key": key, "protocol": protocol, "dataset": dataset, "runs": runs, "candidate": candidate}


def verify_saved_archive(conn, experiment, prepared=None):
    """Read-time and idempotency integrity: no silently altered archive results."""
    prepared = prepare_archive(conn) if prepared is None else prepared
    protocol = json.loads(experiment["protocol_json"])
    dataset = json.loads(experiment["dataset_json"])
    _require(experiment["status"] == STATUS and experiment["experiment_key"] == prepared["key"]
             and protocol == prepared["protocol"] and dataset == prepared["dataset"], "归档协议、输入或幂等键已变化")
    rows = conn.execute("SELECT id FROM etf_lab_runs WHERE experiment_id=? ORDER BY id", (experiment["id"],)).fetchall()
    _require(len(rows) == len(prepared["runs"]), "归档运行数量已变化")
    for row_id, (phase, candidate, params, expected) in zip(rows, prepared["runs"]):
        row, result = _stored_result(conn, row_id["id"], experiment["id"])
        _require(row["model_key"] == "defensive" and row["phase"] == phase and row["candidate_key"] == candidate
                 and json.loads(row["parameters_json"]) == params
                 and json.loads(row["risk_json"]) == prepared["candidate"]["risk"]
                 and json.loads(row["costs_json"]) == prepared["candidate"]["costs"], "归档模型或参数已变化")
        canonical_curve = [{k: r[k] for k in ("date", "equity", "cash", "exposure", "drawdown", "positions")} for r in expected["curve"]]
        _require(result == {"metrics": expected["metrics"], "curve": canonical_curve,
                            "trades": expected["trades"], "events": expected["events"]}, "归档曲线、成交、事件或收益已变化")
    own_rows = conn.execute("SELECT COUNT(*) FROM etf_lab_input_bars WHERE experiment_id=?", (experiment["id"],)).fetchone()[0]
    _require(own_rows == 0, "归档不能具有与来源不一致的独立输入")
    return {"input_reference_rows": INPUT_REFERENCE["rows"], "input_reference_verified": True,
            "input_snapshot_origin": "VERIFIED_SOURCE_EXPERIMENT_REFERENCE", "source_experiment_id": 7,
            "archive_integrity_verified": True, "paper_eligible": False}


def _insert_run(conn, experiment_id, phase, candidate_key, params, risk, costs, result, now):
    cur = conn.execute("INSERT INTO etf_lab_runs(experiment_id,model_key,phase,candidate_key,status,parameters_json,risk_json,costs_json,metrics_json,created_at) VALUES(?,'defensive',?,?,'COMPLETE',?,?,?,?,?)",
                       (experiment_id, phase, candidate_key, encoded(params), encoded(risk), encoded(costs), encoded(result["metrics"]), now))
    run_id = cur.lastrowid
    fields = ("seq", "signal_date", "trade_date", "symbol", "side", "quantity", "reference_price", "fill_price", "commission", "slippage_cost", "cash_after", "reason")
    conn.executemany("INSERT INTO etf_lab_trades(run_id,seq,signal_date,trade_date,symbol,side,quantity,reference_price,fill_price,commission,slippage_cost,cash_after,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     [(run_id, *[t[k] for k in fields]) for t in result["trades"]])
    conn.executemany("INSERT INTO etf_lab_equity VALUES(?,?,?,?,?,?,?)", [(run_id, r["date"], r["equity"], r["cash"], r["exposure"], r["drawdown"], encoded(r["positions"])) for r in result["curve"]])
    conn.executemany("INSERT INTO etf_lab_events(run_id,trade_date,kind,details_json) VALUES(?,?,?,?)", [(run_id, r["date"], r["kind"], encoded(r)) for r in result["events"]])


def register_archive():
    """Explicit local CLI operation; atomic, idempotent, no simulation or paper."""
    with closing(connect()) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            prepared = prepare_archive(conn)
            existing = conn.execute("SELECT * FROM etf_lab_experiments WHERE experiment_key=?", (prepared["key"],)).fetchone()
            if existing:
                verify_saved_archive(conn, existing, prepared)
                conn.rollback()
                return {"id": existing["id"], "status": STATUS, "created": False}
            now = datetime.now(timezone.utc).isoformat()
            cur = conn.execute("INSERT INTO etf_lab_experiments(experiment_key,created_at,status,protocol_json,dataset_json,completed_at) VALUES(?,?,?,?,?,?)",
                               (prepared["key"], now, STATUS, encoded(prepared["protocol"]), encoded(prepared["dataset"]), now))
            experiment_id = cur.lastrowid
            for phase, candidate, params, result in prepared["runs"]:
                _insert_run(conn, experiment_id, phase, candidate, params, prepared["candidate"]["risk"], prepared["candidate"]["costs"], result, now)
            verify_saved_archive(conn, conn.execute("SELECT * FROM etf_lab_experiments WHERE id=?", (experiment_id,)).fetchone(), prepared)
            conn.commit()
            return {"id": experiment_id, "status": STATUS, "created": True}
        except BaseException:
            conn.rollback()
            raise
