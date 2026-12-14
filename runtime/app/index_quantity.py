"""Explicit constituent-turnover reference, not an assumed index-wide unit fix.

CNI's formatted daily endpoint reports volume in 万手 and amount in 亿元.
Two decimals imply rounding bounds of 5,000 shares and CNY 500,000.
Identity, schema and units are deliberately restricted to the verified indices.
"""
import json
import math
from datetime import date

SOURCE = 'cnindex_components'
INDEXES = {'SZSE.399001': '399001.SZ', 'SZSE.399006': '399006.SZ'}
URL = 'https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat'
DOCUMENTATION = 'https://www.cnindex.com.cn/module/index-detail.html?indexCode=399006'
FIELDS = ['timestamp','current','high','open','low','close','chg','percent','amount','volume','avg']


def parse_daily(raw, spec):
    item = spec['instruments'][0]
    symbol = item['symbol']
    if len(spec['instruments']) != 1 or symbol not in INDEXES:
        raise ValueError('INDEX_IDENTITY_MISMATCH')
    payload = json.loads(raw)
    data = payload.get('data', {})
    if payload.get('code') != 200 or data.get('indexCode') != symbol.split('.')[1]:
        raise ValueError('INDEX_IDENTITY_MISMATCH')
    if data.get('item') != FIELDS or not isinstance(data.get('data'), list):
        raise ValueError('CNI_SCHEMA_CHANGED')
    result = []; seen = set()
    for row in data['data']:
        if len(row) != len(FIELDS): raise ValueError('CNI_SCHEMA_CHANGED')
        r = dict(zip(FIELDS, row)); day = r['timestamp']
        date.fromisoformat(day)
        if day in seen: raise ValueError('DUPLICATE_REFERENCE_DATE')
        seen.add(day)
        if not spec['start'] <= day <= spec['end']: continue
        values = {}
        for field in ('open','high','low','close','volume','amount'):
            v = r[field]
            if isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v) or v < 0:
                raise ValueError('CNI_INVALID_NUMBER')
            values[field] = float(v)
        # Retain the official rounding; never replace it by minute sums.
        values['volume'] *= 1_000_000
        values['amount'] *= 100_000_000
        result.append(dict(symbol=symbol, eob=day, **values))
    return sorted(result, key=lambda r:r['eob'])


def reference_rows(db, item, start, end, source):
    if item.get('symbol') not in INDEXES or source.removesuffix('_aggregate') != 'emquant':
        return None
    return {r['trade_date']: dict(r) for r in db.execute('''
        SELECT b.* FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
        WHERE s.code=? AND b.asset_symbol=? AND b.adjust_mode='none'
        AND b.trade_date BETWEEN ? AND ?''', (SOURCE,item['local_symbol'],start,end))}


def chart_note(symbol, sources, minute):
    if symbol not in INDEXES.values(): return ''
    if sources == [SOURCE]:
        return '成分股量额：国证日线（成交量精度1万股、成交额精度100万元）'
    if minute and sources and all(s in ('emquant','emquant_aggregate') for s in sources):
        return '成分股量额：东财分钟；与国证成分股日线对照'
    return '该源日线量额不是已验证的成分股汇总，不可与成分股分钟直接比较'
