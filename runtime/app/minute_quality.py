"""Same-provider session reconciliation, not a claim of complete market history.

Sparse bars are accepted only when actual volume, amount and OHLC reconcile.
Missing minutes are never interpolated; index volume scopes are not assumed equal.
"""
from collections import Counter
import math

VERSION = 'session-reconciliation-3-cni'


def near(a,b,absolute=.01,relative=1e-8):
    return a is not None and b is not None and math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,abs_tol=absolute,rel_tol=relative)


def component_price_near(v, reference):
    if reference is None or not math.isfinite(reference):return False
    # Installed gm.pb.data_pb2.Bar OHLC fields are TYPE_FLOAT (binary32).
    # CNI rounds to 4 decimals; SDK display rounds to at least 2 decimals.
    # Bound BOTH roundings plus half a binary32 ULP, not an arbitrary percent.
    half_ulp=2.**(math.frexp(abs(reference))[1]-25) if reference else 0.
    return near(v,reference,.005+.00005+half_ulp+1e-9,0)


def summarize(rows):
    days={}
    for r in sorted(rows,key=lambda r:r['bar_time']):
        day=r['bar_time'][:10]
        v=days.setdefault(day,dict(n=0,volume=0.,amount=0.,open=r['open'],close=r['close'],high=r['high'],low=r['low']))
        v['n']+=1;v['close']=r['close'];v['high']=max(v['high'],r['high']);v['low']=min(v['low'],r['low'])
        for field in ('volume','amount'):
            v[field]=v[field]+r[field] if v[field] is not None and r.get(field) is not None else None
    return days


def evaluate(actual, daily, interval, kind, component_daily=None):
    counts=Counter();details=[]
    for day in sorted(set(actual)|set(daily)|set(component_daily or {})):
        bars=actual.get(day);base=daily.get(day);n=bars['n'] if bars else 0
        dense=n>=240//interval
        reference=component_daily.get(day) if component_daily is not None else base
        if base is None:state='BASELINE_UNAVAILABLE'
        elif base.get('volume') is None or base.get('volume')<=0:state='SESSION_UNVERIFIED'
        elif not bars:state='MISSING_SESSION'
        else:
            prices=all(near(bars.get(k),base.get(k),1e-5,1e-6) for k in ('open','high','low','close'))
            volume=near(bars.get('volume'),reference.get('volume'),5000.01,0) if component_daily is not None and reference else near(bars.get('volume'),base.get('volume'))
            amount=near(bars.get('amount'),reference.get('amount'),500000.01,0) if component_daily is not None and reference else near(bars.get('amount'),base.get('amount'),1.)
            if not prices:state='PRICE_MISMATCH'
            elif component_daily is not None and reference is None:state='COMPONENT_REFERENCE_MISSING'
            elif component_daily is not None and not all(component_price_near(base.get(k),reference.get(k)) for k in ('open','high','low','close')):state='REFERENCE_PRICE_MISMATCH'
            elif volume and amount:state='DENSE_RECONCILED' if dense else 'SPARSE_RECONCILED'
            elif any(bars.get(k) is None or reference.get(k) is None for k in ('volume','amount')):state='BASELINE_UNAVAILABLE'
            else:state='TOTAL_MISMATCH'
        counts[state]+=1
        detail=dict(date=day,bars=n,state=state)
        if state in ('TOTAL_MISMATCH','PRICE_MISMATCH','REFERENCE_PRICE_MISMATCH'):
            detail.update(actual={k:bars.get(k) for k in ('open','high','low','close','volume','amount')},
                expected={k:reference.get(k) for k in ('open','high','low','close','volume','amount')} if reference else None)
        details.append(detail)
    warnings=sum(n for k,n in counts.items() if k not in ('DENSE_RECONCILED','SPARSE_RECONCILED'))
    rows=sum(r['n'] for r in actual.values())
    return dict(version=VERSION,status='EMPTY' if not rows else ('PARTIAL' if warnings else 'SUCCESS'),
        row_count=rows,session_counts=dict(counts),warning_sessions=warnings,days=details,
        sparse_sessions=counts['SPARSE_RECONCILED'],missing_sessions=counts['MISSING_SESSION'],
        coverage_complete=False,retry_recommended=bool(counts['MISSING_SESSION']),
        quantity_reference='cnindex_components' if component_daily is not None else 'same_provider_daily',
        note=('价格与东财日线对账；量额与国证成分股日线对账（允许官网舍入误差：5000股/50万元）。' if component_daily is not None else '同源日线量额/OHLC对账。')+'稀疏且对账通过不等于逐笔完整；不补造K线。')


def check_rows(db,item,rows,interval,start,end,source='emquant'):
    daily={r['trade_date']:dict(r) for r in db.execute('''SELECT b.* FROM market_daily_bars b
        JOIN data_sources s ON s.id=b.source_id WHERE s.code=? AND s.enabled=1
        AND b.asset_symbol=? AND b.adjust_mode='none' AND trade_date BETWEEN ? AND ?''',
        (source.removesuffix('_aggregate'),item['local_symbol'],start,end))}
    from .index_quantity import reference_rows
    return evaluate(summarize(rows),daily,interval,item['asset_type'],reference_rows(db,item,start,end,source))


def check_stored(db,item,interval,start,end,source='emquant'):
    # Aggregate in SQLite; do not ship millions of bars to the UI.
    actual={}
    for r in db.execute('''SELECT substr(bar_time,1,10) day,count(*) n,
        CASE WHEN count(volume)=count(*) THEN sum(volume) END volume,
        CASE WHEN count(amount)=count(*) THEN sum(amount) END amount,
        max(high) high,min(low) low,min(bar_time) first,max(bar_time) last
        FROM minute_bars b JOIN data_sources s ON s.id=b.source_id
        WHERE asset_symbol=? AND interval_minutes=? AND s.code=? AND s.enabled=1
        AND bar_time>=? AND bar_time<? AND bar_kind IN ('OHLC','AGGREGATED_OHLC') GROUP BY day''',
        (item['local_symbol'],interval,source,start,end+'T24')):
        v=dict(r)
        for key,stamp in (('open',r['first']),('close',r['last'])):
            edge=db.execute('SELECT '+key+''' FROM minute_bars b JOIN data_sources s ON s.id=b.source_id
                WHERE asset_symbol=? AND interval_minutes=? AND s.code=? AND bar_time=?''',
                (item['local_symbol'],interval,source,stamp)).fetchone()
            v[key]=edge[0] if edge else None
        actual[r['day']]=v
    daily={r['trade_date']:dict(r) for r in db.execute('''SELECT b.* FROM market_daily_bars b
        JOIN data_sources s ON s.id=b.source_id WHERE s.code=? AND s.enabled=1
        AND b.asset_symbol=? AND b.adjust_mode='none' AND trade_date BETWEEN ? AND ?''',
        (source.removesuffix('_aggregate'),item['local_symbol'],start,end))}
    from .index_quantity import reference_rows
    return evaluate(actual,daily,interval,item['asset_type'],reference_rows(db,item,start,end,source))
