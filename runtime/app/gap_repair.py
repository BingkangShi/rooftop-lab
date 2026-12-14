"""Plan exact missing windows; execute only after a user presses repair."""
from contextlib import closing
from datetime import date,timedelta
import json
import uuid
from . import data_sync as sync
from .coverage_calendar import ranges


def plan(audit, symbols=None):
    pool={r['symbol']:r for r in sync.universe()};tasks=[]
    if symbols is not None and (not isinstance(symbols,list) or not symbols or not set(symbols)<=set(pool)):
        raise ValueError('请选择仍在研究池内的标的')
    for row in audit['items']:
        if symbols is not None and row['symbol'] not in symbols:continue
        item=pool.get(row['symbol'])
        if not item:continue
        daily=row['daily_gap_ranges'] if row['daily_calendar_checked'] else []
        wanted=[('daily',g) for g in daily]
        for p in row['periods']:
            # 120m is derived from stored 60m; never request a non-native period.
            wanted.extend(('minute_'+str(60 if p['minutes']==120 else p['minutes']),g) for g in ranges(p.get('missing_dates',[])))
        for dataset,g in wanted:
            start=date.fromisoformat(g['start']);end=date.fromisoformat(g['end'])
            while start<=end:
                stop=min(end,start+timedelta(days=30 if dataset=='minute_1' else 179))
                if item['provider'] in ('treasury','ths_index'):stop=min(stop,date(start.year,12,31))
                tasks.append(dict(dataset=dataset,provider=item['provider'],start=str(start),end=str(stop),instruments=[item]))
                if dataset=='daily' and item['provider']=='emquant':
                    tasks.append(dict(dataset='rules',start=str(start),end=str(stop),instruments=[item]))
                start=stop+timedelta(days=1)
        if daily and item['provider']=='emquant' and item['asset_type'] in ('EQUITY','ETF'):
            tasks.append(dict(dataset='qfq',start=max(audit['target_start'],row.get('listing_date') or audit['target_start']),end=audit['target_end'],instruments=[item]))
    # Repeated 120m/60m repair requests share exactly one native download.
    unique={sync.dumps(t):t for t in tasks}
    grouped={};ordinary=[]
    for task in unique.values():
        provider=task.get('provider')
        if provider in ('yahoo_chart','em_global_index'):
            # These daily endpoints accept the whole three-year window. A
            # missing week must not cause a separate request for every Friday.
            key=(provider,task['instruments'][0]['symbol'])
            group=grouped.setdefault(key,dict(task))
            group['start']=min(group['start'],task['start']);group['end']=max(group['end'],task['end'])
            continue
        if provider not in ('treasury','chinabond','ths_index'):ordinary.append(task);continue
        key=((provider,task['instruments'][0]['symbol'],task['start'][:4]) if provider=='ths_index' else
             (provider,task['start'][:4]) if provider=='treasury' else (provider,task['start'],task['end']))
        group=grouped.setdefault(key,{**task,'instruments':[]})
        group['start']=min(group['start'],task['start']);group['end']=max(group['end'],task['end'])
        existing={i['symbol'] for i in group['instruments']}
        group['instruments'].extend(i for i in task['instruments'] if i['symbol'] not in existing)
    return ordinary+list(grouped.values())


def enqueue(symbols=None,region='domestic'):
    from .data_backend_client import read_only
    if read_only():
        raise ValueError('应用端处于只读模式；行情缺口补齐已移至独立数据后端')
    from .data_sources.access import select,validate_region
    validate_region(region)
    if not sync.settings()['network_enabled']:raise ValueError('行情联网关闭；请先在设置中开启行情联网，再点击补齐')
    from .coverage_audit import audit
    pool=sync.universe()
    if symbols is not None and (not isinstance(symbols,list) or not symbols or not set(symbols)<={r['symbol'] for r in pool}):
        raise ValueError('请选择仍在研究池内的标的')
    chosen=[r['symbol'] for r in select(pool,region) if symbols is None or r['symbol'] in symbols]
    if not chosen:return dict(status='NO_GAPS',tasks=0,network_region=region)
    specs=plan(audit(symbols=chosen),chosen)
    if not specs:return dict(status='NO_GAPS',tasks=0)
    with closing(sync.connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        running=db.execute("SELECT id FROM market_sync_jobs WHERE status IN ('QUEUED','PLANNING','RUNNING')").fetchone()
        if running:return dict(id=running[0],already_running=True)
        key=uuid.uuid4().hex
        db.execute('INSERT INTO market_sync_jobs(id,scope,datasets_json,status,created_at,network_region) VALUES(?,?,?,\'QUEUED\',?,?)',(key,'gap_repair',json.dumps(sorted({t['dataset'] for t in specs})),sync.now(),region))
        db.executemany('INSERT INTO market_sync_tasks(job_id,spec_json) VALUES(?,?)',[(key,sync.dumps(t)) for t in specs])
    sync.service.wake.set();return dict(id=key,status='QUEUED',tasks=len(specs))


def refresh_read_cache():
    from .remote_market import refresh_market_cache
    return refresh_market_cache()

