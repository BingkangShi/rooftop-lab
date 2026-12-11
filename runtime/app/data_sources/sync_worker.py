"""Bounded read-only data worker; credentials stay outside the project.

No invocation is permitted without the user's persistent networking switch.
Raw serialized SDK responses are archived before validation/normalization.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import argparse
import json
import math
import os
from pathlib import Path
import time
import sys
import re

from ..db import DATA_LAKE, connect
from .. import data_sync as sync
from ..persistence import persist_source_documents
from . import emquant_bridge as bridge
from . import market

DOC='https://emquant.18.cn/help/doc/python/python_select_api_history.html'
_sdk=None


def result_path(task_id):
    return DATA_LAKE/'cache'/'market_sync'/f'task_{int(task_id)}.json'


def save_result(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(sync.dumps(value),encoding='utf-8');temporary.replace(path)


def allowed():
    if not sync.settings()['network_enabled']: raise PermissionError('NETWORK_DISABLED')


def api():
    global _sdk
    allowed()
    if _sdk is not None:return _sdk
    bridge.load_local_credentials()
    token=os.environ.get('ARGUS_EMQUANT_TOKEN','')
    if not token:raise RuntimeError('TERMINAL_TOKEN_NOT_CONFIGURED')
    import gm.api as gm
    gm.set_token(token)
    _sdk=gm
    return _sdk


def number(value):
    return float(value) if type(value) in (int,float) and math.isfinite(value) else None


def day(value):
    return datetime.fromisoformat(str(value).replace('Z','+00:00')).date().isoformat()


def archive(records,spec,task_id,method,params,source='emquant'):
    from scripts.collect_subjective_valuations import sdk_json_value
    raw=sync.dumps({'source':source,'method':method,'request':params,
                    'raw_kind':'SDK_RETURN_SERIALIZED_NOT_WIRE_BYTES', 'records':sdk_json_value(records)}).encode('utf-8')
    stored=persist_source_documents(source,'platform_market_sync',str(task_id),[{
        'source_item_id':'market-sync-task-'+str(task_id),'document_type':'platform_market_sync',
        'title':'平台行情同步 '+spec['dataset'],'body':'原始响应已保存；缺值保留，未认证历史版本。',
        'source_url':DOC if source=='emquant' else 'https://fund.eastmoney.com/fund.html',
        'metadata':{'task_id':task_id,'spec':spec,'row_count':len(records)},
    }],raw,initialize_database=False)
    return stored,raw


def normalize(records,spec,stored,observed):
    from scripts.collect_subjective_valuations import sdk_json_value
    dataset=spec['dataset']; items={x['symbol']:x for x in spec['instruments']}
    rows=[];seen=set()
    for r in records:
        symbol=r.get('symbol')
        if symbol not in items:raise ValueError('RESPONSE_SYMBOL_MISMATCH')
        d=day(r.get('eob') if dataset in ('daily','qfq') else r.get('trade_date'))
        if not spec['start']<=d<=spec['end'] or (symbol,d) in seen:raise ValueError('RESPONSE_DATE_MISMATCH')
        seen.add((symbol,d))
        if dataset in ('daily','qfq'):
            prices=[number(r.get(k)) for k in ('open','high','low','close')]
            if any(v is None or v<=0 for v in prices) or not prices[2]<=min(prices[0],prices[3])<=max(prices[0],prices[3])<=prices[1]:
                raise ValueError('INVALID_OHLC')
            rows.append((items[symbol]['local_symbol'],d,'qfq' if dataset=='qfq' else 'none',*prices,number(r.get('volume')),number(r.get('amount'))))
        else:rows.append((symbol,d,r))
    with closing(connect()) as db,db:
        sid=db.execute("SELECT id FROM data_sources WHERE code=?",(spec.get('source','emquant'),)).fetchone()[0]
        if dataset in ('daily','qfq'):
            if dataset=='qfq' and rows:
                # Replace only this provider/security's adjusted snapshot, in
                # the same transaction. Raw docs and the job backup survive.
                db.execute("DELETE FROM market_daily_bars WHERE asset_symbol=? AND source_id=? AND adjust_mode='qfq'",(rows[0][0],sid))
            db.executemany('''INSERT INTO market_daily_bars(asset_symbol,trade_date,adjust_mode,open,high,low,close,volume,amount,source_id,captured_at,raw_path)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(asset_symbol,trade_date,adjust_mode,source_id) DO UPDATE SET
                open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,volume=excluded.volume,
                amount=excluded.amount,captured_at=excluded.captured_at,raw_path=excluded.raw_path''',
                [(*r,sid,observed,stored['raw_path']) for r in rows])
        elif dataset=='valuation':
            from scripts.collect_subjective_valuations import SCHEMA
            db.execute(SCHEMA)
            db.executemany('INSERT INTO daily_fundamental_observations VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                [(stored['ids'][0],s,d,number(r.get('pe_ttm')),number(r.get('pb_mrq')),number(r.get('dy_ttm')),
                  observed,observed,0,stored['raw_path'],sync.dumps(sdk_json_value(r))) for s,d,r in rows])
        elif dataset=='rules':
            from scripts.subjective_rule_probe import SCHEMA,FIELDS
            db.execute(SCHEMA)
            values=[]
            for s,d,r in rows:
                result=[]
                for key in FIELDS:
                    v=r.get(key)
                    if key in ('is_st','is_suspended'):v=int(v) if type(v) is bool else None
                    elif key.endswith('_date'):
                        try:v=day(v) if v is not None else None
                        except ValueError:v=None
                    else:v=number(v)
                    result.append(v)
                values.append((stored['ids'][0],s,d,*result,observed,observed,0,stored['raw_path'],sync.dumps(sdk_json_value(r))))
            columns=['source_document_id','symbol','trade_date',*FIELDS,'observed_at','available_at','historical_vintage_verified','raw_path','details_json']
            db.executemany('INSERT INTO historical_execution_observations('+','.join(columns)+') VALUES('+','.join('?' for _ in columns)+')',values)
        for s in {r.get('symbol') for r in records}:
            db.execute('INSERT INTO market_sync_cursors VALUES(?,?,?,?) ON CONFLICT(symbol,dataset) DO UPDATE SET through_date=MAX(through_date,excluded.through_date),updated_at=excluded.updated_at',
                       (s,spec.get('cursor_dataset',dataset),max(day(r['eob']) for r in records if r.get('symbol')==s) if dataset in ('daily','qfq') else spec['end'],observed))
    missing=sorted(set(items)-{r.get('symbol') for r in records})
    return {'status':('PARTIAL' if records else 'EMPTY') if missing else 'SUCCESS','rows':len(rows),
            'missing_symbols':missing,'raw_path':stored['raw_path'],'source_document_ids':stored['ids'],
            'coverage_complete':False,'historical_vintage_verified':False}


def normalize_minutes(records,spec,stored,raw):
    interval=int(spec['dataset'].split('_')[1]);item=spec['instruments'][0]
    rows=[];seen=set()
    for r in records:
        if r.get('symbol')!=item['symbol']:raise ValueError('RESPONSE_SYMBOL_MISMATCH')
        stamp=datetime.fromisoformat(str(r['eob']).replace('Z','+00:00'))
        if stamp.tzinfo is None:raise ValueError('MINUTE_TIMEZONE_REQUIRED')
        stamp=stamp.astimezone(sync.TZ)
        clock=stamp.hour*60+stamp.minute
        if (not spec['start']<=str(stamp.date())<=spec['end'] or stamp in seen
                or stamp.second or not (570<clock<=690 or 780<clock<=900)):
            raise ValueError('RESPONSE_DATE_MISMATCH')
        seen.add(stamp)
        o,h,l,c=[number(r.get(k)) for k in ('open','high','low','close')]
        if any(v is None or v<=0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError('INVALID_OHLC')
        volume,amount=number(r.get('volume')),number(r.get('amount'))
        if any(v is not None and v<0 for v in (volume,amount)):raise ValueError('INVALID_VOLUME')
        rows.append(dict(symbol=item['local_symbol'],bar_time=stamp.isoformat(),interval_minutes=interval,
                         open=o,high=h,low=l,close=c,volume=volume,amount=amount,bar_kind='OHLC'))
    rows.sort(key=lambda r:r['bar_time'])
    if rows:
        market._write_minutes(item['local_symbol'],rows,raw,'emquant')
        from .bulk_history import derive
        derive(rows,'emquant',stored['raw_path'],interval)
        with closing(connect()) as db,db:
            db.execute('INSERT INTO market_sync_cursors VALUES(?,?,?,?) ON CONFLICT(symbol,dataset) DO UPDATE SET through_date=MAX(through_date,excluded.through_date),updated_at=excluded.updated_at',
                       (item['symbol'],spec['dataset'],rows[-1]['bar_time'][:10],sync.now()))
    from ..minute_quality import check_rows
    with closing(connect()) as db:
        quality=check_rows(db,item,rows,interval,spec['start'],spec['end'])
    return {'status':quality['status'],'rows':len(rows),'quality':quality,
            'raw_path':stored['raw_path'],'source_document_ids':stored['ids'],'coverage_complete':False,
            'retry_recommended':quality['retry_recommended'],'note':quality['note']}


def perform(spec,task_id,gm=None):
    allowed()
    if spec.get('dataset') == 'source_documents':
        from ..source_watchlist import collect
        return collect(spec['source_key'], spec.get('symbol'))
    from .. import remote_market
    if gm is None and remote_market.enabled() and spec.get('backend_job_id'):
        return remote_market.sync(spec, task_id)
    if spec.get('provider','emquant') not in ('emquant','fund_nav'):
        from .reference_series import perform as reference_perform
        return reference_perform(spec,task_id)
    if any(r['asset_type']=='FUND' for r in spec['instruments']):
        return fund_nav(spec,task_id)
    from .. import remote_market
    if gm is None and remote_market.enabled() and remote_market.supports_history(spec):
        return remote_market.history(spec,task_id)
    gm=gm or api(); allowed()
    symbols=','.join(r['symbol'] for r in spec['instruments']); dataset=spec['dataset']
    if dataset in sync.MINUTE_DATASETS:
        method='history'
        params={'symbol':symbols,'frequency':str(int(dataset.split('_')[1])*60)+'s',
                'start_time':spec['start']+' 00:00:00','end_time':spec['end']+' 23:59:59',
                'fields':'symbol,eob,open,high,low,close,volume,amount','adjust':0,'df':False}
    elif dataset in ('daily','qfq'):
        method='history'
        params={'symbol':symbols,'frequency':'1d','start_time':spec['start']+' 00:00:00','end_time':spec['end']+' 23:59:59',
                'fields':'symbol,eob,open,high,low,close,volume,amount','adjust':1 if dataset=='qfq' else 0,'df':False}
    elif dataset=='valuation':
        method='stk_get_daily_valuation'
        params={'symbol':symbols,'start_date':spec['start'],'end_date':spec['end'],'fields':'pe_ttm,pb_mrq,dy_ttm','df':False}
    elif dataset=='rules':
        method='get_history_symbol'
        params={'symbol':symbols,'start_date':spec['start'],'end_date':spec['end'],'df':False}
    else:raise ValueError('UNSUPPORTED_DATASET')
    records=getattr(gm,method)(**params)
    stored,raw=archive(records,spec,task_id,method,params)
    if dataset in sync.MINUTE_DATASETS:return normalize_minutes(records,spec,stored,raw)
    return normalize(records,spec,stored,sync.now())


def fund_nav(spec,task_id):
    import akshare as ak
    symbol=spec['instruments'][0]['symbol'];allowed()
    frame=ak.fund_open_fund_info_em(symbol=symbol.split('.')[1],indicator='单位净值走势')
    records=frame.to_dict('records')
    stored,_=archive(records,spec,task_id,'fund_open_fund_info_em',{'symbol':symbol},'akshare')
    return store_fund_nav(records, spec, stored)


def store_fund_nav(records, spec, stored):
    symbol = spec['instruments'][0]['symbol']
    rows=[]
    for r in records:
        d=str(r['净值日期'])[:10];value=number(r.get('单位净值'))
        if spec['start']<=d<=spec['end'] and value is not None:rows.append((symbol,d,value,sync.now(),stored['raw_path']))
    with closing(connect()) as db,db:
        db.execute('''CREATE TABLE IF NOT EXISTS fund_nav_observations(symbol TEXT NOT NULL,nav_date TEXT NOT NULL,
            unit_nav REAL NOT NULL,observed_at TEXT NOT NULL,raw_path TEXT NOT NULL,PRIMARY KEY(symbol,nav_date))''')
        db.executemany('INSERT OR REPLACE INTO fund_nav_observations VALUES(?,?,?,?,?)',rows)
        if rows:db.execute('INSERT OR REPLACE INTO market_sync_cursors VALUES(?,?,?,?)',(symbol,'daily',spec['end'],sync.now()))
    return {'status':'SUCCESS' if rows else 'EMPTY','rows':len(rows),'raw_path':stored['raw_path'],
            'note':'场外基金按公布净值更新，不存在实时盘口；本源返回全历史后按请求日期入库'}


def task(task_id,write_result=True):
    with closing(connect()) as db:
        row=db.execute('''SELECT t.spec_json,t.status,j.cancel_requested FROM market_sync_tasks t
                          JOIN market_sync_jobs j ON j.id=t.job_id WHERE t.id=?''',(task_id,)).fetchone()
    if not row or row['status']!='RUNNING' or row['cancel_requested']:raise ValueError('TASK_NOT_RUNNING')
    try:result=perform(json.loads(row['spec_json']),task_id)
    except Exception as exc:
        # Never serialize SDK exception messages: they may contain credentials.
        result={'status':'FAILED','rows':0,'error':'数据源请求或解析失败：'+type(exc).__name__}
        from scripts.refresh_etf_corporate_actions import safe_error
        diagnostic=safe_error(exc)
        if diagnostic.get('error_code')=='2001':
            result.update(error_code='2001',error='2001：数据接口未授权，请向东财确认该接口的免费访问资格。')
        elif diagnostic.get('error_code')=='2002':
            result.update(error_code='2002',error='2002：当前历史请求被数据源拒绝；请在终端数据管理核对可访问日期范围，并向东财核查权限。')
        safe={'REFERENCE_HTTP_'+str(n) for n in (301,302,400,401,403,404,418,429,500,502,503,504)}
        safe.update({'RESPONSE_SIZE_OR_TIME_LIMIT','INVALID_TREASURY_FEED','INVALID_SENTIMENT_SCORE','INDEX_IDENTITY_MISMATCH','DUPLICATE_REFERENCE_DATE'})
        if str(exc) in safe:result['error']+='（'+str(exc)+'；未自动重试）'
    if write_result:save_result(result_path(task_id),result)
    return result


def cn_minute_poll_window(instant=None):
    from ..market_sessions import market_state
    return market_state('CN',instant,kind='minutes')['poll']


def live_chunk(kind,symbols,*,_legacy=False):
    """One bounded quote OR minute request; different chunks run in processes."""
    from scripts.collect_subjective_valuations import sdk_json_value
    from .. import market_sessions
    allowed(); config=sync.settings()
    if not config['realtime_enabled']:return {'status':'CANCELLED','rows':0}
    if kind not in ('quotes','minutes') or len(symbols)>10:raise ValueError('INVALID_LIVE_CHUNK')
    items=[r for r in sync.watchlist() if r.get('realtime',False) and r['symbol'] in symbols]
    if not items:return {'status':'CANCELLED','rows':0}
    items=[r for r in items if market_sessions.state_for(r['symbol'],r['asset_type'],kind=kind)['poll']]
    if not items:
        return {'status':'IDLE','rows':0,'requested':0,'received':0,'kind':kind,'note':'该组市场休市，停止行情请求'}
    if (kind=='minutes' and all(r['asset_type'] in ('EQUITY','ETF','INDEX') and
            r['symbol'].startswith(('SHSE.','SZSE.','BJSE.')) for r in items) and not cn_minute_poll_window()):
        return {'status':'IDLE','rows':0,'requested':len(items),'received':0,'kind':kind,
                'updated_at':sync.now(),'note':'非境内连续交易时段，暂停近期分钟请求'}
    from .. import remote_market
    if not _legacy and remote_market.enabled():
        remote_items=[item for item in items if remote_market.supports(item)]
        if remote_items:
            remote=remote_market.live(kind,remote_items)
            remaining=[item['symbol'] for item in items if not remote_market.supports(item)]
            if not remaining:return remote
            local=live_chunk(kind,remaining,_legacy=True)
            return {'status':'SUCCESS' if all(part['status'] in ('SUCCESS','IDLE') for part in (remote,local)) else 'PARTIAL',
                'rows':remote.get('rows',0)+local.get('rows',0),'requested':remote.get('requested',0)+local.get('requested',0),
                'received':remote.get('received',0)+local.get('received',0),'kind':kind,'updated_at':sync.now(),
                'source':'data_backend:emquant+legacy','parts':[remote,local]}
    try:gm=api()
    except Exception:gm=None
    # SDK connection can take seconds: recheck after it, before requesting data.
    items=[r for r in items if market_sessions.state_for(r['symbol'],r['asset_type'],kind=kind)['poll']]
    if not items:return {'status':'IDLE','rows':0,'received':0,'requested':0}
    stamp=sync.now();received=set();row_count=0;lookup={r['symbol']:r for r in items}
    if gm is not None:
        allowed()
        if kind=='quotes':
            records=gm.current(symbols=','.join(lookup))
            raw=sync.dumps({'source':'emquant','method':'current','symbols':list(lookup),'records':sdk_json_value(records)}).encode()
            # Archive even an empty or unparseable successful query.
            raw_path=market._raw_path('emquant','watchlist_current');raw_path.write_bytes(raw)
            rows=[]
            for r in records:
                if r.get('symbol') not in lookup:continue
                try:
                    normalized=bridge.normalize_tick(r)
                    normalized.update(symbol=lookup[r['symbol']]['local_symbol'],name=lookup[r['symbol']]['name'])
                    rows.append(normalized)
                except ValueError:continue
            if rows:market._write_quotes(rows,raw,'emquant')
            received={r['symbol'] for r in rows};row_count=len(rows)
        else:
            end=datetime.now(sync.TZ);begin=end-timedelta(minutes=3)
            bars=gm.history(symbol=','.join(lookup),frequency='60s',start_time=begin.strftime('%Y-%m-%d %H:%M:%S'),
                end_time=end.strftime('%Y-%m-%d %H:%M:%S'),fields='symbol,eob,open,high,low,close,volume,amount',adjust=0,df=False)
            encoded=sync.dumps({'source':'emquant','method':'history','frequency':'60s','records':sdk_json_value(bars)}).encode()
            target=market._raw_path('emquant','watchlist_minutes');target.write_bytes(encoded)
            by_symbol={}
            for r in bars:
                if r.get('symbol') not in lookup:continue
                row=bridge.normalize_bar(r);row['symbol']=lookup[r['symbol']]['local_symbol']
                by_symbol.setdefault(row['symbol'],[]).append(row)
            for symbol,values in by_symbol.items():market._write_minutes(symbol,values,encoded,'emquant')
            received=set(by_symbol);row_count=sum(map(len,by_symbol.values()))
    else:
        eligible=[r['local_symbol'] for r in items if r['asset_type'] in ('EQUITY','ETF','INDEX') and not r['symbol'].startswith('BJSE')]
        if kind=='quotes' and eligible:
            try:
                allowed();quotes,raw=market.fetch_tencent_quotes(eligible)
                market._raw_path('tencent','watchlist_current').write_bytes(raw)
                if quotes:market._write_quotes(quotes,raw,'tencent')
                received={r['symbol'] for r in quotes};row_count=len(quotes)
            except PermissionError:raise
            except Exception:pass
            # Keep the existing second free source; only request missing members.
            for symbol in eligible:
                if symbol in received:continue
                if not market_sessions.state_for(symbol,kind=kind)['poll']:continue
                allowed()
                try:
                    quote,raw=market.fetch_eastmoney_quote(symbol)
                    market._raw_path('eastmoney','watchlist_current',symbol).write_bytes(raw)
                    market._write_quotes([quote],raw,'eastmoney')
                    received.add(symbol);row_count+=1
                except PermissionError:raise
                except Exception:continue
        elif kind=='minutes':
            for symbol in eligible:
                for source,fetch in (('tencent',market.fetch_tencent_minutes),('eastmoney',market.fetch_eastmoney_minutes)):
                    if not market_sessions.state_for(symbol,kind=kind)['poll']:break
                    allowed()
                    try:
                        rows,raw=fetch(symbol)
                        market._raw_path(source,'watchlist_minutes',symbol).write_bytes(raw)
                        if rows:
                            market._write_minutes(symbol,rows,raw,source)
                            received.add(symbol);row_count+=len(rows);break
                    except PermissionError:raise
                    except Exception:continue
    return {'status':'SUCCESS' if len(received)==len(items) else 'PARTIAL',
        'updated_at':stamp,'requested':len(items),'received':len(received),'rows':row_count,
        'kind':kind,'source':'emquant' if gm else 'public_fallback'}


def worker_loop():
    """No worker starts fetching until the coordinator submits a command."""
    for line in sys.stdin:
        command=json.loads(line);token=command.get('result_token','')
        if not re.fullmatch('[a-f0-9]{32}',token):raise ValueError('INVALID_RESULT_TOKEN')
        try:
            allowed()
            if command['type']=='task':result=task(int(command['task_id']),write_result=False)
            elif command['type']=='live':result=live_chunk(command['kind'],command['symbols'])
            elif command['type']=='overview_quotes':
                from ..overview_market import collect
                result=collect(command.get('symbols'))
            elif command['type']=='overview_crypto':
                from ..overview_market import collect_crypto
                result=collect_crypto(command['symbol'])
            elif command['type']=='event_news':
                from ..source_watchlist import collect
                result=collect({'sina':'sina_news','eastmoney_roll':'eastmoney_roll'}.get(command['provider'],'eastmoney_search'))
            elif command['type']=='source_documents':
                from ..source_watchlist import collect
                result=collect(command['source_key'], command.get('symbol'), probe=bool(command.get('probe')))
            else:raise ValueError('UNKNOWN_WORKER_COMMAND')
        except Exception as exc:
            result={'status':'FAILED','rows':0,'error':'工作进程请求失败：'+type(exc).__name__}
            if re.fullmatch(r'PUBLIC_NEWS_HTTP_[0-9]{3}|PUBLIC_NEWS_SIZE_OR_TIME_LIMIT|INVALID_PUBLIC_NEWS',str(exc)):
                result['error']+='（'+str(exc)+'；未自动重试）'
        save_result(DATA_LAKE/'cache/market_sync/worker_results'/(token+'.json'),{**result,'result_token':token})


def live():
    """Compatibility one-round CLI; the server uses independent persistent lanes."""
    from .process_pool import WorkerPool
    allowed();config=sync.settings()
    if not config['realtime_enabled']:return
    symbols=[r['symbol'] for r in sync.watchlist() if r.get('realtime')]
    jobs=[(kind,symbols[i:i+10]) for kind in ('quotes','minutes') for i in range(0,len(symbols),10)]
    pool=WorkerPool(DATA_LAKE,sync.ROOT,config['realtime_workers']);results=[]
    try:
        while jobs or pool.pending:
            while jobs and pool.available:
                kind,chunk=jobs.pop(0);pool.submit(kind+','.join(chunk),dict(type='live',kind=kind,symbols=chunk))
            results.extend(pool.collect());time.sleep(.05)
        save_result(DATA_LAKE/'cache/market_sync/live.json',{'status':'SUCCESS' if all(r['result']['status']=='SUCCESS' for r in results) else 'PARTIAL',
            'updated_at':sync.now(),'requests':len(results)})
    finally:pool.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--task',type=int);parser.add_argument('--live',action='store_true');parser.add_argument('--worker',action='store_true')
    args=parser.parse_args()
    if args.worker:worker_loop()
    elif args.live:
        try:live()
        except Exception as exc:
            save_result(DATA_LAKE/'cache/market_sync/live.json',{'status':'FAILED','updated_at':sync.now(),'error':type(exc).__name__})
    elif args.task is not None:task(args.task)
