"""User-controlled, persistent market-data queue. No network on import/startup.

The HTTP server owns one coordinator. SDK calls run in killable child processes;
only watchlisted instruments may enter the live lane. Missing data is reported,
not filled. This module never trains strategies or requests reports/models.
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

from .db import DATA_LAKE, ROOT, connect
from .data_requirements import start_date, requirements, clip_minute_spec
from .data_sources.access import region_for, select as select_region, validate_region

TZ = timezone(timedelta(hours=8))
KINDS = ('EQUITY', 'ETF', 'INDEX', 'BOND', 'FUTURE', 'FUND', 'CRYPTO', 'YIELD', 'SENTIMENT')
MINUTE_DATASETS = tuple('minute_'+str(n) for n in (1,5,15,30,60))
DATASETS = ('daily', 'valuation', 'rules', 'qfq', *MINUTE_DATASETS)
DEFAULTS = {'network_enabled': False, 'realtime_enabled': False,
            'nightly_enabled': False, 'nightly_region':'domestic', 'poll_seconds': 2,
            'minute_poll_seconds': 30, 'daily_poll_seconds': 300,
            'download_workers':20, 'realtime_workers':20,
            'news_enabled':False, 'news_poll_seconds':300}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS market_sync_settings(id INTEGER PRIMARY KEY CHECK(id=1), value_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_sync_migrations(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_watchlist(symbol TEXT PRIMARY KEY, local_symbol TEXT NOT NULL,
 name TEXT NOT NULL, asset_type TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_sync_jobs(id TEXT PRIMARY KEY, trigger_key TEXT UNIQUE,
 scope TEXT NOT NULL, datasets_json TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
 started_at TEXT, finished_at TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
 error TEXT, backup_path TEXT, network_region TEXT NOT NULL DEFAULT 'all');
CREATE TABLE IF NOT EXISTS market_sync_tasks(id INTEGER PRIMARY KEY, job_id TEXT NOT NULL,
 spec_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'QUEUED', started_at TEXT,
 finished_at TEXT, elapsed_seconds REAL, row_count INTEGER NOT NULL DEFAULT 0,
 result_json TEXT, error TEXT, FOREIGN KEY(job_id) REFERENCES market_sync_jobs(id));
CREATE INDEX IF NOT EXISTS idx_market_sync_tasks ON market_sync_tasks(job_id,status,id);
CREATE TABLE IF NOT EXISTS market_sync_quality_reviews(task_id INTEGER PRIMARY KEY,checked_at TEXT NOT NULL,value_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_sync_cursors(symbol TEXT NOT NULL,dataset TEXT NOT NULL,
 through_date TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(symbol,dataset));
'''


def now():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, default=str)


def setup():
    # Back up an existing installation before adding our tables; no data fetch.
    with closing(connect()) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='research_pool_meta'").fetchone()
        job_columns={r[1] for r in db.execute('PRAGMA table_info(market_sync_jobs)')}
        migrate_region=bool(job_columns) and 'network_region' not in job_columns
    if not exists or migrate_region:
        from scripts.collect_subjective_stock_daily import backup
        backup(DATA_LAKE)
    with closing(connect()) as db, db:
        db.executescript(SCHEMA)
        if migrate_region:db.execute("ALTER TABLE market_sync_jobs ADD COLUMN network_region TEXT NOT NULL DEFAULT 'all'")
        db.execute('INSERT OR IGNORE INTO market_sync_settings VALUES(1,?)', (dumps(DEFAULTS),))
        if not db.execute("SELECT 1 FROM market_sync_migrations WHERE name='minute_poll_default_30s_v1'").fetchone():
            s_row = db.execute('SELECT value_json FROM market_sync_settings WHERE id=1').fetchone()
            if s_row and s_row[0]:
                try:
                    stored = json.loads(s_row[0])
                except ValueError:
                    stored = {}
                if isinstance(stored, dict) and stored.get('minute_poll_seconds') == 60:
                    migrated = {k: stored.get(k, v) for k, v in DEFAULTS.items()}
                    migrated['minute_poll_seconds'] = 30
                    db.execute('UPDATE market_sync_settings SET value_json=? WHERE id=1', (dumps(migrated),))
            db.execute(
                "INSERT INTO market_sync_migrations(name, applied_at) VALUES('minute_poll_default_30s_v1', ?)",
                (now(),),
            )
        from .research_pool import ensure
        ensure(db)


def settings():
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='market_sync_settings'").fetchone():
            return dict(DEFAULTS)
        return {**DEFAULTS, **json.loads(db.execute('SELECT value_json FROM market_sync_settings WHERE id=1').fetchone()[0])}


def save_settings(values):
    if not isinstance(values, dict) or set(values) - set(DEFAULTS):
        raise ValueError('未知同步设置')
    for key, value in values.items():
        if key == 'nightly_region':
            validate_region(value)
        elif key == 'news_poll_seconds':
            if type(value) is not int or not 60<=value<=86400:raise ValueError('资讯与事件轮询间隔须为60–86400秒')
        elif key == 'minute_poll_seconds':
            if type(value) is not int or not 15<=value<=3600:raise ValueError('分钟K线轮询间隔须为15–3600秒')
        elif key == 'daily_poll_seconds':
            if type(value) is not int or not 60<=value<=86400:raise ValueError('日频与估值轮询间隔须为60–86400秒')
        elif key == 'poll_seconds':
            if type(value) is not int or not 2 <= value <= 300:
                raise ValueError('实时行情轮询间隔应为2–300秒')
        elif key in ('download_workers','realtime_workers'):
            if type(value) is not int or not 1<=value<=64:
                raise ValueError('并行进程数必须为1–64的整数')
        elif type(value) is not bool:
            raise ValueError('同步开关必须为布尔值')
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        result = {**DEFAULTS, **json.loads(db.execute('SELECT value_json FROM market_sync_settings WHERE id=1').fetchone()[0]), **values}
        if not result['network_enabled']:
            result.update(realtime_enabled=False, nightly_enabled=False)
            db.execute("UPDATE market_sync_jobs SET cancel_requested=1 WHERE status IN ('QUEUED','PLANNING','RUNNING')")
        db.execute('UPDATE market_sync_settings SET value_json=? WHERE id=1', (dumps(result),))
    service.wake.set()
    return result


def identity(value, kind='EQUITY'):
    """Keep futures/OTC funds exchange-qualified; never confuse 000001 stock/index."""
    value = str(value).strip().upper()
    if kind not in KINDS:
        raise ValueError('请选择明确的资产类型')
    from .research_pool import registered_items
    reference=next((r for r in registered_items() if r['symbol']==value or value in r.get('aliases',[])),None)
    if reference:
        if reference['asset_type']!=kind:raise ValueError('代码与资产类型不匹配')
        return reference['symbol'],reference['local_symbol']
    if kind == 'FUND':
        if re.fullmatch(r'(?:FUND\.)?\d{6}', value):
            return 'FUND.' + value[-6:], 'FUND.' + value[-6:]
        raise ValueError('场外基金需要六位基金代码；只更新净值')
    if re.fullmatch(r'(SHFE|DCE|CZCE|CFFEX|INE|GFEX)\.[A-Z0-9]{1,16}', value):
        if kind != 'FUTURE':
            raise ValueError('期货代码须选择期货类型')
        return value, value
    if kind == 'FUTURE':
        raise ValueError('期货请填写终端的完整代码，例如 SHFE.RB2610')
    m_us = re.fullmatch(r'US\.([A-Z][A-Z0-9.-]{0,9})', value)
    if m_us:
        if kind not in ('EQUITY', 'ETF'):
            raise ValueError('美股代码须选择股票或 ETF 类型')
        us_sym = 'US.' + m_us.group(1)
        return us_sym, us_sym
    if kind in ('EQUITY', 'ETF') and re.fullmatch(r'[A-Z]{1,6}', value):
        us_sym = 'US.' + value
        return us_sym, us_sym
    m = re.fullmatch(r'(SHSE|SZSE|BJSE)\.(\d{6})', value)
    if m:
        exchange, code = m.groups()
    else:
        m = re.fullmatch(r'(\d{6})\.(SH|SZ|BJ)', value)
        if m:
            code, exchange = m.groups(); exchange = {'SH': 'SHSE', 'SZ': 'SZSE', 'BJ': 'BJSE'}[exchange]
        elif re.fullmatch(r'\d{6}', value):
            if kind in ('INDEX', 'BOND'):
                raise ValueError('指数或债券请填写完整代码，例如 SHSE.000001')
            code = value
            exchange = 'SHSE' if code.startswith(('5','6','9')) else ('BJSE' if code.startswith(('4','8')) else 'SZSE')
        else:
            raise ValueError('证券代码格式无效')
    local = code
    if (exchange == 'SHSE' and code.startswith('000')) or (exchange == 'SZSE' and code.startswith('399')):
        local = code + ('.SH' if exchange == 'SHSE' else '.SZ')
    if kind == 'BOND':
        local = exchange + '.' + code
    return exchange + '.' + code, local


def watchlist():
    pool = {r['symbol']: r for r in universe()}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='market_watchlist'").fetchone():
            return []
        return [{**dict(r), **pool[r['symbol']]} for r in db.execute('SELECT * FROM market_watchlist ORDER BY created_at,symbol') if r['symbol'] in pool]


def change_watchlist(payload):
    action = payload.get('action', 'add')
    if action not in ('add','remove'):
        raise ValueError('未知自选操作')
    with closing(connect()) as db, db:
        if action == 'remove':
            db.execute('DELETE FROM market_watchlist WHERE symbol=?', (str(payload.get('symbol','')),))
        else:
            kind = payload.get('asset_type', 'EQUITY')
            symbol, local = identity(payload.get('symbol',''), kind)
            if symbol not in {r['symbol'] for r in universe()}:
                raise ValueError('请先将标的加入研究池，再加入自选')
            if db.execute('SELECT count(*) FROM market_watchlist').fetchone()[0] >= 200 and not db.execute('SELECT 1 FROM market_watchlist WHERE symbol=?',(symbol,)).fetchone():
                raise ValueError('自选上限200个；请移除部分自选以控制流量')
            name = str(payload.get('name') or local).strip()[:100]
            registered=db.execute('SELECT asset_type FROM assets WHERE symbol=?',(local,)).fetchone()
            if registered and registered[0]!=kind:raise ValueError('类型与本地已登记标的不一致，请使用正确类型')
            from .research_pool import register_asset
            register_asset(db,next(r for r in universe() if r['symbol']==symbol))
            db.execute('INSERT INTO market_watchlist VALUES(?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET name=excluded.name,asset_type=excluded.asset_type',
                       (symbol,local,name,kind,now()))
    service.wake.set()
    return watchlist()


def universe():
    """Only explicit membership is eligible; an empty pool stays empty."""
    from .db import connect as _default_connect
    if connect is _default_connect:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled():
            on_demand_remote.ensure_market_basics_hydrated()
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='research_pool'").fetchone():
            return []
        return [json.loads(r[0]) for r in db.execute('SELECT item_json FROM research_pool ORDER BY rowid')]


def catalogue():
    """Historical catalogue is lookup-only; it never expands the update pool."""
    output = {}
    with closing(connect()) as db:
        for r in db.execute("SELECT symbol,name,asset_type FROM assets WHERE market='CN'"):
            kind = r['asset_type']
            if kind not in KINDS: continue
            try: symbol, local = identity(r['symbol'], kind)
            except ValueError: continue
            output[symbol] = dict(symbol=symbol,local_symbol=local,name=r['name'],asset_type=kind)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'market_security_snapshots' in tables:
            # Include old/delisted members rather than just current survivors.
            for r in db.execute('SELECT symbol,asset_class,name FROM market_security_snapshots GROUP BY symbol,asset_class'):
                kind = 'EQUITY' if r['asset_class']=='A_SHARE' else 'ETF'
                symbol, local = identity(r['symbol'], kind)
                output.setdefault(symbol,dict(symbol=symbol,local_symbol=local,name=r['name'] or symbol,asset_type=kind))
    return sorted(output.values(), key=lambda x: x['symbol'])


def create_job(scope='watchlist', datasets=None, *, trigger_key=None, region='domestic'):
    from .data_backend_client import read_only, BackendError
    if read_only():
        raise BackendError('数据更新请在数据后端操作', 'BACKEND_READ_ONLY')
    validate_region(region)
    if not settings()['network_enabled']:
        raise ValueError('请先在设置中开启“允许行情联网”')
    if scope not in ('watchlist','all','all_history','sources'): raise ValueError('更新范围无效')
    datasets = DATASETS if datasets is None else datasets
    if not isinstance(datasets,(list,tuple)) or not datasets or set(datasets)-set(DATASETS):
        raise ValueError('更新数据类型无效')
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute("SELECT id FROM market_sync_jobs WHERE status IN ('QUEUED','PLANNING','RUNNING')").fetchone()
        if previous: return {'id':previous[0], 'already_running':True}
        if trigger_key and db.execute('SELECT 1 FROM market_sync_jobs WHERE trigger_key=?',(trigger_key,)).fetchone():
            return {'already_scheduled':True}
        identifier=uuid.uuid4().hex
        db.execute('INSERT INTO market_sync_jobs(id,trigger_key,scope,datasets_json,status,created_at,network_region) VALUES(?,?,?,?,?,?,?)',
                   (identifier,trigger_key,scope,dumps(list(dict.fromkeys(datasets))),'QUEUED',now(),region))
    service.wake.set()
    return {'id':identifier, 'status':'QUEUED','network_region':region}


def cancel_job(identifier):
    with closing(connect()) as db, db:
        db.execute("UPDATE market_sync_jobs SET cancel_requested=1 WHERE id=? AND status IN ('QUEUED','PLANNING','RUNNING')",(identifier,))
    from . import remote_market
    from .data_backend_client import read_only
    if remote_market.enabled() and not read_only():
        remote_market.cancel_batch(identifier)
    service.wake.set()
    return {'cancel_requested':True}


def retry_job(identifier,region=None):
    from .data_backend_client import read_only, BackendError
    if read_only():
        raise BackendError('数据更新请在数据后端操作', 'BACKEND_READ_ONLY')
    if region is not None:validate_region(region)
    """Explicit retry, retaining the original evidence and excluding removed members."""
    if not settings()['network_enabled']:raise ValueError('请先在设置中开启“允许行情联网”')
    members={r['symbol']:r for r in universe()}
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        active=db.execute("SELECT id FROM market_sync_jobs WHERE status IN ('QUEUED','PLANNING','RUNNING')").fetchone()
        if active:return {'id':active[0],'already_running':True}
        old=db.execute('SELECT * FROM market_sync_jobs WHERE id=?',(identifier,)).fetchone()
        if not old:raise ValueError('原更新任务不存在')
        region=region or old['network_region']
        specs=[]
        for row in task_details(db,identifier):
            if not row['retry_recommended']:continue
            if row['spec'].get('dataset') == 'source_documents':
                from .source_watchlist import selected_keys, CATALOG
                key = row['spec'].get('source_key')
                if key in selected_keys(db) and region in ('all', CATALOG.get(key, {}).get('region')):
                    specs.append(row['spec'])
                continue
            spec=clip_minute_spec(row['spec'])
            if spec is None:continue
            spec['instruments']=[members[r['symbol']] for r in spec['instruments'] if r['symbol'] in members]
            spec['instruments']=select_region(spec['instruments'],region)
            if spec['instruments']:specs.append(spec)
        if not specs:raise ValueError('没有当前目标窗口内可重试的问题任务；分钟仅近180自然日，更早存档保留')
        key=uuid.uuid4().hex
        db.execute('INSERT INTO market_sync_jobs(id,scope,datasets_json,status,created_at,network_region) VALUES(?,?,?,?,?,?)',
                   (key,old['scope'],old['datasets_json'],'QUEUED',now(),region))
        db.executemany('INSERT INTO market_sync_tasks(job_id,spec_json) VALUES(?,?)',[(key,dumps(s)) for s in specs])
    service.wake.set()
    return {'id':key,'status':'QUEUED','retry_of':identifier,'tasks':len(specs),'network_region':region}


def task_details(db,identifier):
    from .listing_history import known_listings, prelisting_review
    listings=known_listings(db)
    reviews={r['task_id']:json.loads(r['value_json']) for r in db.execute('''SELECT q.* FROM market_sync_quality_reviews q
        JOIN market_sync_tasks t ON t.id=q.task_id WHERE t.job_id=?''',(identifier,))}
    output=[]
    for row in db.execute('SELECT * FROM market_sync_tasks WHERE job_id=? ORDER BY id',(identifier,)):
        item=dict(row);result=json.loads(item.pop('result_json') or '{}');spec=json.loads(item.pop('spec_json'))
        quality=prelisting_review(spec,result,item['status'],listings) or reviews.get(item['id']) or result.get('quality')
        original=item['status'];effective=quality['status'] if quality else original
        retry=effective in ('FAILED','EMPTY','INTERRUPTED','CANCELLED') or (effective=='PARTIAL' and (quality or result).get('retry_recommended',True))
        in_window=clip_minute_spec(spec) is not None
        retry=retry and in_window
        # Explicit manual retries remain possible after the terminal/network is
        # repaired. No task is retried automatically.
        output.append({**item,'status':effective,'original_status':original,'spec':spec,'result':result,
                       'quality':quality,'retry_recommended':retry,
                       'retry_note':'' if in_window else '旧分钟请求已超出当前180自然日目标；保留原失败记录，不再重试'})
    return output


def recheck_job(identifier, index_partials_only=False):
    """Offline re-evaluation of archived replies. Keep original task evidence intact."""
    from .minute_quality import check_rows
    with closing(connect()) as db:
        job=db.execute('SELECT status FROM market_sync_jobs WHERE id=?',(identifier,)).fetchone()
        if not job:raise ValueError('更新记录不存在')
        if job[0] in ('QUEUED','PLANNING','RUNNING'):raise ValueError('请等待当前更新完成再检查')
        tasks=task_details(db,identifier)
    checked=0
    for t in tasks:
        spec=t['spec'];path=Path(t['result'].get('raw_path') or '.')
        if index_partials_only:
            from .index_quantity import INDEXES
            if t['status']!='PARTIAL' or not any(i['symbol'] in INDEXES for i in spec['instruments']):continue
        if spec.get('dataset') not in MINUTE_DATASETS or not path.resolve().is_relative_to(DATA_LAKE.resolve()) or not path.is_file():continue
        payload=json.loads(path.read_text(encoding='utf-8'));records=payload.get('records')
        if not isinstance(records,list):continue
        item=spec['instruments'][0];rows=[]
        for r in records:
            if r.get('symbol')!=item['symbol']:raise ValueError('存档标的不匹配')
            rows.append({**r,'bar_time':datetime.fromisoformat(r['eob']).astimezone(TZ).isoformat()})
        with closing(connect()) as db,db:
            quality=check_rows(db,item,rows,int(spec['dataset'].split('_')[1]),spec['start'],spec['end'])
            db.execute('INSERT OR REPLACE INTO market_sync_quality_reviews VALUES(?,?,?)',(t['id'],now(),dumps(quality)))
        checked+=1
    return {'checked_tasks':checked,'network_requests':0,'job':job_status(identifier)}


def build_tasks(job, today=None):
    from .listing_history import known_listings
    from .index_quantity import INDEXES,SOURCE
    today = today or datetime.now(TZ).date()
    batch_end = today - timedelta(days=1)
    from .coverage_calendar import closed_end
    instant=datetime.now(timezone.utc)
    instruments = [] if job['scope']=='sources' else (watchlist() if job['scope']=='watchlist' else universe())
    instruments=select_region(instruments,job.get('network_region','all'))
    with closing(connect()) as db:
        listings=known_listings(db)
        cursors = {(r['symbol'],r['dataset']):r['through_date'] for r in db.execute('SELECT * FROM market_sync_cursors')}
        latest = {r[0]:r[1] for r in db.execute("SELECT asset_symbol,MAX(trade_date) FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id WHERE adjust_mode='none' AND s.code!='cnindex_components' GROUP BY asset_symbol")}
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for dataset,table in (('valuation','daily_fundamental_observations'),('rules','historical_execution_observations')):
            if table in tables:
                for r in db.execute('SELECT symbol,MAX(trade_date) FROM '+table+' GROUP BY symbol'):
                    cursors.setdefault((r[0],dataset),r[1])
    tasks=[]; grouped=defaultdict(list)
    for item in instruments:
        end=date.fromisoformat(closed_end(item,str(batch_end),instant))
        if item['symbol'] in INDEXES and 'daily' in json.loads(job['datasets_json']):
            # Small independent official daily reference. It must never advance
            # the EMQuant cursor or replace the archived vendor response.
            begin=start_date('daily',today)
            previous=cursors.get((item['symbol'],'daily_cnindex_components'))
            if previous and job['scope']!='all_history':begin=max(begin,min(date.fromisoformat(previous),end)-timedelta(days=7))
            tasks.append(dict(dataset='daily',provider=SOURCE,start=str(begin),end=str(end),instruments=[item]))
        for dataset in json.loads(job['datasets_json']):
            provider=item.get('provider','emquant')
            if provider!='emquant' and dataset!='daily':continue
            if dataset=='valuation' and item['asset_type']!='EQUITY': continue
            if dataset=='qfq' and item['asset_type'] not in ('EQUITY','ETF'): continue
            if dataset in MINUTE_DATASETS and item['asset_type'] not in ('EQUITY','ETF','INDEX'):continue
            floor=start_date(dataset,today)
            if item['symbol'] in listings:
                floor=max(floor,date.fromisoformat(listings[item['symbol']]['listed_date']))
            start=floor
            if dataset!='qfq' and job['scope']!='all_history':
                previous=cursors.get((item['symbol'],dataset)) or (latest.get(item['local_symbol']) if dataset=='daily' else None)
                if previous: start=max(floor,min(date.fromisoformat(previous),end)-timedelta(days=7))
            if start>end:continue
            if item['asset_type']=='FUND':
                if dataset=='daily':tasks.append({'dataset':dataset,'start':str(start),'end':str(end),'instruments':[item]})
                continue
            if provider!='emquant':
                # Curves share one response across tenors. Annual Treasury XML
                # is fetched once per year, not once per tenor or 180-day slice.
                if provider=='treasury':
                    for year in range(start.year,end.year+1):
                        a=max(start,date(year,1,1));b=min(end,date(year,12,31))
                        grouped[(str(a),str(b),provider)].append(item)
                elif provider=='chinabond':
                    while start<=end:
                        stop=min(end,start+timedelta(days=179))
                        grouped[(str(start),str(stop),provider)].append(item)
                        start=stop+timedelta(days=1)
                else:
                    while start<=end:
                        stop=min(end,start+timedelta(days=179)) if provider=='coinbase' else end
                        if provider=='ths_index':stop=min(end,date(start.year,12,31))
                        tasks.append({'dataset':'daily','provider':provider,'start':str(start),'end':str(stop),'instruments':[item]})
                        start=stop+timedelta(days=1)
                continue
            if dataset=='qfq':
                # One complete snapshot per security, comfortably below the
                # SDK 33,000-row cap; never splice adjustment anchors.
                tasks.append({'dataset':dataset,'start':str(start),'end':str(end),'instruments':[item]})
                continue
            if dataset in MINUTE_DATASETS:
                # Single security/window; <=7,440 rows for 1m, below the SDK cap.
                # Request native larger periods too: 1m permission/history may be shallower.
                span=30 if dataset=='minute_1' else 179
                while start<=end:
                    stop=min(end,start+timedelta(days=span))
                    tasks.append({'dataset':dataset,'start':str(start),'end':str(stop),'instruments':[item]})
                    start=stop+timedelta(days=1)
                continue
            while start<=end:
                stop=min(end,start+timedelta(days=179))
                spec={'dataset':dataset,'start':str(start),'end':str(stop),'instruments':[item]}
                if dataset=='daily' and item['asset_type']!='FUND': grouped[(str(start),str(stop),'emquant')].append(item)
                else: tasks.append(spec)
                start=stop+timedelta(days=1)
    for (start,stop,provider),items in grouped.items():
        for i in range(0,len(items),50):
            tasks.append({'dataset':'daily','provider':provider,'start':start,'end':stop,'instruments':items[i:i+50]})
    # Watchlist precedes other data; daily prices precede non-price observations.
    selected={r['symbol'] for r in watchlist()}
    tasks.sort(key=lambda t:(not any(x['symbol'] in selected for x in t['instruments']), t['dataset']!='daily',t['start']))
    if job['scope'] in ('all','all_history','sources'):
        from .source_watchlist import tasks as source_tasks
        tasks.extend(source_tasks(job.get('network_region','all')))
    return tasks


def job_status(identifier=None):
    with closing(connect()) as db:
        row=db.execute('SELECT * FROM market_sync_jobs WHERE id=?',(identifier,)).fetchone() if identifier else db.execute('SELECT * FROM market_sync_jobs ORDER BY created_at DESC LIMIT 1').fetchone()
        if not row: return None
        out=dict(row); out['datasets']=json.loads(out.pop('datasets_json'))
        details=task_details(db,out['id'])
        from collections import Counter
        counts=dict(Counter(t['status'] for t in details))
        out['original_counts']=dict(Counter(t['original_status'] for t in details))
        out['original_status']=out['status']
        if out['status'] in ('SUCCESS','PARTIAL'):out['status']='PARTIAL' if any(t['status'] not in ('SUCCESS','NOT_APPLICABLE') for t in details) else 'SUCCESS'
        total=sum(counts.values()); complete=total-counts.get('QUEUED',0)-counts.get('RUNNING',0)
        sample=db.execute("SELECT AVG(elapsed_seconds) FROM (SELECT elapsed_seconds FROM market_sync_tasks WHERE job_id=? AND elapsed_seconds IS NOT NULL ORDER BY id DESC LIMIT 30)",(out['id'],)).fetchone()[0]
        active=[json.loads(r[0]) for r in db.execute("SELECT spec_json FROM market_sync_tasks WHERE job_id=? AND status='RUNNING' ORDER BY id",(out['id'],))]
        workers=settings()['download_workers']
        errors=[t for t in details if t['status'] not in ('SUCCESS','NOT_APPLICABLE','QUEUED','RUNNING')]
        out['listing_exclusions']=[dict(dataset=t['spec'].get('dataset'),start=t['spec'].get('start'),
            end=t['spec'].get('end'),**entry) for t in details for entry in (t['quality'] or {}).get('listing_exclusions',[])]
        for item in errors:
            if item['quality']:item['quality']={**item['quality'],'days':item['quality']['days'][:10]}
        out['retryable_count']=sum(t['retry_recommended'] for t in details)
        out['sparse_task_count']=sum(bool(t['quality'] and t['quality'].get('sparse_sessions')) for t in details)
        out['quality_reviewed']=sum(bool(t['quality']) for t in details)
        out.update(counts=counts,total=total,completed=complete,progress_pct=round(100*complete/total,1) if total else 0,
                   eta_seconds=round((total-complete)*sample/max(1,min(workers,total-complete))) if sample is not None and out['status']=='RUNNING' else None,
                   worker_limit=workers,workers_running=counts.get('RUNNING',0),active_tasks=active,
                   eta_is_estimate=True,active=active[0] if active else None,issues=errors)
        batch_file = DATA_LAKE / 'cache' / 'market_sync' / ('backend-' + out['id'] + '.json')
        if batch_file.is_file():
            try:
                out['backend_batch_id'] = json.loads(batch_file.read_text(encoding='utf-8'))['backend_batch_id']
            except (OSError, ValueError, KeyError):
                pass
        return out


_STATUS_MEM: dict = {'sig': None, 'ts': 0.0, 'data': None}


def invalidate_status_cache() -> None:
    _STATUS_MEM['sig'] = None
    _STATUS_MEM['ts'] = 0.0
    _STATUS_MEM['data'] = None


def status(query=''):
    query_str = str(query).strip().lower()
    from .db import connect as _default_connect
    is_default = connect is _default_connect and not query_str
    status_sig = None
    if is_default:
        try:
            with closing(connect()) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                s_val = db.execute('SELECT value_json FROM market_sync_settings WHERE id=1').fetchone()[0] if 'market_sync_settings' in tables else ''
                w_sig = db.execute('SELECT COUNT(*), COALESCE(MAX(created_at), "") FROM market_watchlist').fetchone()[:2] if 'market_watchlist' in tables else (0, '')
                p_cnt = db.execute('SELECT COUNT(*) FROM research_pool').fetchone()[0] if 'research_pool' in tables else 0
                p_ver = db.execute('SELECT COALESCE(MAX(version), 0) FROM research_pool_meta').fetchone()[0] if 'research_pool_meta' in tables else 0
                p_sig = (p_cnt, p_ver)
                j_sig = db.execute('SELECT COUNT(*), COALESCE(MAX(created_at), ""), COALESCE(MAX(finished_at), "") FROM market_sync_jobs').fetchone()[:3] if 'market_sync_jobs' in tables else (0, '', '')
                status_sig = (str(DATA_LAKE), s_val, w_sig, p_sig, j_sig, service.is_alive())
            if _STATUS_MEM['data'] is not None and _STATUS_MEM['sig'] == status_sig and (time.monotonic() - float(_STATUS_MEM['ts'])) < 12.0:
                return {**_STATUS_MEM['data'], 'live': service.live_status}
        except Exception:
            status_sig = None
    items=universe(); query=query_str
    from .research_pool import coverage
    counts=coverage(items)
    items=[{**r,'coverage':counts[r['symbol']],'access_region':region_for(r)} for r in items]
    selected={r['symbol'] for r in watchlist()}
    filtered=[r for r in items if not query or query in (r['symbol']+' '+r['name']+' '+r['asset_type']+' '+r['group']).lower()]
    from collections import Counter
    with closing(connect()) as db:
        tables_now = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'market_sync_jobs' not in tables_now or 'market_sync_tasks' not in tables_now:
        setup()
    with closing(connect()) as db:
        history=[dict(r) for r in db.execute('''SELECT j.id,j.scope,j.status,j.created_at,j.network_region,count(t.id) total
            FROM market_sync_jobs j LEFT JOIN market_sync_tasks t ON t.job_id=j.id
            GROUP BY j.id ORDER BY j.created_at DESC LIMIT 20''')]
    from .data_backend_client import read_only
    out = {'sync_api_version':6,'backend_access':'read_only' if read_only() else 'local','reference_sources_version':1,'requirements':requirements(),'settings':settings(),
           'watchlist':[{**r,'access_region':region_for(r)} for r in watchlist()],'catalogue':filtered,
           'by_region':dict(Counter(r['access_region'] for r in items)),
           'pool':items,'by_type':dict(Counter(r['asset_type'] for r in items)),
           'by_group':dict(Counter(r['group'] for r in items)),
           'catalogue_count':len(items),'matches':len(filtered),'job':job_status(),
           'service_running':service.is_alive(),'live':service.live_status,
           'schedule':'Asia/Shanghai 02:00，每日最多一次；服务需运行，不补跑错过时段',
           'missing_data_policy':'缺值保留；空响应/无权限单列，不停止其他标的。',
           'orders_enabled':False,'capabilities':capabilities(),'job_history':history}
    if status_sig is not None:
        _STATUS_MEM['sig'] = status_sig
        _STATUS_MEM['ts'] = time.monotonic()
        _STATUS_MEM['data'] = out
    return out


def capabilities():
    path=DATA_LAKE/'research/distribution_access_check.json'
    if not path.is_file():return {'results':[],'orders_enabled':False}
    try:payload=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {'results':[],'orders_enabled':False}
    return {'checked_at':payload.get('checked_at'),'orders_enabled':False,
            'results':[{k:r.get(k) for k in ('method','checked_at','status','rows','error_code')} for r in payload.get('results',[])]}


def stop_owned(process):
    if process is None: return
    try:
        if process.poll() is not None: return
        from . import platform_adapter
        platform_adapter.terminate_owned_process(process)
        process.wait(timeout=10)
    except Exception:
        pass


class SyncService(threading.Thread):
    def __init__(self):
        super().__init__(name='market-sync',daemon=True)
        self.stop_event=threading.Event(); self.wake=threading.Event()
        from .data_sources.process_pool import WorkerPool
        self.batch=WorkerPool(DATA_LAKE,ROOT)
        self.realtime=WorkerPool(DATA_LAKE,ROOT)
        self.live_signature=None;self.live_status={'status':'OFF'}
        self.live_due={};self.live_results={};self.live_saved=None
        self.planner=None;self.plan_future=None;self.plan_job_id=None
        self.last_cache_sync=time.monotonic();self.last_quote_sync=0.0;self._cache_sync_busy=False

    def cancelled(self,job_id):
        with closing(connect()) as db:
            row=db.execute('SELECT cancel_requested FROM market_sync_jobs WHERE id=?',(job_id,)).fetchone()
        return self.stop_event.is_set() or bool(row and row[0]) or not settings()['network_enabled']

    def live_tick(self,config):
        from .data_backend_client import read_only
        from . import remote_market
        if read_only() and remote_market.enabled():
            self.realtime.close()
            if not (config['network_enabled'] and config['realtime_enabled']):
                self.live_status={'status':'OFF','worker_limit':config['realtime_workers'],'workers_running':0}
            return
        from .data_sources.sync_worker import save_result
        from . import market_sessions
        self.realtime.resize(config['realtime_workers'])
        live_enabled=config['network_enabled'] and config['realtime_enabled']
        signature=tuple(sorted(r['symbol'] for r in watchlist() if r.get('realtime'))) if live_enabled else ()
        signature_key=(live_enabled,signature)
        if self.live_signature!=signature_key:
            self.realtime.close();self.live_signature=signature_key
            self.live_due.clear();self.live_results.clear()
        if not live_enabled:
            self.realtime.close()
            self.live_status={'status':'OFF' if not config['network_enabled'] or not config['realtime_enabled'] else 'EMPTY_WATCHLIST',
                              'worker_limit':config['realtime_workers'],'workers_running':0};return
        for done in self.realtime.collect():
            self.live_results[done['key']]=dict(done['result'],completed_at=now())
        from .overview_market import CRYPTO, INSTRUMENTS
        instant=market_sessions.now()
        sessions={m:market_sessions.market_state(m,instant) for m in market_sessions.NAMES}
        jobs=[('overview:'+s,'crypto',[s]) for s,_,_,_ in CRYPTO]
        for group in ('CN','HK','US','CN_BOND','US_BOND'):
            if sessions[group]['poll']:
                jobs.append(('overview:'+group,'overview',[s for s,_,_,_ in INSTRUMENTS if market_sessions.market_for(s)==group]))
        moment=time.monotonic()
        for kind in ('quotes','minutes'):
            active=[s for s in signature if market_sessions.state_for(s,instant=instant,kind=kind)['poll']]
            for offset in range(0,len(active),10):
                symbols=list(active[offset:offset+10]);key=kind+':'+','.join(symbols)
                jobs.append((key,kind,symbols))
        active_keys={key for key,_,_ in jobs}
        # Closed requests cannot hold slots or be replayed at the next opening.
        self.realtime.cancel(self.realtime.pending-active_keys)
        self.live_results={k:v for k,v in self.live_results.items() if k in active_keys}
        self.live_due={k:v for k,v in self.live_due.items() if k in active_keys}
        # Oldest due request first: with one slot minutes cannot starve behind quotes.
        for key,kind,symbols in sorted(jobs,key=lambda x:(self.live_due.get(x[0],0),x[1]!='quotes')):
            if key in self.realtime.pending or moment<self.live_due.get(key,0):continue
            if not self.realtime.available:break
            command=(dict(type='overview_quotes',symbols=symbols) if kind=='overview' else
                     dict(type='overview_crypto',symbol=symbols[0]) if kind=='crypto' else
                     dict(type='live',kind=kind,symbols=symbols))
            if self.realtime.submit(key,command):
                self.live_due[key]=moment+((max(15, int(config.get('minute_poll_seconds', 30) or 30))) if kind=='minutes' else config['poll_seconds'])
        results=list(self.live_results.values())
        quote_results=[v for key,v in self.live_results.items() if key.startswith('quotes:')]
        healthy=len(results)==len(jobs) and all(r['status'] in ('SUCCESS','IDLE') for r in results)
        self.live_status={'status':('STARTING' if not results else (('IDLE' if any(r['status']=='IDLE' for r in results) else 'SUCCESS') if healthy else 'PARTIAL')),
            'updated_at':max((r['completed_at'] for r in results),default=None),
            'worker_limit':config['realtime_workers'],'workers_running':len(self.realtime.pending),
            'requested':sum(len(symbols) for _,kind,symbols in jobs if kind=='quotes'),
            'subscribed':len(signature),'received':sum(r.get('received',0) for r in quote_results),
            'sessions':sessions,
            'overview':{'requested':sum(len(symbols) for _,kind,symbols in jobs if kind=='overview'),
                        'received':sum(self.live_results.get(key,{}).get('received',0) for key,kind,_ in jobs if kind=='overview')},
            'overview_crypto':[self.live_results.get('overview:'+s,{'status':'STARTING','symbol':s,'received':0}) for s,_,_,_ in CRYPTO],
            'issues':[{'chunk':k,'status':v['status'],'error':v.get('error')} for k,v in self.live_results.items() if v['status'] not in ('SUCCESS','IDLE')],
            'idle_notes':[v['note'] for v in self.live_results.values() if v['status']=='IDLE' and v.get('note')],
            'note':'独立异步进程池；快照与分钟线分开，每批最多10个自选；不重复堆积同一请求'}
        # Polling is cheap; do not rewrite an identical status ten times/second.
        if self.live_status!=self.live_saved:
            save_result(DATA_LAKE/'cache/market_sync/live.json',self.live_status)
            self.live_saved=dict(self.live_status)

    def record_results(self,results):
        if not results:return
        with closing(connect()) as db,db:
            for done in results:
                result=done['result']
                if result.get('backend_job_status') in ('queued', 'running') or result.get('backend_result_pending'):
                    row=db.execute('SELECT started_at FROM market_sync_tasks WHERE id=?', (done['key'],)).fetchone()
                    started=datetime.fromisoformat(row['started_at']) if row and row['started_at'] else datetime.now(timezone.utc)
                    if (datetime.now(timezone.utc)-started).total_seconds()<1200:
                        db.execute("UPDATE market_sync_tasks SET status='QUEUED',result_json=?,error=NULL WHERE id=? AND status='RUNNING'",
                                   (dumps(result),done['key']))
                        continue
                    result={**result,'status':'FAILED','error':'等待数据后端任务超过20分钟；任务编号已保留，可重试继续读取'}
                db.execute('UPDATE market_sync_tasks SET status=?,finished_at=?,elapsed_seconds=?,row_count=?,result_json=?,error=? WHERE id=? AND status=\'RUNNING\'',
                    (result['status'],now(),done['elapsed_seconds'],result.get('rows',0),dumps(result),result.get('error'),done['key']))

    def execute(self,task,job_id):
        if self.cancelled(job_id) or not self.batch.available:return
        with closing(connect()) as db,db:
            claimed=db.execute("UPDATE market_sync_tasks SET status='RUNNING',started_at=COALESCE(started_at,?) WHERE id=? AND status='QUEUED'",(now(),task['id'])).rowcount
        if not claimed:return
        try:
            if not self.batch.submit(task['id'],{'type':'task','task_id':task['id']}):
                with closing(connect()) as db,db:
                    db.execute("UPDATE market_sync_tasks SET status='QUEUED' WHERE id=? AND status='RUNNING'",(task['id'],))
        except Exception as exc:
            self.record_results([{'key':task['id'],'elapsed_seconds':0,'result':{'status':'FAILED','error':'无法启动下载进程：'+type(exc).__name__}}])

    @staticmethod
    def prepare(job):
        from . import remote_market
        if remote_market.enabled() and job['scope'] != 'sources':
            with closing(connect()) as db:
                existing = [json.loads(row[0]) for row in db.execute('SELECT spec_json FROM market_sync_tasks WHERE job_id=? ORDER BY id', (job['id'],))]
            specs = existing or build_tasks(job)
            specs = remote_market.prepare_batch(job, specs, universe())
            with closing(connect()) as db:
                cancelled = db.execute('SELECT cancel_requested FROM market_sync_jobs WHERE id=?', (job['id'],)).fetchone()
            if cancelled and cancelled[0]:
                remote_market.cancel_batch(job['id'])
            if existing:
                with closing(connect()) as db, db:
                    rows = db.execute('SELECT id FROM market_sync_tasks WHERE job_id=? ORDER BY id', (job['id'],)).fetchall()
                    db.executemany('UPDATE market_sync_tasks SET spec_json=? WHERE id=?', [(dumps(spec), row[0]) for spec, row in zip(specs, rows)])
                return None, []
            return None, specs
        # Legacy installations keep the consistent backup before local ingestion.
        from scripts.collect_subjective_stock_daily import backup
        saved=backup(DATA_LAKE)
        with closing(connect()) as db:
            existing=db.execute('SELECT 1 FROM market_sync_tasks WHERE job_id=? LIMIT 1',(job['id'],)).fetchone()
        if existing:return saved,[] # explicit retry already owns its exact task list
        return saved,build_tasks(job)

    def tick(self,instant=None):
        config=settings(); self.live_tick(config)
        self.batch.resize(config['download_workers'])
        self.record_results(self.batch.collect())
        instant=instant or datetime.now(TZ)
        instant=instant.astimezone(TZ)
        from .data_backend_client import read_only
        from . import remote_market
        if read_only() and remote_market.enabled() and config['network_enabled']:
            mono=time.monotonic()
            quote_interval=max(5.0, float(config.get('poll_seconds', 5) or 5))
            if mono-self.last_quote_sync>=quote_interval:
                self.last_quote_sync=mono
                try:
                    q_res=remote_market.refresh_live_quotes()
                    if config.get('realtime_enabled'):
                        self.live_status={
                            'status':'SUCCESS' if q_res.get('quotes',0)>0 else 'IDLE',
                            'updated_at':q_res.get('updated_at') or now(),
                            'poll_seconds':int(quote_interval),
                            'worker_limit':config['realtime_workers'],
                            'workers_running':0,
                            'received':int(q_res.get('quotes') or 0),
                            'source':'data_backend',
                        }
                except Exception:
                    pass
            if mono-self.last_cache_sync>=300.0 and not getattr(self,'_cache_sync_busy',False):
                self.last_cache_sync=mono
                self._cache_sync_busy=True
                def _bg_quick_cache():
                    try:remote_market.refresh_market_cache(quick=True)
                    except Exception:pass
                    finally:self._cache_sync_busy=False
                threading.Thread(target=_bg_quick_cache,name='rooftop-quick-cache-sync',daemon=True).start()
        if not read_only() and config['network_enabled'] and config['nightly_enabled'] and instant.hour==2 and instant.minute==0:
            create_job('all',trigger_key='nightly-'+str(instant.date()),region=config['nightly_region'])
        with closing(connect()) as db:
            job=db.execute("SELECT * FROM market_sync_jobs WHERE status IN ('QUEUED','PLANNING','RUNNING') ORDER BY created_at LIMIT 1").fetchone()
        if not job:
            self.record_results(self.batch.close());return False
        job=dict(job)
        if self.cancelled(job['id']):
            self.record_results(self.batch.close())
            with closing(connect()) as db,db:
                db.execute("UPDATE market_sync_jobs SET status='CANCELLED',finished_at=? WHERE id=?",(now(),job['id']))
                db.execute("UPDATE market_sync_tasks SET status='CANCELLED' WHERE job_id=? AND status='QUEUED'",(job['id'],))
            return
        if job['status']=='QUEUED':
            if self.plan_future is not None and not self.plan_future.done():return True
            with closing(connect()) as db,db: db.execute("UPDATE market_sync_jobs SET status='PLANNING',started_at=? WHERE id=?",(now(),job['id']))
            if self.planner is None:self.planner=ThreadPoolExecutor(max_workers=1,thread_name_prefix='sync-local-plan')
            self.plan_job_id=job['id'];self.plan_future=self.planner.submit(self.prepare,job)
            return True
        if job['status']=='PLANNING':
            if self.plan_future is None or self.plan_job_id!=job['id']:raise RuntimeError('MISSING_PLAN')
            if not self.plan_future.done():return True
            saved,tasks=self.plan_future.result();self.plan_future=None
            with closing(connect()) as db,db:
                db.executemany('INSERT INTO market_sync_tasks(job_id,spec_json) VALUES(?,?)',[(job['id'],dumps(t)) for t in tasks])
                db.execute("UPDATE market_sync_jobs SET status='RUNNING',backup_path=? WHERE id=?",(saved,job['id']))
        with closing(connect()) as db:
            tasks=db.execute("SELECT * FROM market_sync_tasks WHERE job_id=? AND status='QUEUED' ORDER BY id LIMIT ?",(job['id'],self.batch.available)).fetchall()
        for task in tasks:self.execute(dict(task),job['id'])
        with closing(connect()) as db:
            remaining=db.execute("SELECT count(*) FROM market_sync_tasks WHERE job_id=? AND status IN ('QUEUED','RUNNING')",(job['id'],)).fetchone()[0]
        if not remaining:
            with closing(connect()) as db,db:
                bad=db.execute("SELECT count(*) FROM market_sync_tasks WHERE job_id=? AND status!='SUCCESS'",(job['id'],)).fetchone()[0]
                db.execute('UPDATE market_sync_jobs SET status=?,finished_at=? WHERE id=?',('PARTIAL' if bad else 'SUCCESS',now(),job['id']))
            # Parallel minute requests may finish before their official daily
            # reference. Re-evaluate only affected partial tasks, offline.
            recheck_job(job['id'],index_partials_only=True)
            return False
        return True

    def run(self):
        # Old jobs do not silently restart or replay after a process restart.
        try:
            with closing(connect()) as db,db:
                db.execute("UPDATE market_sync_tasks SET status='INTERRUPTED',error='服务已重启；手动重新更新' WHERE status='RUNNING'")
                db.execute("UPDATE market_sync_jobs SET status='INTERRUPTED',finished_at=? WHERE status IN ('QUEUED','PLANNING','RUNNING')",(now(),))
        except Exception:
            pass
        try:
            while not self.stop_event.is_set():
                busy = False
                try:
                    busy = bool(self.tick())
                except Exception as exc:
                    try:self.record_results(self.batch.close())
                    except Exception:pass
                    from .data_backend_client import BackendError
                    code = getattr(exc, 'sqlite_errorname', None)
                    message = ('应用缓存磁盘已满，更新未开始' if code == 'SQLITE_FULL' else
                               '应用缓存被占用，请稍后重试' if code in ('SQLITE_BUSY', 'SQLITE_LOCKED') else
                               str(exc) if isinstance(exc, BackendError) else
                               '同步协调器错误：' + type(exc).__name__)
                    try:
                        with closing(connect()) as db,db:
                            db.execute("UPDATE market_sync_jobs SET status='FAILED',finished_at=?,error=? WHERE status IN ('PLANNING','RUNNING')",(now(),message))
                    except Exception:
                        pass
                self.wake.wait(0.25 if busy else 2.0);self.wake.clear()
        finally:
            try:self.record_results(self.batch.close())
            except Exception:pass
            try:self.realtime.close()
            except Exception:pass
            if self.planner:self.planner.shutdown(wait=True,cancel_futures=True)

    def stop(self):
        self.stop_event.set();self.wake.set()


def refresh_read_cache():
    from . import data_backend_client
    from .remote_market import refresh_market_cache
    data_backend_client.reset()
    docs = data_backend_client.source_documents()
    market_cache = refresh_market_cache()
    return {
        'status': 'SYNCED',
        'mode': 'READ_ONLY_CACHE_SYNC',
        'documents_cached': len(docs) if docs is not None else 0,
        'market_cache': market_cache,
        'updated_at': now(),
    }


service=SyncService()

