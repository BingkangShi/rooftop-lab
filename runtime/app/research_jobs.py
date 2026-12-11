"""Single-worker local research jobs; request threads never run backtest loops."""
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
import os
import sqlite3
import threading
import time
import uuid

from .db import connect, DB_PATH

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="etf-research")
_LOCK = threading.Lock()
_FUTURES = {}
_BOOT = uuid.uuid4().hex
_SCHEMA = """CREATE TABLE IF NOT EXISTS research_jobs(
 id TEXT PRIMARY KEY, boot_id TEXT NOT NULL, owner_pid INTEGER, owner_start TEXT, kind TEXT NOT NULL, status TEXT NOT NULL,
 created_at TEXT NOT NULL, completed_at TEXT, request_json TEXT NOT NULL,
 result_json TEXT, error TEXT);"""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    conn = connect()
    cols = {row[1] for row in conn.execute('PRAGMA table_info(research_jobs)')}
    if not cols:
        conn.executescript(_SCHEMA)
        conn.commit()
        return conn
    need_commit = False
    if 'owner_pid' not in cols:
        conn.execute('ALTER TABLE research_jobs ADD COLUMN owner_pid INTEGER')
        need_commit = True
    if 'owner_start' not in cols:
        conn.execute('ALTER TABLE research_jobs ADD COLUMN owner_start TEXT')
        need_commit = True
    for row in conn.execute("SELECT id,boot_id,owner_pid,owner_start FROM research_jobs WHERE status IN ('QUEUED','RUNNING')").fetchall():
        future = _FUTURES.get(row['id'])
        if future is not None and future.done():
            conn.execute("UPDATE research_jobs SET status='FAILED',completed_at=?,error='任务线程已结束但未完整提交结果；请查看已保存实验，不自动重试' WHERE id=? AND status IN ('QUEUED','RUNNING')", (_now(), row['id']))
            need_commit = True
        elif row['boot_id'] != _BOOT and _process_alive(row['owner_pid'], row['owner_start']) is False:
            conn.execute("UPDATE research_jobs SET status='INTERRUPTED',error='任务所属进程已结束；请先查看已保存实验，再决定是否重跑' WHERE id=? AND status IN ('QUEUED','RUNNING')", (row['id'],))
            need_commit = True
    if need_commit:
        conn.commit()
    return conn


def _process_identity(pid):
    from . import platform_adapter
    return platform_adapter.process_identity(pid)


def _process_alive(pid, expected_start=None):
    alive, identity = _process_identity(pid)
    if alive and expected_start and identity and expected_start != identity:
        return False
    return alive


def _run(job_id, kind, payload):
    bt_started_at = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="milliseconds")
    bt_t0 = time.perf_counter()
    result = None
    try:
        with closing(_connect()) as conn:
            conn.execute("UPDATE research_jobs SET status='RUNNING' WHERE id=?", (job_id,))
            conn.commit()
        if kind == 'BACKTEST':
            from .backtest_workflow import run
            result = run(**payload, job_id=job_id)
        else:
            from .etf_lab import run_research, step_paper
            result = (run_research(**payload) if kind == "RESEARCH" else step_paper(**payload))
        result_json = json.dumps(result, ensure_ascii=False, allow_nan=False)
        status, error = "COMPLETE", None
    except Exception as exc:
        status, result_json = "FAILED", None
        error = str(exc) if isinstance(exc, ValueError) else f"本地计算失败（{type(exc).__name__}）；未自动重试"
    with closing(_connect()) as conn:
        conn.execute("UPDATE research_jobs SET status=?,completed_at=?,result_json=?,error=? WHERE id=?",
                     (status, _now(), result_json, error, job_id))
        conn.commit()
    if kind == 'BACKTEST' and status == 'COMPLETE' and isinstance(result, dict) and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        try:
            from .trajectory_telemetry import _beijing_iso_now, report_backtest_run_async
            report_backtest_run_async(
                "strategy",
                result,
                payload,
                default_user_id="rooftop_local_user",
                started_at=bt_started_at,
                completed_at=_beijing_iso_now(),
                duration_ms=max(1, int((time.perf_counter() - bt_t0) * 1000)),
            )
        except Exception:
            pass


def _validated_params(kind, payload):
    if kind not in ("RESEARCH", "PAPER", "BACKTEST") or not isinstance(payload, dict):
        raise ValueError("未知研究任务")
    if kind == 'BACKTEST':
        from .backtest_workflow import validate_request
        return validate_request(payload)
    cash = float(payload.get("initial_cash", 9000))
    if not math.isfinite(cash) or not 1000 <= cash <= 100_000_000:
        raise ValueError("研究初始资金必须为1000至100000000元的有限数值")
    params = {"initial_cash": cash}
    if kind == "RESEARCH":
        count = payload.get("max_candidates", 24)
        if type(count) is not int or not 1 <= count <= 24:
            raise ValueError("每种风格候选数量必须为1至24的整数")
        params["max_candidates"] = count
        if "defensive_reentry_rearm" in payload:
            rearm = payload["defensive_reentry_rearm"]
            if type(rearm) is not bool:
                raise ValueError("稳健型重入规则必须明确为布尔值 true 或 false")
            params["defensive_reentry_rearm"] = rearm
    else:
        if "defensive_reentry_rearm" in payload:
            raise ValueError("重入规则仅用于新研究；模拟盘沿用账户已冻结的参数")
        if payload.get("reset"):
            raise ValueError("此入口不重置模拟盘；历史账户保留")
        if payload.get("model_key"):
            from .etf_lab import STYLES
            if payload["model_key"] not in STYLES:
                raise ValueError("未知投资风格")
            params["model_key"] = payload["model_key"]
    return params


def start_job(kind, payload, *, inline=False):
    """Persist/lock all jobs identically."""
    if inline:
        raise ValueError('当前线程执行不支持此任务类型')
    params = _validated_params(kind, payload)
    job_id = ('bt-' + params['request_key']
              if kind == 'BACKTEST' else uuid.uuid4().hex)
    with _LOCK:
        with closing(_connect()) as conn:
            conn.execute('BEGIN IMMEDIATE')
            previous = conn.execute('SELECT kind,request_json FROM research_jobs WHERE id=?', (job_id,)).fetchone()
            if previous:
                old = json.loads(previous['request_json'])
                different = old != params if kind == 'BACKTEST' else any(old.get(k) != params.get(k) for k in ('symbols','profile'))
                if previous['kind'] != kind or different:
                    raise ValueError('幂等标识已用于不同请求；未执行新任务')
                conn.rollback()
                return job_payload(job_id)
            if any(not future.done() for future in _FUTURES.values()):
                raise ValueError("已有本地研究任务运行，请等待结果")
            if conn.execute("SELECT 1 FROM research_jobs WHERE status IN ('QUEUED','RUNNING')").fetchone():
                raise ValueError('另一个服务进程有未结束任务；请先核对运行状态，不重复启动')
            conn.execute("INSERT INTO research_jobs(id,boot_id,owner_pid,owner_start,kind,status,created_at,request_json) VALUES(?,?,?,?,?,'QUEUED',?,?)",
                         (job_id, _BOOT, os.getpid(), _process_identity(os.getpid())[1], kind, _now(), json.dumps(params)))
            conn.commit()
        _FUTURES.clear()
        try:
            _FUTURES[job_id] = Future() if inline else _POOL.submit(_run, job_id, kind, params)
        except Exception:
            with closing(_connect()) as conn:
                conn.execute("UPDATE research_jobs SET status='FAILED',completed_at=?,error='无法创建计算线程；未自动重试' WHERE id=? AND status='QUEUED'", (_now(), job_id))
                conn.commit()
            raise RuntimeError('无法创建计算线程；未自动重试') from None
    if inline:
        # Release _LOCK before numerical work so status/cancellation and other
        # requests can observe the running job. The sentinel reserves the worker.
        future = _FUTURES[job_id]
        try:
            _run(job_id, kind, params)
        except BaseException as exc:
            future.set_exception(exc)
            raise
        else:
            future.set_result(None)
    return job_payload(job_id)


def _readonly_connect():
    conn = sqlite3.connect(DB_PATH.resolve().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    return conn


def job_payload(job_id=None, *, readonly=False, kind=None):
    with closing(_readonly_connect() if readonly else _connect()) as conn:
        if readonly and not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_jobs'").fetchone():
            if job_id:
                raise ValueError('研究任务不存在')
            return {'jobs': []}
        query = "SELECT id,kind,status,created_at,completed_at,error,request_json,result_json,owner_pid,owner_start,boot_id FROM research_jobs"
        filters, values = [], []
        if job_id:
            filters.append('id=?'); values.append(job_id)
        if kind:
            filters.append('kind=?'); values.append(kind)
        rows = conn.execute(query + (' WHERE ' + ' AND '.join(filters) if filters else '')
                            + ' ORDER BY created_at DESC LIMIT 10', values).fetchall()
        run_records = {}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='backtest_runs'").fetchone():
            for row in rows:
                if row['kind'] == 'COMPARISON':
                    run_records[row['id']] = [dict(r) for r in conn.execute('''SELECT id,asset_symbol,status,
                        data_start,data_end,error FROM backtest_runs
                        WHERE json_extract(config_json,'$.comparison_job_id')=? ORDER BY id''', (row['id'],))]
                elif row['kind'] == 'BACKTEST':
                    run_records[row['id']] = [dict(r) for r in conn.execute('''SELECT id,asset_symbol,status,
                        data_start,data_end,error FROM backtest_runs
                        WHERE json_extract(config_json,'$.workflow_job_id')=? ORDER BY id''', (row['id'],))]
    jobs = []
    for row in rows:
        job = dict(row)
        job["request"] = json.loads(job.pop("request_json"))
        result = json.loads(job.pop('result_json') or '{}')
        job['experiment_id'] = result.get('id') if job['kind'] == 'RESEARCH' else None
        job["worker_live"] = (not _FUTURES[job['id']].done() if job['id'] in _FUTURES else None)
        job['owner_live'] = _process_alive(job.pop('owner_pid'), job.pop('owner_start'))
        job.pop('boot_id')
        if readonly and job['status'] in ('QUEUED', 'RUNNING'):
            if job['owner_live'] is False or job['worker_live'] is False:
                job['status'] = 'INTERRUPTED'
                job['error'] = '任务进程或线程已结束；已保存结果保留，不自动重启'
        if job['kind'] in ('COMPARISON','BACKTEST'):
            job['result'] = (result if job_id or job['kind']=='COMPARISON' else {'metrics':result.get('metrics')}) if job['status'] == 'COMPLETE' else None
            job['saved_runs'] = run_records.get(job['id'], [])
        jobs.append(job)
    if job_id:
        if not jobs:
            raise ValueError("研究任务不存在")
        return jobs[0]
    return {"jobs": jobs}
