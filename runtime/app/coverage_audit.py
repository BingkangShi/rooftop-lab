"""Read-only, on-demand coverage audit. Never infers completeness from endpoints."""
from contextlib import closing
from datetime import date,datetime,timedelta
from .db import connect
from .data_sync import universe, now,TZ
from .minute_quality import check_stored
from .data_requirements import requirements
from .coverage_calendar import expected,ranges,closed_end
from .listing_history import known_listings


_AUDIT_MEM = {'key': None, 'ts': 0.0, 'data': None}


def invalidate_audit_cache() -> None:
    _AUDIT_MEM['key'] = None
    _AUDIT_MEM['ts'] = 0.0
    _AUDIT_MEM['data'] = None


def _db_audit_sig(dl):
    return (str(dl), str(datetime.now(TZ).date()))


def audit(today=None, symbols=None):
    import time as _time
    from .db import DATA_LAKE as _dl, connect as _default_connect
    is_default_call = today is None and symbols is None and connect is _default_connect
    sig = _db_audit_sig(_dl) if is_default_call else None
    if is_default_call:
        now_m = _time.monotonic()
        if _AUDIT_MEM['data'] is not None and _AUDIT_MEM['key'] == sig and (now_m - _AUDIT_MEM['ts']) < 300.0:
            return {**_AUDIT_MEM['data'], 'as_of': now()}
    instant=datetime.now(TZ) if today is None else None
    today=today or datetime.now(TZ).date()
    limits=requirements(today)
    floor=limits['daily_start'];minute_floor=limits['minute_start']
    members=universe()
    if symbols is not None:
        if not isinstance(symbols,list) or not symbols or not set(symbols)<={r['symbol'] for r in members}:
            raise ValueError('请选择仍在研究池内的标的')
        members=[r for r in members if r['symbol'] in symbols]
    rows=[]
    with closing(connect()) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        listings=known_listings(db)
        for item in members:
            symbol=item['local_symbol']
            daily_source='fund_nav';listing=listings.get(item['symbol'],{}).get('listed_date')
            check_start=max(floor,listing or floor);expected_days=[];calendar_name='';calendar_error=None
            check_end=closed_end(item,limits['end'],instant)
            if check_start<=check_end:
                try:expected_days,calendar_name=expected(db,item,check_start,check_end)
                except ValueError as exc:calendar_error=str(exc)
            if item.get('provider')=='fund_nav':
                raw=db.execute("SELECT DISTINCT nav_date,symbol source FROM fund_nav_observations WHERE symbol=? AND nav_date>=? AND nav_date<?",
                               (item['symbol'],floor,str(today))).fetchall() if 'fund_nav_observations' in tables else []
            elif item.get('provider') in ('treasury','chinabond','cnn','csindex'):
                raw=db.execute("""SELECT DISTINCT data_date,s.code source FROM research_series_observations b
                    JOIN data_sources s ON s.id=b.source_id WHERE symbol=? AND data_date>=? AND data_date<? AND s.code NOT LIKE 'tdx%'""",
                    (item['symbol'],floor,str(today))).fetchall() if 'research_series_observations' in tables else []
            else:
                raw=db.execute("""SELECT DISTINCT trade_date,s.code source FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
                    WHERE asset_symbol=? AND adjust_mode='none' AND trade_date>=? AND trade_date<?
                    AND s.code NOT LIKE 'tdx%' AND s.code!='cnindex_components' ORDER BY trade_date""",(symbol,floor,str(today))).fetchall()
            sources={}
            for r in raw:
                if check_start<=r[0]<=check_end:sources.setdefault(r['source'],set()).add(r[0])
            daily_source=max(sources,key=lambda s:(len(sources[s]&set(expected_days)),s=='emquant',max(sources[s])),default=None)
            days=sources.get(daily_source,set()); minute_days={d for d in (expected_days if not calendar_error else days) if d>=minute_floor};periods=[]
            suspended={r[0] for r in db.execute('SELECT DISTINCT trade_date FROM historical_execution_observations WHERE symbol=? AND is_suspended=1',(item['symbol'],))} if 'historical_execution_observations' in tables else set()
            applicable=item.get('provider')=='emquant' and item['asset_type'] in ('EQUITY','ETF','INDEX')
            if applicable:
                for interval in (1,5,15,30,60,120):
                    # Compare each source independently, never splice sources to hide holes.
                    records=db.execute("""SELECT s.code,substr(bar_time,1,10) d,count(*) n FROM minute_bars b
                        JOIN data_sources s ON s.id=b.source_id WHERE asset_symbol=? AND interval_minutes=?
                        AND bar_time>=? AND bar_time<? AND s.enabled=1 AND s.code NOT LIKE 'tdx%'
                        AND bar_kind IN ('OHLC','AGGREGATED_OHLC') GROUP BY s.code,d""",(symbol,interval,minute_floor,str(today))).fetchall()
                    sources={}
                    for r in records:sources.setdefault(r['code'],{})[r['d']]=r['n']
                    # Equal coverage must not let legacy fallback data displace the
                    # native primary source just because SQL returned it first.
                    best=max(sources,key=lambda k:(len(set(sources[k])&minute_days),max(sources[k]),
                        2 if k=='emquant' else 1 if k=='emquant_aggregate' else 0,sum(sources[k].values())),default=None)
                    counts=sources.get(best,{})
                    quality=check_stored(db,item,interval,minute_floor,limits['end'],best or 'emquant')
                    missing=[d['date'] for d in quality['days'] if d['state']=='MISSING_SESSION']
                    missing=sorted((set(missing)|(minute_days-set(counts)))-suspended)
                    short=[d['date'] for d in quality['days'] if d['state'] not in ('MISSING_SESSION','DENSE_RECONCILED','SPARSE_RECONCILED')]
                    periods.append(dict(minutes=interval,source=best,rows=sum(counts.values()),days=len(counts),
                        first=min(counts,default=None),last=max(counts,default=None),
                        missing_known_days=len(missing),short_known_days=len(short),gap_sample=(missing+short)[:8],
                        missing_dates=missing,
                        sparse_sessions=quality['sparse_sessions'],session_counts=quality['session_counts'],
                        quantity_reference=quality['quantity_reference'],comparison_note=quality['note'],
                        status='EMPTY' if not counts else ('GAPS' if missing or short else 'COMPLETE' if not calendar_error else 'UNVERIFIED')))
            missing_calendar=sorted(set(expected_days)-days)
            rows.append(dict(symbol=item['symbol'],name=item['name'],daily_rows=len(days),daily_first=min(days,default=None),
                daily_last=max(days,default=None),minute_supported=applicable,periods=periods,
                daily_source=daily_source,daily_target_end=check_end,calendar_name=calendar_name,calendar_error=calendar_error,listing_date=listing,
                daily_calendar_checked=not calendar_error,daily_missing_calendar_days=len(missing_calendar),
                daily_gap_ranges=ranges(missing_calendar),
                note='近180自然日分钟与独立交易日历、日线共同检查；已知停牌日不要求分钟线' if applicable else '当前适配器仅提供日频/净值/收益率；分钟不适用，不计为下载缺口'))
    out = dict(as_of=now(),requirements=limits,target_start=floor,minute_target_start=minute_floor,
               target_end=limits['end'],items=rows,complete=bool(rows) and all(r['daily_calendar_checked'] and not r['daily_missing_calendar_days'] and all(p['status']=='COMPLETE' for p in r['periods']) for r in rows),
               note='日频近3年，分钟近180自然日；按各市场日历逐日检查，已知上市前不计缺口。每个标的只选一个日线来源，不拼接来源掩盖缺日。净值/收益率缺日需区分尚未发布与漏下载；补齐任务只请求列出的缺口，不填造数据。')
    if is_default_call:
        _AUDIT_MEM['key'] = _db_audit_sig(_dl)
        _AUDIT_MEM['ts'] = _time.monotonic()
        _AUDIT_MEM['data'] = out
    return out
