"""Explicit, restart-readable source probes; never alter polling or subscriptions."""
from datetime import datetime, timezone
import json
import multiprocessing as mp
import threading
import time
import uuid

from .db import DATA_LAKE
from scripts.measure_source_latency import cases, summarize, worker

_lock=threading.Lock()
_thread=None
FILE=DATA_LAKE/'research'/'latency'/'latest-ui.json'
MAPPING={
    'emquant':'sdk_current', 'tencent':'tencent_quote', 'eastmoney':'eastmoney_quote',
    'akshare':'akshare_daily', 'baostock':'baostock_daily', 'cnindex_components':'cnindex_components',
    'pool_csindex':'csindex', 'pool_em_index':'em_index', 'pool_sina_hk':'sina_hk',
    'pool_sina_us':'sina_us', 'pool_ths_index':'ths_index', 'pool_coinbase':'coinbase',
    'pool_yahoo_chart':'yahoo_chart', 'pool_chinabond':'chinabond',
    'pool_cnn_fgi':'cnn', 'us_treasury_public_xml':'treasury',
}


def stamp():return datetime.now(timezone.utc).isoformat()


def save(value):
    FILE.parent.mkdir(parents=True,exist_ok=True)
    temporary=FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    temporary.replace(FILE)


def status():
    try:result=json.loads(FILE.read_text(encoding='utf-8'))
    except (FileNotFoundError,json.JSONDecodeError):return dict(status='IDLE',results=[])
    if result['status']=='RUNNING' and not (_thread and _thread.is_alive()):
        result['status']='INTERRUPTED'
    return result


def plan(catalog, region='all'):
    from .source_watchlist import CATALOG
    from .source_taxonomy import source_region, RETIRED_CODES
    from .data_sources.access import validate_region
    validate_region(region)
    known={c['key']:c for c in cases()}
    output=[]
    for row in catalog:
        if row.get('archived'):continue
        code=row['code']
        location=row.get('region') or source_region(code)
        if code in RETIRED_CODES or region not in ('all',location):continue
        item=dict(key=code,name=row['name'],category=row['category'],region=location,mode='数据接口')
        if code in MAPPING:
            item.update(known[MAPPING[code]],key=code)
        elif code=='sina_overview':item['kind']='overview'
        elif code=='eastmoney_news':item.update(kind='news',provider='eastmoney_roll')
        elif code in CATALOG and not CATALOG[code].get('blocked'):
            item.update(kind='source_documents',source_key=code)
        elif code in ('qmt','futu','bilibili','x_official','sec_edgar'):
            item.update(kind='skip',reason=row.get('blocked') or '未配置本地终端连接')
        elif str(row.get('url','')).startswith('https://'):
            item.update(kind='homepage',url=row['url'],mode='官网 HTTP（无专用 API 探针）')
        else:item.update(kind='skip',reason='无可测试的网络接口')
        output.append(item)
    return output


def run(entries,workers,region='all',previous=None):
    retained={r['code']:r for r in (previous or {}).get('results',[])}
    report=dict(id=uuid.uuid4().hex,status='RUNNING',started_at=stamp(),total=len(entries),completed=0,
                samples_per_source=3,workers=workers,region=region,results=list(retained.values()),
                tested_codes=[],metric='请求到完整响应；多次请求取中位数，不是行情时间差')
    folder=FILE.parent/report['id'];folder.mkdir(parents=True)
    context=mp.get_context('spawn');waiting=list(entries);active=[]
    def record(case,samples,reason=None):
        summary=summarize(samples)
        state='SKIPPED' if reason else ('SUCCESS' if summary['success']==3 else 'PARTIAL' if summary['success'] else 'UNMEASURED' if any(s['status']=='SUCCESS' for s in samples) else 'FAILED')
        if state=='UNMEASURED':reason='接口执行成功，但未捕获网络调用耗时'
        retained[case['key']]=dict(code=case['key'],name=case['name'],mode=case['mode'],status=state,
            region=case.get('region',region),reason=reason,checked_at=stamp(),observations=samples,**summary)
        report['tested_codes'].append(case['key'])
        report['results']=list(retained.values())
        report['completed']=len(report['tested_codes']);save(report)
    try:
        save(report)
        while waiting or active:
            while waiting and len(active)<workers:
                case=waiting.pop(0)
                if case['kind']=='skip':record(case,[],case['reason']);continue
                target=folder/(case['key']+'.json')
                process=context.Process(target=worker,args=(case,3,str(target)))
                process.start();active.append((process,time.monotonic(),case,target))
            for process,began,case,target in list(active):
                expired=time.monotonic()-began>100
                if process.is_alive() and not expired:continue
                if expired:process.terminate()
                process.join(3)
                if process.is_alive():process.kill();process.join(3)
                try:value=json.loads(target.read_text(encoding='utf-8'));samples=value['samples']
                except (FileNotFoundError,json.JSONDecodeError):samples=[]
                if expired or process.exitcode:samples.append(dict(status='TIMEOUT' if expired else 'FAILED',error='PROCESS_TIMEOUT' if expired else 'WORKER_EXIT'))
                record(case,samples)
                active.remove((process,began,case,target))
            time.sleep(.15)
        report['status']='COMPLETED'
    except Exception as exc:
        report.update(status='FAILED',error=type(exc).__name__)
    finally:
        for process,*_ in active:
            if process.is_alive():process.terminate()
            process.join(3)
        report['finished_at']=stamp();save(report)


def start(region='domestic'):
    global _thread
    from .data_sync import settings
    from .source_watchlist import payload
    if region not in ('domestic','overseas'):
        raise ValueError('请选择境内或境外数据延迟检测')
    config=settings()
    if not config['network_enabled']:raise ValueError('联网已关闭，请在设置中开启后测试')
    with _lock:
        if _thread and _thread.is_alive():return status()
        previous=status()
        entries=plan(payload()['catalog'],region)
        _thread=threading.Thread(target=run,args=(entries,config['download_workers'],region,previous),daemon=True,name='source-latency')
        _thread.start()
    return dict(status='RUNNING',region=region,total=len(entries),completed=0,tested_codes=[],results=previous.get('results',[]))
