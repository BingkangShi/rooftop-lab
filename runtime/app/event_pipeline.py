"""Versioned public-news → evidence → graph → prospective sentiment baseline.

Eastmoney adapter adapted from rooftop continuous_learning._fetch_eastmoney_news;
upstream license and commit are preserved in extensions/rooftop/UPSTREAM.json.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit
import uuid

from .db import connect, DATA_LAKE, ROOT
from . import data_backend_client, data_sync as sync, on_demand_remote
from .persistence import persist_source_documents, persist_event_graph

VERSION='headline-persistence-1'
SCHEMA='''
CREATE TABLE IF NOT EXISTS event_pipeline_runs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,
 created_at TEXT NOT NULL,finished_at TEXT,result_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS event_predictions(id INTEGER PRIMARY KEY,topic TEXT NOT NULL,input_hash TEXT NOT NULL,
 issued_at TEXT NOT NULL,due_at TEXT NOT NULL,score REAL,graph_id INTEGER,payload_json TEXT NOT NULL,
 outcome_json TEXT,UNIQUE(topic,input_hash));
'''
POSITIVE=('上涨','增长','突破','回暖','利好','改善','增持','创新高')
NEGATIVE=('下跌','下降','暴跌','亏损','衰退','利空','减持','恐慌','危机')


def setup():
    with closing(connect()) as db,db:
        db.executescript(SCHEMA)
        for code,name,homepage in (('eastmoney_news','东方财富新闻检索','https://so.eastmoney.com/'),('sina_news','新浪财经滚动','https://finance.sina.com.cn/roll/')):
            db.execute('''INSERT OR IGNORE INTO data_sources(code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
                VALUES(?,?,'NEWS','PUBLIC_HTTP',50,1,'公开页面，低频只读；转载不算独立核验',?)''',(code,name,homepage))


def terms():
    """Small theme set from the explicit research pool, never the full market."""
    pool = []
    try:
        with closing(connect()) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='research_pool'").fetchone():
                pool = [json.loads(r[0]) for r in db.execute('SELECT item_json FROM research_pool ORDER BY rowid')]
    except Exception:
        pool = []
    if not pool:
        try:
            from .research_pool import seed
            pool = seed()
        except Exception:
            pool = []
    available=' '.join(str(r.get('name',''))+' '+str(r.get('group','')) for r in pool)
    return ['A股']+[t for t in ('芯片','半导体','机器人','软件','银行','保险','煤炭','石油','黄金','有色','小盘','国债','食品','传媒') if t in available]


def clean(value):return html.unescape(re.sub('<[^>]*>','',str(value or ''))).strip()


def lexical(text):
    up=sum(text.count(t) for t in POSITIVE);down=sum(text.count(t) for t in NEGATIVE)
    return (up-down)/(up+down) if up+down else None


def source_check(doc):
    """Audit traceability independently of the model; availability is not truth."""
    url=urlsplit(doc.get('source_url') or '')
    raw_path_str = str(doc.get('raw_path') or '').strip()
    if doc.get('_remote_backend') or raw_path_str.startswith('data_backend:'):
        archived = True
        digest = doc.get('content_hash') or hashlib.sha256((str(doc.get('title','')) + '\n' + str(doc.get('body',''))).encode('utf-8')).hexdigest()
    else:
        try:
            root=DATA_LAKE.resolve()
            path=Path(raw_path_str).resolve() if raw_path_str else Path()
            archived=bool(raw_path_str) and path.is_relative_to(root) and path.is_file()
        except OSError:
            archived=False
            path=Path()
        digest=hashlib.sha256(path.read_bytes()).hexdigest() if archived else None
    return dict(url_valid=url.scheme in ('http','https') and bool(url.hostname) and not url.username,
                archive_exists=archived,archive_sha256=digest,
                distributor=url.hostname,claimed_publisher=doc.get('source_name'),
                publisher_identity_verified=False,independent_claim_verification='UNVERIFIED',
                note='已核对引用格式及原始存档；未独立确认报道事实，转载不是独立信源。')


def fetch_news(provider,keyword=''):
    """Shared persistent news collectors, also used by source-watchlist updates."""
    if provider in ('eastmoney', 'eastmoney_roll'):
        from .data_sources.eastmoney_news import search, collect_latest
        return search(keyword) if provider == 'eastmoney' else collect_latest()
    if provider == 'sina':
        from .data_sources.news_feeds import collect
        return collect('sina_news')
    raise ValueError('UNKNOWN_NEWS_PROVIDER')


def parse_time(value):
    try:
        value=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return value.replace(tzinfo=sync.TZ) if value.tzinfo is None else value
    except (ValueError,TypeError):return None


def evidence_at(instant):
    """Latest archived VERSION available then, not today's rewritten article."""
    try:
        remote_rows = data_backend_client.source_documents()
    except Exception:
        remote_rows = None
    if remote_rows is not None:
        cutoff = parse_time(instant.isoformat()) if hasattr(instant, 'isoformat') else parse_time(instant)
        remote_output = []
        for raw in remote_rows:
            if raw.get('document_type') != 'event_news':
                continue
            doc = dict(raw)
            first_seen = doc.get('captured_at') or doc.get('created_at') or doc.get('published_at')
            stamp = parse_time(first_seen)
            if cutoff and stamp and stamp > cutoff:
                continue
            doc.setdefault('first_seen', first_seen)
            doc.setdefault('raw_path', str(DATA_LAKE / 'raw' / 'remote_backend'))
            doc.setdefault('content_hash', hashlib.sha256((str(doc.get('title','')) + '\n' + str(doc.get('body',''))).encode('utf-8')).hexdigest())
            doc.setdefault('metadata_json', '{}')
            doc['_remote_backend'] = True
            remote_output.append(doc)
        remote_output.sort(key=lambda r: int(r.get('id') or 0), reverse=True)
        if remote_output:
            return remote_output[:3000]
    with closing(connect()) as db:
        records=db.execute('''SELECT d.*,v.title version_title,v.body version_body,
            v.content_hash version_hash,v.raw_path version_path,v.metadata_json version_metadata,
            (SELECT min(captured_at) FROM source_document_versions WHERE document_id=d.id) first_seen
            FROM source_documents d JOIN source_document_versions v ON v.id=(
                SELECT id FROM source_document_versions WHERE document_id=d.id AND captured_at<=?
                ORDER BY captured_at DESC,id DESC LIMIT 1)
            WHERE d.document_type='event_news' ORDER BY d.id DESC LIMIT 3000''',(instant.isoformat(),)).fetchall()
    output=[]
    for row in records:
        doc=dict(row)
        for field,key in (('title','version_title'),('body','version_body'),('content_hash','version_hash'),('raw_path','version_path'),('metadata_json','version_metadata')):doc[field]=doc.pop(key)
        output.append(doc)
    return output


def evaluate_due(instant=None):
    """Local-only expiry checks run even with collection OFF. Never backdate input."""
    instant=instant or datetime.now(timezone.utc)
    with closing(connect()) as db:pending=db.execute('SELECT * FROM event_predictions WHERE outcome_json IS NULL AND due_at<=?',(instant.isoformat(),)).fetchall()
    for row in pending:
        due=parse_time(row['due_at']);issued=parse_time(row['issued_at']);samples=[];titles=set();ids=[]
        frozen=json.loads(row['payload_json']);excluded=set(frozen.get('evidence_ids',[]))
        titles.update(re.sub(r'\W','',d['title']) for d in evidence_at(issued) if d['id'] in excluded)
        for doc in evidence_at(due):
            stamp=parse_time(doc['first_seen']);publication=parse_time(doc.get('published_at') or doc['first_seen'])
            text=doc['title']+' '+doc['body'];signal=lexical(text);key=re.sub(r'\W','',doc['title'])
            audit=source_check(doc)
            if doc['id'] not in excluded and stamp and publication and issued<stamp<=due and publication<=due and row['topic'] in text and signal is not None and key not in titles and audit['url_valid'] and audit['archive_exists']:
                samples.append(signal);titles.add(key);ids.append(doc['id'])
        actual=sum(samples)/len(samples) if samples else None
        outcome=dict(status='SCORED' if actual is not None and row['score'] is not None else 'INSUFFICIENT_NEW_EVIDENCE',
            sample_count=len(samples),evidence_ids=ids,actual=actual,
            absolute_error=abs(actual-row['score']) if actual is not None and row['score'] is not None else None,evaluated_at=instant.isoformat())
        with closing(connect()) as db,db:db.execute('UPDATE event_predictions SET outcome_json=? WHERE id=? AND outcome_json IS NULL',(sync.dumps(outcome),row['id']))
    return len(pending)


def rebuild(instant=None):
    instant=instant or datetime.now(timezone.utc);cutoff=instant-timedelta(days=7)
    docs=evidence_at(instant)
    accepted=[];rejected=0
    for doc in docs:
        when=parse_time(doc.get('published_at') or doc.get('first_seen'))
        check=source_check(doc)
        first_seen=parse_time(doc.get('first_seen'))
        if not when or not first_seen or first_seen>instant or not cutoff<=when<=instant or not check['url_valid'] or not check['archive_exists']:
            rejected+=1;continue
        accepted.append((doc,check))
    forecasts=[]
    for topic in terms():
        selected=[];seen=set()
        for doc,check in accepted:
            text=doc['title']+' '+doc['body'];meta=json.loads(doc['metadata_json'])
            if topic not in text and meta.get('query')!=topic:continue
            identity=hashlib.sha256(re.sub(r'\W','',doc['title']).encode()).hexdigest()
            if identity in seen:continue # same headline on two portals is ONE observation
            seen.add(identity);selected.append((doc,check,lexical(text)))
            if len(selected)>=20:break
        if not selected:continue
        signature=hashlib.sha256(sync.dumps(sorted((d['id'],d['content_hash']) for d,_,_ in selected)).encode()).hexdigest()
        with closing(connect()) as db:
            old=db.execute('SELECT id FROM event_predictions WHERE topic=? AND input_hash=?',(topic,signature)).fetchone()
        if old:continue
        scores=[s for _,_,s in selected if s is not None];score=sum(scores)/len(scores) if scores else None
        prediction=dict(model=VERSION,issued_at=instant.isoformat(),due_at=(instant+timedelta(hours=24)).isoformat(),
            score=score,sample_count=len(selected),scored_count=len(scores),probability=None,calibrated=False,
            target='未来24小时新收录报道的词典情绪均值（−1至1），持久性基线；不是价格或收益预测',
            evidence_ids=[d['id'] for d,_,_ in selected],
            research_signal='悲观情绪，进入研究队列；不等于买入信号' if score is not None and score<-.3 else '继续观察；乐观不直接推导卖出',
            caveats=['词典不理解否定/讽刺/事件因果','多门户不等于多独立信源','报道事实未独立证实'])
        nodes=[dict(node_key='topic',node_type='TOPIC',label=topic,fact_opinion='研究主题'),
               dict(node_key='forecast',node_type='FORECAST',label='24小时情绪基线',fact_opinion='待验证假设',properties=prediction,observed_at=instant.isoformat())]
        edges=[dict(from_='topic',to='forecast',relation_type='情景假设')]
        for doc,check,signal in selected:
            key='doc-'+str(doc['id'])
            nodes.append(dict(node_key=key,node_type='SOURCE',label=doc['title'],fact_opinion='报道/观点，事实待独立核验',
                source_url=doc['source_url'],relational_ref='source_documents:'+str(doc['id']),observed_at=doc['first_seen'],
                properties={'source_audit':check,'sentiment':signal,'content_hash':doc['content_hash']}))
            edges.append(dict(from_=key,to='topic',relation_type='提及主题'))
        edges=[{'from':e.pop('from_'),**e,'confidence':0.0,'properties':{'causality_verified':False}} for e in edges]
        saved=persist_event_graph(dict(graph_key='news-'+hashlib.sha256(topic.encode()).hexdigest()[:16],
            title=topic+' · 新闻证据与情绪',thesis=prediction['target'],status='UNVERIFIED'),nodes,edges)
        with closing(connect()) as db,db:
            db.execute('INSERT OR IGNORE INTO event_predictions(topic,input_hash,issued_at,due_at,score,graph_id,payload_json) VALUES(?,?,?,?,?,?,?)',
                       (topic,signature,prediction['issued_at'],prediction['due_at'],score,saved['graph_id'],sync.dumps(prediction)))
        forecasts.append({'topic':topic,**saved,**prediction})
    evaluate_due(instant)
    return dict(status='SUCCESS' if accepted else 'EMPTY',rows=len(accepted),rejected=rejected,new_forecasts=forecasts,
                note='报道真实性仍待独立验证；基线只预测文本情绪，不给交易指令。')


_REMOTE_PRED_LOCK = threading.RLock()
_REMOTE_PRED_CACHE = {'ts': 0.0, 'ident': '', 'lake': '', 'payload': None, 'inflight': False}


def _invalidate_remote_pred_cache():
    with _REMOTE_PRED_LOCK:
        _REMOTE_PRED_CACHE.update(ts=0.0, payload=None, inflight=False)
    try:
        f = Path(DATA_LAKE) / 'remote_cache' / 'domain_event_predictions_v2.json'
        if f.is_file():
            f.unlink()
    except OSError:
        pass


def _fetch_and_store_remote_event_predictions(ident: str, lake_str: str, cache_file: Path):
    rem = data_backend_client.domain_event_predictions()
    if isinstance(rem, dict):
        with _REMOTE_PRED_LOCK:
            _REMOTE_PRED_CACHE.update(ts=time.monotonic(), ident=ident, lake=lake_str, payload=rem)
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_file.with_name(f'.{cache_file.name}.{uuid.uuid4().hex[:8]}.tmp')
            tmp.write_text(json.dumps({'ident': ident, 'saved_at': time.time(), 'payload': rem}, ensure_ascii=False), encoding='utf-8')
            tmp.replace(cache_file)
        except OSError:
            pass
    return rem


def _refresh_remote_event_predictions_async(ident: str, lake_str: str, cache_file: Path) -> None:
    import os as _os
    if (
        getattr(threading.Thread, '__module__', '') != 'threading'
        or _os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') == '1'
        or getattr(data_backend_client.domain_event_predictions, '__module__', '') != data_backend_client.__name__
        or getattr(data_backend_client.request, '__module__', '') != data_backend_client.__name__
    ):
        return
    with _REMOTE_PRED_LOCK:
        if _REMOTE_PRED_CACHE.get('inflight'):
            return
        _REMOTE_PRED_CACHE['inflight'] = True

    def _bg() -> None:
        try:
            _fetch_and_store_remote_event_predictions(ident, lake_str, cache_file)
        except Exception:
            pass
        finally:
            with _REMOTE_PRED_LOCK:
                _REMOTE_PRED_CACHE['inflight'] = False

    threading.Thread(target=_bg, name='event-predictions-swr', daemon=True).start()


def _cached_remote_event_predictions(ttl_seconds=300.0):
    import os as _os
    ident = on_demand_remote._backend_identity()
    lake_str = str(DATA_LAKE)
    now_m = time.monotonic()
    cache_file = Path(DATA_LAKE) / 'remote_cache' / 'domain_event_predictions_v2.json'
    can_swr = (
        getattr(threading.Thread, '__module__', '') == 'threading'
        and _os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
        and getattr(data_backend_client.domain_event_predictions, '__module__', '') == data_backend_client.__name__
        and getattr(data_backend_client.request, '__module__', '') == data_backend_client.__name__
    )

    with _REMOTE_PRED_LOCK:
        cached_mem = _REMOTE_PRED_CACHE.get('payload')
        same_mem = _REMOTE_PRED_CACHE.get('ident') == ident and _REMOTE_PRED_CACHE.get('lake') == lake_str and isinstance(cached_mem, dict)
        mem_ts = float(_REMOTE_PRED_CACHE.get('ts') or 0.0)
    if same_mem:
        runs_mem = cached_mem.get('pipeline_runs') or cached_mem.get('runs') or []
        eff_ttl = 6.0 if any(isinstance(r, dict) and r.get('status') in ('QUEUED', 'RUNNING') for r in runs_mem) else ttl_seconds
        if now_m - mem_ts < eff_ttl:
            return cached_mem
        if can_swr:
            _refresh_remote_event_predictions_async(ident, lake_str, cache_file)
            return cached_mem

    try:
        if cache_file.is_file():
            disk_obj = json.loads(cache_file.read_text(encoding='utf-8'))
            if disk_obj.get('ident') == ident and isinstance(disk_obj.get('payload'), dict):
                pl = disk_obj['payload']
                runs_d = pl.get('pipeline_runs') or pl.get('runs') or []
                eff_ttl = 6.0 if any(isinstance(r, dict) and r.get('status') in ('QUEUED', 'RUNNING') for r in runs_d) else ttl_seconds
                age = max(0.0, time.time() - float(disk_obj.get('saved_at') or 0.0))
                if age < eff_ttl:
                    with _REMOTE_PRED_LOCK:
                        _REMOTE_PRED_CACHE.update(ts=now_m - age, ident=ident, lake=lake_str, payload=pl)
                    return pl
                if can_swr and age <= 30 * 86400.0:
                    with _REMOTE_PRED_LOCK:
                        _REMOTE_PRED_CACHE.update(ts=now_m - age, ident=ident, lake=lake_str, payload=pl)
                    _refresh_remote_event_predictions_async(ident, lake_str, cache_file)
                    return pl
    except Exception:
        pass
    return _fetch_and_store_remote_event_predictions(ident, lake_str, cache_file)


def enqueue(kind='network', payload=None):
    from .event_forecast_cache import enforce_event_forecast_api_policy
    if isinstance(kind, dict):
        payload = kind
        kind = payload.get('kind', 'network')
    if payload is not None:
        enforce_event_forecast_api_policy(payload)
    if kind not in ('network','local'):raise ValueError('未知事件更新模式')
    if on_demand_remote.is_live_remote_enabled():
        res = data_backend_client.domain_submit_event_prediction_pipeline(kind)
        _invalidate_remote_pred_cache()
        if isinstance(res, dict):
            out = dict(res)
            out.setdefault('execution_mode', 'backend_operator')
            out.setdefault('operator', 'research.event_prediction_pipeline')
            return out
        return res
    if kind=='network' and not sync.settings()['network_enabled']:raise ValueError('请先在设置中开启允许行情联网')
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        active=db.execute("SELECT id FROM event_pipeline_runs WHERE status IN ('QUEUED','RUNNING')").fetchone()
        if active:return {'id':active[0],'already_running':True}
        key=uuid.uuid4().hex
        db.execute('INSERT INTO event_pipeline_runs(id,kind,status,created_at) VALUES(?,?,?,?)',(key,kind,'QUEUED',sync.now()))
    service.wake.set();return {'id':key,'status':'QUEUED'}


def _decode_obj(raw, default=None):
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except ValueError:
            return default
    return default


def status():
    setup()
    with closing(connect()) as db:
        local_runs=[dict(r) for r in db.execute('SELECT * FROM event_pipeline_runs ORDER BY created_at DESC LIMIT 20')]
        local_predictions=[dict(r) for r in db.execute('SELECT * FROM event_predictions ORDER BY id DESC LIMIT 60')]
    for r in local_runs:r['result']=json.loads(r.pop('result_json'))
    for p in local_predictions:p['payload']=json.loads(p.pop('payload_json'));p['outcome']=json.loads(p.pop('outcome_json') or 'null')

    live_remote = on_demand_remote.is_live_remote_enabled()
    runs = local_runs
    predictions = local_predictions
    if live_remote:
        try:
            rem = _cached_remote_event_predictions()
            rem_runs = (
                (rem.get('pipeline_runs') if isinstance(rem, dict) else None)
                or (rem.get('runs') if isinstance(rem, dict) else None)
                or []
            )
            rem_preds = (rem.get('predictions') if isinstance(rem, dict) else None) or []

            remote_runs = []
            seen_run_ids = set()
            for rr in rem_runs:
                if not isinstance(rr, dict) or not rr.get('id'):
                    continue
                rid = str(rr['id'])
                if rid in seen_run_ids:
                    continue
                seen_run_ids.add(rid)
                res_obj = rr.get('result') if isinstance(rr.get('result'), dict) else _decode_obj(rr.get('result_json'), {})
                remote_runs.append({
                    'id': rid,
                    'kind': str(rr.get('kind') or 'network'),
                    'status': str(rr.get('status') or 'COMPLETED'),
                    'created_at': rr.get('created_at'),
                    'finished_at': rr.get('finished_at'),
                    'result': res_obj if isinstance(res_obj, dict) else {},
                    'execution_mode': str(rr.get('execution_mode') or 'backend_operator'),
                    'operator': str(rr.get('operator') or 'research.event_prediction_pipeline'),
                })
            remote_runs.sort(key=lambda x: str(x.get('created_at') or ''), reverse=True)
            offline_runs = [
                r for r in local_runs
                if str(r.get('id') or '') not in seen_run_ids
                and (not remote_runs or str(r.get('id') or '') != 'showcase-seed-20261028')
            ]
            offline_runs.sort(key=lambda x: str(x.get('created_at') or ''), reverse=True)
            runs = (remote_runs + offline_runs)[:20]

            remote_preds = []
            seen_pred_keys = set()
            seen_pred_ids = set()
            for rp in rem_preds:
                if not isinstance(rp, dict):
                    continue
                pid = int(rp.get('id') or 0)
                ihash = str(rp.get('input_hash') or '')
                topic = str(rp.get('topic') or '')
                if (ihash and (topic, ihash) in seen_pred_keys) or (pid and pid in seen_pred_ids):
                    continue
                if ihash:
                    seen_pred_keys.add((topic, ihash))
                if pid:
                    seen_pred_ids.add(pid)
                pl_obj = rp.get('payload') if isinstance(rp.get('payload'), dict) else _decode_obj(rp.get('payload_json'), {})
                out_obj = rp.get('outcome') if isinstance(rp.get('outcome'), dict) else _decode_obj(rp.get('outcome_json'), None)
                remote_preds.append({
                    'id': pid,
                    'topic': topic,
                    'input_hash': ihash,
                    'issued_at': rp.get('issued_at'),
                    'due_at': rp.get('due_at'),
                    'score': rp.get('score'),
                    'graph_id': rp.get('graph_id'),
                    'payload': pl_obj if isinstance(pl_obj, dict) else {},
                    'outcome': out_obj,
                })
            remote_preds.sort(key=lambda x: (str(x.get('issued_at') or ''), int(x.get('id') or 0)), reverse=True)

            synth_keys = {
                'rtx-5080-pearl-pouw-gddr7-price-surge-20261027',
                'bank-etf-512800-macro-liquidity-independent-forecast-20261027',
                'bank-etf-512800-' + 'zhanguo-skill-independent-forecast-20261027',
            }
            offline_preds = []
            for p in local_predictions:
                if remote_preds and str((p.get('payload') or {}).get('graph_key') or '') in synth_keys:
                    continue
                pid = int(p.get('id') or 0)
                ihash = str(p.get('input_hash') or '')
                topic = str(p.get('topic') or '')
                if (ihash and (topic, ihash) in seen_pred_keys) or (pid and pid in seen_pred_ids):
                    continue
                offline_preds.append(p)
            offline_preds.sort(key=lambda x: (str(x.get('issued_at') or ''), int(x.get('id') or 0)), reverse=True)
            predictions = (remote_preds + offline_preds)[:60]
        except Exception:
            pass
        return dict(
            runs=runs,
            predictions=predictions,
            settings=sync.settings(),
            service_running=True,
            operator='research.event_prediction_pipeline',
            execution_mode='backend_operator',
            topics=terms(),
            last_service_error=None,
            collection_sources=_selected_news(),
            api_policy=_pipeline_api_policy(),
        )

    return dict(runs=runs,predictions=predictions,settings=sync.settings(),service_running=service.is_alive(),topics=terms(),
                last_service_error=service.last_error,collection_sources=_selected_news(),api_policy=_pipeline_api_policy())


def _pipeline_api_policy():
    from .event_forecast_cache import EVENT_FORECAST_API_POLICY
    return EVENT_FORECAST_API_POLICY


def _selected_news():
    from .source_watchlist import selected_keys, CATALOG
    return sorted(k for k in selected_keys() if CATALOG.get(k,{}).get('kind')=='新闻' and not CATALOG[k].get('blocked'))


class EventService(threading.Thread):
    def __init__(self):
        super().__init__(name='event-pipeline',daemon=True);self.stop_event=threading.Event();self.wake=threading.Event();self.due=None;self.evaluation_due=0;self.last_error=None
    def stop(self):self.stop_event.set();self.wake.set()
    def execute(self,row):
        from .data_sources.process_pool import WorkerPool
        with closing(connect()) as db,db:db.execute("UPDATE event_pipeline_runs SET status='RUNNING' WHERE id=?",(row['id'],))
        results=[]
        if row['kind']=='network':
            pool=WorkerPool(DATA_LAKE,ROOT,sync.settings()['download_workers'])
            # One shared public page per portal; no 15 identical failing search calls.
            commands=_selected_news()
            try:
                while commands or pool.pending:
                    if self.stop_event.is_set() or not sync.settings()['network_enabled']:
                        results.extend(pool.close());raise ValueError('NETWORK_DISABLED_OR_STOPPED')
                    pool.resize(sync.settings()['download_workers'])
                    while commands and pool.available:
                        key=commands.pop(0)
                        pool.submit(key,dict(type='source_documents',source_key=key),timeout=40)
                    results.extend(pool.collect());self.stop_event.wait(.1)
            finally:pool.close()
        report=rebuild();report['collections']=[{'source':r['key'],**r['result']} for r in results]
        if any(r['result']['status']!='SUCCESS' for r in results):report['status']='PARTIAL'
        with closing(connect()) as db,db:
            db.execute('UPDATE event_pipeline_runs SET status=?,finished_at=?,result_json=? WHERE id=?',
                       (report['status'],sync.now(),sync.dumps(report),row['id']))
    def run(self):
        with closing(connect()) as db,db:
            db.execute("UPDATE event_pipeline_runs SET status='INTERRUPTED',finished_at=? WHERE status IN ('QUEUED','RUNNING')",(sync.now(),))
        while not self.stop_event.is_set():
            if data_backend_client.enabled() or on_demand_remote.is_live_remote_enabled():
                self.due = None
                self.wake.wait(2)
                self.wake.clear()
                continue
            try:
                config=sync.settings()
                if time.monotonic()>=self.evaluation_due:
                    evaluate_due();self.evaluation_due=time.monotonic()+60
                if config['news_enabled'] and config['network_enabled']:
                    if self.due is None:self.due=time.monotonic()+config['news_poll_seconds']
                    if time.monotonic()>=self.due:
                        enqueue();self.due=time.monotonic()+config['news_poll_seconds']
                else:self.due=None
                with closing(connect()) as db:row=db.execute("SELECT * FROM event_pipeline_runs WHERE status='QUEUED' ORDER BY created_at LIMIT 1").fetchone()
                if row:
                    try:self.execute(dict(row))
                    except Exception as exc:
                        with closing(connect()) as db,db:db.execute("UPDATE event_pipeline_runs SET status='FAILED',finished_at=?,result_json=? WHERE id=?",
                            (sync.now(),sync.dumps({'error':type(exc).__name__,'note':'无自动重试；详情保留在已完成采集的原始存档'}),row['id']))
                self.last_error=None
            except Exception as exc:self.last_error={'type':type(exc).__name__,'at':sync.now(),'note':'事件协调器异常；未触发额外联网，稍后继续本地调度'}
            self.wake.wait(1);self.wake.clear()


service=EventService()
