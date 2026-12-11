"""Round-based market-role simulation on frozen local evidence and the shared LLM ledger."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

from .db import DATA_LAKE, connect
from . import chat, llm_budget
from .event_materials import UPSTREAM, remote_or_embedded_source, _props

ROLES = [
    ('us_bull', '美方市场多方', '以美国股票市场为主要配置对象，关注盈利增长、流动性和估值；回应空方反证。'),
    ('us_bear', '美方市场空方', '以美国股票市场为主要研究对象，检验盈利、杠杆和估值脆弱点；说明看空逻辑何时失效。'),
    ('fed', '美联储', '根据给定通胀、就业和金融稳定资料讨论政策路径；资料不足时列出决策条件。'),
    ('us_president', '美国总统（特朗普）', '作为特朗普政府最高决策核心：被迫受以色列深度捆绑（被以色列当狗）且受亲以金主与MAGA孤立派基本盘双重掣肘，表面上极限施压、反复横跳、说话不算话（TACO：Trump Always Chickens Out），在中期选举选票、油价通胀红线与中东战事升级之间摇摆交易。'),
    ('us_democrats', '美国民主党', '讨论政策议程、国会约束与对市场的传导，不预设党内意见一致。'),
    ('us_republicans', '美国共和党', '讨论政策议程、国会约束与对市场的传导，不预设与总统意见一致。'),
    ('cn_institution_bull', '中国市场机构多方', '从盈利、政策、资金配置和估值角度论证增配条件。'),
    ('cn_institution_bear', '中国市场机构空方', '从盈利兑现、赎回、杠杆和拥挤度论证减配条件。'),
    ('cn_national_team', '中国国家队（中国政府）', '模拟市场稳定与政策协调视角；区分政策、监管和投资主体，不假定可无限托底。'),
    ('cn_retail_bull', '中国市场散户多方', '关注赚钱效应、热门叙事与追涨反馈，同时说明转弱触发条件。'),
    ('cn_retail_bear', '中国市场散户空方', '关注亏损体验、避险、恐慌传播与观望资金回流条件。'),
]
ROLE_MAP = {key: dict(id=key, name=name, objective=objective) for key, name, objective in ROLES}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS event_simulation_runs(
 id TEXT PRIMARY KEY, graph_id INTEGER NOT NULL, created_at TEXT NOT NULL,
 status TEXT NOT NULL, request_json TEXT NOT NULL, seed_json TEXT NOT NULL,
 seed_sha256 TEXT NOT NULL, completed_calls INTEGER NOT NULL DEFAULT 0,
 report_json TEXT, error TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
 finished_at TEXT, parent_run_id TEXT);
CREATE TABLE IF NOT EXISTS event_simulation_turns(
 run_id TEXT NOT NULL REFERENCES event_simulation_runs(id), round_no INTEGER NOT NULL,
 role_id TEXT NOT NULL, turn_id TEXT NOT NULL, output_json TEXT NOT NULL,
 model_result_json TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(run_id,round_no,role_id));
CREATE UNIQUE INDEX IF NOT EXISTS event_simulation_one_active
 ON event_simulation_runs((1)) WHERE status IN ('QUEUED','RUNNING');
'''
_lock = threading.Lock()
_worker = None


def now():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def setup():
    with closing(connect()) as db:
        has_both = (
            db.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('event_simulation_runs','event_simulation_turns')"
            ).fetchone()[0]
            == 2
        )
        if not has_both:
            db.executescript(SCHEMA)


def recover_interrupted():
    setup()
    with closing(connect()) as db, db:
        db.execute("UPDATE event_simulation_runs SET status='INTERRUPTED',finished_at=?,error=? WHERE status IN ('RUNNING','QUEUED')",
                   (now(), '服务重启中断；已保存的角色发言仍可查看，不自动重发模型请求'))


def freeze(graph_id, *, cutoff=None):
    """Use the document version pinned by the graph; never substitute a later rewrite."""
    with closing(connect()) as db:
        graph = db.execute('SELECT * FROM event_graphs WHERE id=?', (graph_id,)).fetchone()
        if not graph:
            from . import on_demand_remote
            rem_bundle = on_demand_remote.get_remote_event_graph_payload(graph_id) if on_demand_remote.is_live_remote_enabled() else None
            if not rem_bundle:
                raise ValueError('请选择一个已有事件图')
            rg = rem_bundle['graph']
            sources = []
            for n in rem_bundle.get('nodes') or []:
                if n.get('node_type') not in ('source', 'SOURCE', 'source_claim'):
                    continue
                body = (n.get('content') or n.get('label') or '').strip()
                pub_at = n.get('published_at') or n.get('observed_at')
                if cutoff and (not pub_at or str(pub_at)[:10] > cutoff[:10]):
                    continue
                sources.append(dict(
                    id=len(sources) + 1,
                    document_id=int(n['id']),
                    title=n.get('label') or rg['title'],
                    excerpt=body[:600],
                    source_url=n.get('source_url'),
                    content_hash=hashlib.sha256(body.encode('utf-8')).hexdigest(),
                    content_stage='archived_excerpt' if body else 'headline_only',
                    published_at=pub_at,
                    captured_at=n.get('observed_at'),
                ))
                if len(sources) == 6:
                    break
            if not sources:
                raise ValueError('该图没有已存档的正文版本；先采集新闻并更新事件图')
            return dict(graph_id=graph_id, title=rg['title'], thesis=rg.get('thesis', ''),
                        frozen_at=now(), sources=sources, missing_version_ids=[],
                        evidence_limit=6, upstream_commit=UPSTREAM)
        nodes = db.execute('SELECT * FROM graph_nodes WHERE graph_id=? ORDER BY id', (graph_id,)).fetchall()
        sources, skipped, seen = [], [], set()
        for node in nodes:
            match = re.fullmatch(r'source_documents:(\d+)', node['relational_ref'] or '')
            if not match:
                continue
            doc_id = int(match[1])
            if doc_id in seen:
                continue
            seen.add(doc_id)
            doc = db.execute('SELECT * FROM source_documents WHERE id=?', (doc_id,)).fetchone()
            props = json.loads(node['properties_json'] or '{}')
            content_hash = props.get('content_hash')
            version = db.execute('''SELECT * FROM source_document_versions WHERE document_id=?
                AND content_hash=? ORDER BY id DESC LIMIT 1''', (doc_id, content_hash)).fetchone() if content_hash else None
            if not doc or not version:
                resolved = remote_or_embedded_source(node, doc_id, nodes)
                if not resolved:
                    skipped.append(doc_id)
                    continue
                if cutoff and (not resolved['published_at'] or resolved['published_at'][:10] > cutoff[:10]):
                    raise ValueError('历史模拟资料晚于预测起点或缺少发布日期')
                body = resolved['body'] or ''
                title = resolved['title'] or node['label']
                sources.append(dict(id=len(sources)+1, document_id=doc_id, title=title,
                    excerpt=body[:600], source_url=resolved['source_url'], content_hash=resolved['content_hash'],
                    content_stage='headline_only' if not body.strip() or body.strip()==title.strip() else 'archived_excerpt',
                    published_at=resolved['published_at'], captured_at=resolved['captured_at']))
                if len(sources) == 6:
                    break
                continue
            if cutoff and (not doc['published_at'] or doc['published_at'][:10] > cutoff[:10]):
                raise ValueError('历史模拟资料晚于预测起点或缺少发布日期')
            sources.append(dict(id=len(sources)+1, document_id=doc_id, title=version['title'],
                excerpt=version['body'][:600], source_url=doc['source_url'], content_hash=version['content_hash'],
                content_stage='headline_only' if not version['body'].strip() or version['body'].strip()==version['title'].strip() else 'archived_excerpt',
                published_at=doc['published_at'], captured_at=version['captured_at']))
            if len(sources) == 6:
                break
        if not sources:
            for node in nodes:
                if node['node_type'] != 'source_claim':
                    continue
                props = _props(node)
                src = props.get('source') if isinstance(props.get('source'), dict) else {}
                doc_id = int(src.get('document_id') or node['id'])
                if doc_id in seen:
                    continue
                seen.add(doc_id)
                published_at = src.get('published_at') or node['observed_at']
                if cutoff and (not published_at or published_at[:10] > cutoff[:10]):
                    raise ValueError('历史模拟资料晚于预测起点或缺少发布日期')
                body = (props.get('quote') or props.get('body') or node['label'] or '').strip()
                title = src.get('title') or node['label']
                sources.append(dict(id=len(sources)+1, document_id=doc_id, title=title,
                    excerpt=body[:600], source_url=src.get('source_url') or node['source_url'],
                    content_hash=src.get('content_sha256') or f'source_claim:{node["id"]}',
                    content_stage='archived_excerpt', published_at=published_at,
                    captured_at=src.get('acquired_at') or node['observed_at']))
                if len(sources) == 6:
                    break
    if not sources:
        raise ValueError('该图没有已存档的正文版本；先采集新闻并更新事件图')
    return dict(graph_id=graph_id, title=graph['title'], thesis=graph['thesis'],
                frozen_at=now(), sources=sources, missing_version_ids=skipped,
                evidence_limit=6, upstream_commit=UPSTREAM)


def validate_request(payload):
    graph_id, rounds = payload.get('graph_id'), payload.get('rounds', 2)
    scenario = payload.get('scenario', '')
    if type(graph_id) is not int or graph_id < 1:
        raise ValueError('事件图编号无效')
    if type(rounds) is not int or not 1 <= rounds <= 4:
        raise ValueError('模拟轮数应为 1 至 4')
    if not isinstance(scenario, str) or not 5 <= len(scenario.strip()) <= 800:
        raise ValueError('请用 5 至 800 字描述要模拟的事件或政策变化')
    return dict(graph_id=graph_id, rounds=rounds, scenario=scenario.strip(), model=chat.CHAT_MODEL)


def model_call_plan(task_counts):
    from . import model_router, models
    from .data_backend_client import remote_models
    selections = {task: model_router.chain(task) for task in task_counts}
    if remote_models() and any(any(row['model'] in models.CHAT_ALIASES for row in rows) and
                              any(row['model'] not in models.CHAT_ALIASES for row in rows) for rows in selections.values()):
        if not llm_budget.status()['available']:
            selections = {task: [row for row in rows if row['model'] not in models.CHAT_ALIASES]
                          if any(row['model'] not in models.CHAT_ALIASES for row in rows) else rows
                          for task, rows in selections.items()}
    legacy_calls = sum(count * (sum(row['model'] in models.CHAT_ALIASES for row in selections[task])
                               if selections[task] else 1) for task, count in task_counts.items())
    has_cloud_cost = any(row['model'] not in models.CHAT_ALIASES for rows in selections.values() for row in rows)
    unit_cost = ((llm_budget.MAX_PROMPT_BYTES + 1024 + 64 * 22) * llm_budget.INPUT_NANO_PER_TOKEN +
                 llm_budget.MAX_OUTPUT_TOKENS * llm_budget.OUTPUT_NANO_PER_TOKEN) / llm_budget.NANO_PER_CNY
    return dict(routed=any(selections.values()), legacy_calls=legacy_calls,
                legacy_cost_cny=round(legacy_calls * unit_cost, 4),
                max_cost_cny=None if has_cloud_cost else round(legacy_calls * unit_cost, 4))


def preflight_models(task_counts):
    """Check every default task before any routed task can spend money."""
    from . import model_router, models
    from urllib.parse import urlsplit
    from .data_backend_client import remote_models, model_preflight
    plan = model_call_plan(task_counts)
    remote = remote_models()
    if remote and plan['legacy_calls']:
        verified = model_preflight(chat.CHAT_MODEL)
        if not verified.get('configured') or not verified.get('currency_verified'):
            raise ValueError('数据后端未确认 DeepSeek 调用条件')
    for task in (() if remote else task_counts):
        rows = model_router.chain(task)
        if not rows:
            chat.require_chat_model(chat.CHAT_MODEL)
            continue
        usable = []
        for row in rows:
            local = urlsplit(row['base_url']).hostname in ('localhost', '127.0.0.1', '::1')
            configured = bool(model_router._key(row)) or local
            if row['model'] in models.CHAT_ALIASES:
                configured = bool(model_router._key(row)) and row['base_url'].rstrip('/') in (
                    'https://api.deepseek.com', 'https://api.deepseek.com/v1')
            usable.append(configured)
        if not any(usable):
            raise ValueError(model_router.TASKS[task][0] + '没有已配置凭据的可用模型路由')
    if plan['legacy_calls']:
        budget = llm_budget.status()
        if not budget['available']:
            raise ValueError(budget['unavailable_reason'])
        if plan['legacy_cost_cny'] > budget['remaining_cny']:
            raise ValueError('剩余 DeepSeek 预算不足以覆盖本次默认调用和路由候选上限，请减少轮数或调整任务路由')
    return plan


def preview(payload):
    from . import data_backend_client, on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        res = data_backend_client.domain_preview_event_simulation(payload)
        if isinstance(res, dict):
            out = dict(res)
            out.setdefault('roles', list(ROLE_MAP.values()))
            if 'budget' not in out:
                out['budget'] = llm_budget.status()
            out.setdefault('execution_mode', 'backend_operator')
            out.setdefault('operator', 'research.event_simulation')
            return out
        return res
    request = validate_request(payload)
    seed = freeze(request['graph_id'])
    calls = request['rounds'] * len(ROLES) + 1
    plan = model_call_plan({'event_role': request['rounds'] * len(ROLES), 'event_report': 1})
    return dict(request=request, seed=seed, roles=list(ROLE_MAP.values()), calls=calls, **plan,
                budget=llm_budget.status())


def _decode_json_field(obj, key):
    if key in obj and isinstance(obj[key], (dict, list)):
        return obj[key]
    raw = obj.get(key + '_json')
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return obj.get(key)


def _normalize_remote_simulation_detail(payload):
    if not isinstance(payload, dict):
        return None
    raw_run = payload.get('run') if isinstance(payload.get('run'), dict) else payload
    if not isinstance(raw_run, dict) or not raw_run.get('id'):
        return None
    item = {
        'id': str(raw_run['id']),
        'graph_id': int(raw_run.get('graph_id') or 0),
        'created_at': raw_run.get('created_at'),
        'status': str(raw_run.get('status') or 'COMPLETED'),
        'completed_calls': int(raw_run.get('completed_calls') or 0),
        'error': raw_run.get('error'),
        'cancel_requested': int(raw_run.get('cancel_requested') or 0),
        'finished_at': raw_run.get('finished_at'),
        'parent_run_id': raw_run.get('parent_run_id'),
        'seed_sha256': raw_run.get('seed_sha256') or '',
        'request': _decode_json_field(raw_run, 'request') or {'rounds': 2, 'scenario': '', 'graph_id': int(raw_run.get('graph_id') or 0)},
        'seed': _decode_json_field(raw_run, 'seed') or {'sources': []},
        'report': _decode_json_field(raw_run, 'report'),
        'execution_mode': str(payload.get('execution_mode') or raw_run.get('execution_mode') or 'backend_operator'),
        'operator': str(payload.get('operator') or raw_run.get('operator') or 'research.event_simulation'),
    }
    if payload.get('operator_job_id') or raw_run.get('operator_job_id'):
        item['operator_job_id'] = str(payload.get('operator_job_id') or raw_run.get('operator_job_id'))
    raw_turns = payload.get('turns') if isinstance(payload.get('turns'), list) else (raw_run.get('turns') if isinstance(raw_run.get('turns'), list) else [])
    turns = []
    for t in raw_turns:
        if not isinstance(t, dict):
            continue
        role_id = str(t.get('role_id') or '')
        r_no = int(t.get('round') if t.get('round') is not None else (t.get('round_no') or 1))
        out_val = t.get('output') if isinstance(t.get('output'), dict) else None
        if out_val is None and isinstance(t.get('output_json'), str):
            try:
                out_val = json.loads(t['output_json'])
            except ValueError:
                out_val = {}
        turns.append({
            'round': r_no,
            'role_id': role_id,
            'role_name': str(t.get('role_name') or ROLE_MAP.get(role_id, {}).get('name') or role_id),
            'turn_id': str(t.get('turn_id') or f'R{r_no}-{role_id}'),
            'output': out_val or {},
            'created_at': t.get('created_at'),
        })
    turns.sort(key=lambda x: (int(x.get('round') or 0), str(x.get('created_at') or ''), str(x.get('turn_id') or '')))
    item['turns'] = turns
    return item


def get(run_id):
    from . import data_backend_client, on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        try:
            rem = data_backend_client.domain_event_simulation(run_id)
            norm = _normalize_remote_simulation_detail(rem)
            if norm is not None:
                return norm
        except Exception:
            pass
    setup()
    with closing(connect()) as db:
        row = db.execute('SELECT * FROM event_simulation_runs WHERE id=?', (run_id,)).fetchone()
        if not row:
            raise ValueError('模拟任务不存在')
        item = dict(row)
        for field in ('request', 'seed', 'report'):
            item[field] = json.loads(item.pop(field+'_json') or 'null')
        item['turns'] = [dict(round=r['round_no'], role_id=r['role_id'], role_name=ROLE_MAP.get(r['role_id'], {}).get('name', r['role_id']),
            turn_id=r['turn_id'], output=json.loads(r['output_json']), created_at=r['created_at']) for r in db.execute(
            'SELECT * FROM event_simulation_turns WHERE run_id=? ORDER BY round_no,created_at', (run_id,))]
    return item


_REMOTE_SIM_LOCK = threading.RLock()
_REMOTE_SIM_MEM: dict = {}
_REMOTE_SIM_INFLIGHT: set = set()


def reset_remote_cache() -> None:
    with _REMOTE_SIM_LOCK:
        _REMOTE_SIM_MEM.clear()
        _REMOTE_SIM_INFLIGHT.clear()
    cdir = DATA_LAKE / "cache"
    if cdir.is_dir():
        for p in cdir.glob("event_simulations_*_v1.json"):
            try:
                p.unlink()
            except OSError:
                pass


def _can_spawn_bg_thread() -> bool:
    return getattr(threading.Thread, "__module__", "") == "threading"


def _sim_cache_file(graph_id=None) -> Path:
    suffix = f"g{int(graph_id)}" if graph_id is not None else "all"
    return DATA_LAKE / "cache" / f"event_simulations_{suffix}_v1.json"


def _fetch_remote_simulations_impl(graph_id=None) -> list[dict]:
    from . import data_backend_client, on_demand_remote
    ident = on_demand_remote._backend_identity()
    cache_key = (str(DATA_LAKE), ident, int(graph_id) if graph_id is not None else None)
    try:
        rem_res = data_backend_client.domain_event_simulations(graph_id=graph_id)
    except data_backend_client.BackendError:
        with _REMOTE_SIM_LOCK:
            if cache_key not in _REMOTE_SIM_MEM:
                _REMOTE_SIM_MEM[cache_key] = {"ts": time.monotonic() - 45.0, "runs": []}
        raise
    rem_items = (
        (rem_res.get('items') if isinstance(rem_res, dict) else None)
        or (rem_res.get('runs') if isinstance(rem_res, dict) else None)
        or []
    )
    title_by_gid = {
        int(g['id']): g['title']
        for g in on_demand_remote.list_remote_event_graphs(non_blocking=_can_spawn_bg_thread())
        if g.get('id') is not None
    }
    remote_runs = []
    seen_ids = set()
    for rr in rem_items:
        if not isinstance(rr, dict) or not rr.get('id'):
            continue
        rid = str(rr['id'])
        if rid in seen_ids:
            continue
        seen_ids.add(rid)
        gid = int(rr.get('graph_id') or 0)
        seed_obj = _decode_json_field(rr, 'seed')
        g_title = rr.get('graph_title') or (seed_obj.get('title') if isinstance(seed_obj, dict) else None) or title_by_gid.get(gid)
        remote_runs.append({
            'id': rid,
            'graph_id': gid,
            'created_at': rr.get('created_at'),
            'status': str(rr.get('status') or 'COMPLETED'),
            'completed_calls': int(rr.get('completed_calls') or 0),
            'error': rr.get('error'),
            'graph_title': g_title,
            'execution_mode': str(rr.get('execution_mode') or 'backend_operator'),
            'operator': str(rr.get('operator') or 'research.event_simulation'),
        })
    remote_runs.sort(key=lambda x: str(x.get('created_at') or ''), reverse=True)
    with _REMOTE_SIM_LOCK:
        _REMOTE_SIM_MEM[cache_key] = {"ts": time.monotonic(), "runs": remote_runs}
    try:
        cfile = _sim_cache_file(graph_id)
        cfile.parent.mkdir(parents=True, exist_ok=True)
        tmp = cfile.with_suffix(".tmp")
        tmp.write_text(json.dumps({"identity": ident, "saved_at": time.time(), "runs": remote_runs}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cfile)
    except OSError:
        pass
    return remote_runs


def _trigger_remote_simulations_refresh_async(graph_id=None) -> None:
    if not _can_spawn_bg_thread():
        return
    from . import on_demand_remote
    ident = on_demand_remote._backend_identity()
    cache_key = (str(DATA_LAKE), ident, int(graph_id) if graph_id is not None else None)
    with _REMOTE_SIM_LOCK:
        if cache_key in _REMOTE_SIM_INFLIGHT:
            return
        _REMOTE_SIM_INFLIGHT.add(cache_key)

    def _bg() -> None:
        try:
            _fetch_remote_simulations_impl(graph_id=graph_id)
        except Exception:
            pass
        finally:
            with _REMOTE_SIM_LOCK:
                _REMOTE_SIM_INFLIGHT.discard(cache_key)

    threading.Thread(target=_bg, name="event-simulations-swr", daemon=True).start()


def _get_remote_simulations_swr(graph_id=None, ttl_seconds: float = 60.0) -> list[dict] | None:
    from . import data_backend_client, on_demand_remote
    ident = on_demand_remote._backend_identity()
    cache_key = (str(DATA_LAKE), ident, int(graph_id) if graph_id is not None else None)
    now_m = time.monotonic()
    with _REMOTE_SIM_LOCK:
        entry = _REMOTE_SIM_MEM.get(cache_key)
    if entry is not None:
        if now_m - float(entry["ts"]) < ttl_seconds:
            return list(entry["runs"])
        _trigger_remote_simulations_refresh_async(graph_id=graph_id)
        return list(entry["runs"])

    cfile = _sim_cache_file(graph_id)
    if cfile.is_file():
        try:
            disk = json.loads(cfile.read_text(encoding="utf-8"))
            if isinstance(disk, dict) and disk.get("identity") == ident and isinstance(disk.get("runs"), list):
                age = max(0.0, time.time() - float(disk.get("saved_at") or 0.0))
                if age <= 30 * 86400.0:
                    runs = list(disk["runs"])
                    with _REMOTE_SIM_LOCK:
                        _REMOTE_SIM_MEM[cache_key] = {"ts": now_m - age, "runs": runs}
                    if age > ttl_seconds:
                        _trigger_remote_simulations_refresh_async(graph_id=graph_id)
                    return runs
        except (OSError, ValueError, TypeError):
            pass

    is_real_sim_api = (
        _can_spawn_bg_thread()
        and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1"
        and getattr(data_backend_client.domain_event_simulations, "__module__", "") == data_backend_client.__name__
        and getattr(data_backend_client.request, "__module__", "") == data_backend_client.__name__
    )
    if is_real_sim_api:
        _trigger_remote_simulations_refresh_async(graph_id=graph_id)
        return []

    return _fetch_remote_simulations_impl(graph_id=graph_id)


def start_background_warmup() -> None:
    from . import on_demand_remote
    if not on_demand_remote.is_live_remote_enabled():
        return
    _trigger_remote_simulations_refresh_async(graph_id=None)


def listing(graph_id=None):
    from .model_router import chain
    from . import data_backend_client, on_demand_remote
    setup()
    with closing(connect()) as db:
        if graph_id is not None:
            local_runs = [dict(r) for r in db.execute('''SELECT r.id,r.graph_id,r.created_at,r.status,r.completed_calls,r.error,g.title AS graph_title
                FROM event_simulation_runs r LEFT JOIN event_graphs g ON g.id=r.graph_id
                WHERE r.graph_id=? ORDER BY r.created_at DESC LIMIT 100''', (int(graph_id),))]
        else:
            local_runs = [dict(r) for r in db.execute('''SELECT r.id,r.graph_id,r.created_at,r.status,r.completed_calls,r.error,g.title AS graph_title
                FROM event_simulation_runs r LEFT JOIN event_graphs g ON g.id=r.graph_id
                ORDER BY r.created_at DESC LIMIT 100''')]

    live_remote = on_demand_remote.is_live_remote_enabled()
    runs = local_runs
    if live_remote:
        try:
            remote_runs = _get_remote_simulations_swr(graph_id=graph_id) or []
            seen_ids = {str(rr.get('id') or '') for rr in remote_runs if rr.get('id')}
            title_by_gid = {
                int(g['id']): g['title']
                for g in on_demand_remote.list_remote_event_graphs(non_blocking=_can_spawn_bg_thread())
                if g.get('id') is not None
            }
            for rr in remote_runs:
                if not rr.get('graph_title') and int(rr.get('graph_id') or 0) in title_by_gid:
                    rr['graph_title'] = title_by_gid[int(rr['graph_id'])]
            offline_local = []
            for r in local_runs:
                rid = str(r.get('id') or '')
                if not rid or rid in seen_ids:
                    continue
                if not r.get('graph_title') and int(r.get('graph_id') or 0) in title_by_gid:
                    r['graph_title'] = title_by_gid[int(r['graph_id'])]
                offline_local.append(r)
            offline_local.sort(key=lambda x: str(x.get('created_at') or ''), reverse=True)
            runs = (remote_runs + offline_local)[:100]
        except (data_backend_client.BackendError, ValueError, OSError):
            pass

    routes={task:chain(task) for task in ('event_role','event_report')}
    summary='；'.join(label+'：'+(' → '.join(row['label'] for row in routes[task]) or 'DeepSeek V4.1 Flash')
                     for task,label in [('event_role','角色'),('event_report','报告')])
    result = dict(roles=list(ROLE_MAP.values()), runs=runs, model=chat.CHAT_MODEL, budget=llm_budget.status(),
                  routed=any(routes.values()), route_summary=summary)
    if live_remote:
        result['execution_mode'] = 'backend_operator'
        result['operator'] = 'research.event_simulation'
    return result


def create(payload):
    from . import data_backend_client, on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        res = data_backend_client.domain_submit_event_simulation(payload)
        reset_remote_cache()
        return _normalize_remote_simulation_detail(res) or res
    global _worker
    setup()
    with _lock:
        with closing(connect()) as db:
            if db.execute("SELECT 1 FROM event_simulation_runs WHERE status IN ('RUNNING','QUEUED')").fetchone():
                raise ValueError('已有模拟任务在运行，请等它结束或先停止')
        plan = preview(payload)
        preflight_models({'event_role': plan['request']['rounds'] * len(ROLES), 'event_report': 1})
        run_id = uuid.uuid4().hex
        seed_json = dumps(plan['seed'])
        with closing(connect()) as db, db:
            db.execute('''INSERT INTO event_simulation_runs
                (id,graph_id,created_at,status,request_json,seed_json,seed_sha256) VALUES(?,?,?,'QUEUED',?,?,?)''',
                (run_id, plan['request']['graph_id'], now(), dumps(plan['request']), seed_json,
                 hashlib.sha256(seed_json.encode()).hexdigest()))
        _worker = threading.Thread(target=execute, args=(run_id,), daemon=True, name='event-simulation')
        _worker.start()
    return get(run_id)


def cancel(run_id):
    from . import data_backend_client, on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        res = data_backend_client.domain_cancel_event_simulation(run_id)
        reset_remote_cache()
        return _normalize_remote_simulation_detail(res) or res
    setup()
    with closing(connect()) as db, db:
        row = db.execute('SELECT 1 FROM event_simulation_runs WHERE id=?', (run_id,)).fetchone()
        if not row and data_backend_client.enabled():
            res = data_backend_client.domain_cancel_event_simulation(run_id)
            reset_remote_cache()
            return _normalize_remote_simulation_detail(res) or res
        db.execute("UPDATE event_simulation_runs SET cancel_requested=1 WHERE id=? AND status IN ('RUNNING','QUEUED')", (run_id,))
    return get(run_id)


def retry_report(run_id):
    """Manual report-only retry: reuse saved roles and charge only one new call."""
    from . import data_backend_client, on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        res = data_backend_client.domain_report_event_simulation(run_id)
        reset_remote_cache()
        return _normalize_remote_simulation_detail(res) or res
    global _worker
    with _lock:
        run=get(run_id)
        if run['status'] not in ('FAILED','INTERRUPTED') or len(run['turns'])!=run['request']['rounds']*len(ROLES):
            raise ValueError('只有角色发言全部保存、报告未完成的任务可重写报告')
        preflight_models({'event_report': 1})
        with closing(connect()) as db,db:
            if db.execute("SELECT 1 FROM event_simulation_runs WHERE status IN ('RUNNING','QUEUED')").fetchone():
                raise ValueError('已有任务运行中')
            db.execute("UPDATE event_simulation_runs SET status='RUNNING',error=NULL,cancel_requested=0,finished_at=NULL WHERE id=?",(run_id,))
        _worker=threading.Thread(target=complete_report,args=(run_id,),daemon=True,name='event-report')
        _worker.start()
    return get(run_id)


def complete_report(run_id,complete=None):
    try:
        run=get(run_id)
        report=report_agent(run,complete or chat._completion)
        with closing(connect()) as db,db:
            db.execute('UPDATE event_simulation_runs SET report_json=?,completed_calls=completed_calls+1 WHERE id=?',(dumps(report),run_id))
        finish(run_id,'COMPLETED')
    except Exception as exc:
        finish(run_id,'FAILED',str(exc) if isinstance(exc,(ValueError,chat.ChatError)) else type(exc).__name__)


def checked_json(text):
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        raise ValueError('模型未返回约定 JSON') from None
    if not isinstance(value, dict):
        raise ValueError('模型输出应为 JSON 对象')
    return value


def validate_turn(value, seed, previous):
    if value.get('stance') not in ('bullish', 'bearish', 'neutral', 'conditional'):
        raise ValueError('角色立场字段无效')
    for key in ('action', 'rationale', 'invalidation'):
        if not isinstance(value.get(key), str) or not 1 <= len(value[key]) <= 500:
            raise ValueError('角色发言字段缺失或过长：' + key)
    for key, allowed in [('source_ids', {s['id'] for s in seed['sources']}),
                         ('responds_to', {t['turn_id'] for t in previous})]:
        ids = value.get(key)
        if not isinstance(ids, list) or any(type(x) not in (str, int) or x not in allowed for x in ids):
            raise ValueError('角色引用了不存在的材料或同轮/未来发言')
    gaps=value.get('evidence_gaps',[])
    if not isinstance(gaps,list) or len(gaps)>8 or any(not isinstance(x,str) or not 1<=len(x)<=200 for x in gaps):
        raise ValueError('缺失资料字段格式无效')
    if not value['source_ids'] and not gaps:
        raise ValueError('无直接证据时必须指出缺少哪些资料')
    return {**{k:value[k] for k in ('stance','action','rationale','invalidation','source_ids','responds_to')},'evidence_gaps':gaps}


def compact_turn(turn):
    output=turn['output']
    compact={key:output[key][:limit] for key,limit in [('action',100),('rationale',150),('invalidation',100)]}
    compact.update(stance=output['stance'],source_ids=output['source_ids'],
                   responds_to=output['responds_to'][:11],evidence_gaps=[s[:60] for s in output.get('evidence_gaps',[])[:3]])
    return dict(id=turn['turn_id'],role=turn['role_name'],**compact,
                text_is_excerpt=any(compact[key]!=output[key] for key in ('action','rationale','invalidation')))


def validate_report(value, seed, observed):
    if not isinstance(value.get('summary'), str) or not 1 <= len(value['summary']) <= 400:
        raise ValueError('报告摘要无效')
    sections = value.get('sections')
    if not isinstance(sections, list) or not 2 <= len(sections) <= 4:
        raise ValueError('报告需要2至4节')
    trace_ids = {t['id'] for t in observed}; source_ids = {s['id'] for s in seed['sources']}
    for section in sections:
        if not isinstance(section, dict):
            raise ValueError('报告章节格式无效')
        for field in ('title', 'text'):
            if not isinstance(section.get(field), str) or not 1 <= len(section[field]) <= 600:
                raise ValueError('报告章节文字缺失或过长')
        for key, allowed in [('trace_ids', trace_ids), ('source_ids', source_ids)]:
            refs = section.get(key)
            if not isinstance(refs, list) or (key == 'trace_ids' and not refs) or any(type(x) not in (str, int) or x not in allowed for x in refs):
                raise ValueError('报告引用了未观察到的资料或角色发言')
    result = dict(summary=value['summary'], sections=sections)
    targets = seed.get('forecast_targets', [])
    if targets:
        expected = {(t['symbol'], d) for t in targets for d in t['checkpoints']}
        forecasts = value.get('forecasts')
        if not isinstance(forecasts, list) or len(forecasts) != len(expected):
            raise ValueError('历史案例报告缺少约定市场或预测日期')
        found = set()
        for item in forecasts:
            if not isinstance(item, dict):
                raise ValueError('预测格式错误')
            key = (item.get('symbol'), item.get('date'))
            if key not in expected or key in found or item.get('direction') not in ('up','down','flat'):
                raise ValueError('预测标的、日期或方向无效')
            found.add(key)
        result['forecasts'] = [{'symbol':f['symbol'],'date':f['date'],'direction':f['direction']} for f in forecasts]
    return result


def report_agent(run, complete):
    """ReportAgent observes saved traces; citations are validated against actual turns."""
    traces = [compact_turn(t) for t in run['turns']]
    # Include every role from the last round. Earlier turns remain in the persisted timeline.
    last_round = max(t['round'] for t in run['turns'])
    observed = [compact_turn(t) for t in run['turns'] if t['round'] == last_round]
    prompt = dict(task='REPORT', scenario=run['request']['scenario'], timeline=observed,
        schema={'summary':'60字内', 'sections':[{'title':'12字内', 'text':'90字内',
            'trace_ids':['R1-us_bull'], 'source_ids':[1]}]},
        instructions='只输出2节：一节总结主要传导与分歧，一节总结触发/失效条件与缺失资料。每节最多引用3个发言和2个资料编号，不逐角色复述。总输出必须小于700 tokens。角色无直接证据的推演标作假设，不得升级为市场事实。')
    if run['seed'].get('forecast_targets'):
        prompt['forecast_targets'] = run['seed']['forecast_targets']
        prompt['schema']['forecasts'] = [{'symbol':'逐个使用forecast_targets中的symbol','date':'逐个使用checkpoints中的日期','direction':'up|down|flat'}]
        prompt['instructions'] = ('只输出2节，每节35字内，摘要30字内；另外forecasts必须覆盖每个目标的每个检查日。'
            'direction是相对于预测起点最后已知收盘价的累计变动：涨幅>2%为up，跌幅>2%为down，其余flat。'
            '预测的日期不代表已发生事实；不得调用模型记忆中的起点之后新闻。总输出不超过850 tokens。')
        prompt['as_of'] = run['seed'].get('cutoff')
    def validator(result):
        return validate_report(checked_json(result['content']), run['seed'], observed)
    result = complete([{'role':'user','content':dumps(prompt)}], context={'sources':run['seed']['sources']},
                      purpose='event_report', validator=validator)
    value = validator(result)
    return dict(**value, evidence=run['seed']['sources'],
                observed_turn_ids=[t['id'] for t in observed], total_turns=len(traces),
                model=result.get('model', chat.CHAT_MODEL), accounting=result.get('accounting'), attempts=result.get('attempts', []))


def execute(run_id, complete=None):
    complete = complete or chat._completion
    try:
        with closing(connect()) as db, db:
            db.execute("UPDATE event_simulation_runs SET status='RUNNING' WHERE id=?", (run_id,))
        run = get(run_id); seed = run['seed']
        for round_no in range(1, run['request']['rounds']+1):
            # All roles see only completed earlier rounds, independent of iteration order.
            previous = list(get(run_id)['turns'])
            latest = [t for t in previous if t['round'] == round_no-1]
            for key, name, objective in ROLES:
                if get(run_id)['cancel_requested']:
                    finish(run_id, 'CANCELLED'); return
                prompt = dict(task='ROLE', role=name, objective=objective, round=round_no,
                    scenario=run['request']['scenario'], public_previous_round=[compact_turn(t) for t in latest],
                    own_memory=[compact_turn(t) for t in previous if t['role_id']==key],
                    schema={'stance':'bullish|bearish|neutral|conditional', 'action':'拟采取的政策/配置/观望动作，100字内',
                        'rationale':'原因，150字内', 'invalidation':'何种新资料会推翻判断，100字内',
                        'source_ids':[1], 'responds_to':['上一轮发言ID；首轮空数组'],
                        'evidence_gaps':['缺少的关键数据；无缺口则空数组；没有相关证据时source_ids为空，不凑引用']})
                if seed.get('cutoff'):
                    prompt['as_of'] = seed['cutoff']
                    prompt['forecast_targets'] = seed.get('forecast_targets', [])
                    prompt['historical_replay_rule'] = ('只使用给定起点之前的资料。不要引用记忆中的未来已发生新闻或价格。'
                        '讨论目标各阶段相对起点的大致涨跌、传导条件及反证。每个文字字段不超过70字，输出不超过650 tokens。')
                def validator(result):
                    return validate_turn(checked_json(result['content']), seed, previous)
                result = complete([{'role':'user','content':dumps(prompt)}],
                    context={'sources':seed['sources']}, purpose='event_role', validator=validator)
                output = validator(result)
                with closing(connect()) as db, db:
                    db.execute('INSERT INTO event_simulation_turns VALUES(?,?,?,?,?,?,?)',
                        (run_id,round_no,key,f'R{round_no}-{key}',dumps(output),dumps(result),now()))
                    db.execute('UPDATE event_simulation_runs SET completed_calls=completed_calls+1 WHERE id=?',(run_id,))
        run = get(run_id)
        if run['cancel_requested']:
            finish(run_id, 'CANCELLED'); return
        report = report_agent(run, complete)
        with closing(connect()) as db, db:
            db.execute('UPDATE event_simulation_runs SET report_json=?,completed_calls=completed_calls+1 WHERE id=?', (dumps(report),run_id))
        finish(run_id,'COMPLETED')
    except Exception as exc:
        # Existing model errors are deliberately sanitized by the shared caller.
        error = str(exc) if isinstance(exc,(ValueError,chat.ChatError)) else type(exc).__name__
        finish(run_id,'FAILED',error)


def finish(run_id,status,error=None):
    with closing(connect()) as db, db:
        db.execute('UPDATE event_simulation_runs SET status=?,finished_at=?,error=? WHERE id=?', (status,now(),error,run_id))
