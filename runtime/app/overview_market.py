"""Fixed overview subscriptions, collected by the existing realtime worker pool."""
from contextlib import closing
from datetime import datetime, timezone, timedelta
import math
import re
import json

from .db import connect
from . import market_sessions

TZ = timezone(timedelta(hours=8))
SOURCE = 'sina_overview'
HOMEPAGE = 'https://stock.finance.sina.com.cn/forex/globalbd/cn10yt.html'
# Symbol, display name, row, Sina quote identity. Yields are percentage points.
INSTRUMENTS = (
    ('000001.SH', '上证指数', 'CN', 'sh000001'),
    ('399001.SZ', '深证成指', 'CN', 'sz399001'),
    ('399006.SZ', '创业板指', 'CN', 'sz399006'),
    ('000688.SH', '科创50', 'CN', 'sh000688'),
    ('BJSE.899050', '北证50', 'CN', 'bj899050'),
    ('HKI.HSI', '恒生指数', 'HK', 'rt_hkHSI'),
    ('HKI.HSTECH', '恒生科技', 'HK', 'rt_hkHSTECH'),
    ('USI.DJI', '道琼斯', 'US', 'gb_dji'),
    ('USI.GSPC', '标普500', 'US', 'gb_inx'),
    ('USI.IXIC', '纳斯达克', 'US', 'gb_ixic'),
    ('CNGB.1Y', '中国 · 1年', 'YIELD', 'globalbd_cn1yt'),
    ('CNGB.2Y', '中国 · 2年', 'YIELD', 'globalbd_cn2yt'),
    ('CNGB.10Y', '中国 · 10年', 'YIELD', 'globalbd_cn10yt'),
    ('USGB.2Y', '美国 · 2年', 'YIELD', 'globalbd_us2yt'),
    ('USGB.10Y', '美国 · 10年', 'YIELD', 'globalbd_us10yt'),
)
CRYPTO = (
    ('CRYPTO.BTCUSD', '比特币 BTC', 'CRYPTO', 'BTC-USD'),
    ('CRYPTO.ETHUSD', '以太坊 ETH', 'CRYPTO', 'ETH-USD'),
)
CRYPTO_SOURCE = 'pool_coinbase'
CRYPTO_HOME = 'https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-ticker'


def crypto_response(product, endpoint):
    """Archive each public response before parsing; no account credentials needed."""
    import requests
    from .data_sources.market import _raw_path
    url = f'https://api.exchange.coinbase.com/products/{product}/{endpoint}'
    response = requests.get(url, headers={'User-Agent': 'RoofTop/1.0'}, timeout=(5, 8))
    response.raise_for_status()
    raw = response.content
    path = _raw_path(CRYPTO_SOURCE, 'overview_' + product + '_' + endpoint)
    path.write_bytes(raw)
    return response.json(), str(path)


def parse_crypto(symbol, ticker, stats):
    name = next(r[1] for r in CRYPTO if r[0] == symbol)
    price = finite(ticker.get('price'))
    stamp = datetime.fromisoformat(str(ticker.get('time', '')).replace('Z', '+00:00'))
    if price is None or price <= 0 or stamp.tzinfo is None:
        raise ValueError('INVALID_CRYPTO_TICKER')
    opening = finite(stats.get('open'))
    change = price - opening if opening is not None and opening > 0 else None
    return dict(symbol=symbol, name=name, price=price, observed_at=stamp.astimezone(TZ).isoformat(),
                previous_close=None, open=opening, high=finite(stats.get('high')), low=finite(stats.get('low')),
                change_value=change, change_pct=change/opening*100 if change is not None else None,
                volume=finite(stats.get('volume')), amount=None)


def collect_crypto(symbol):
    from . import data_sync
    from .data_sources import market
    product = next((r[3] for r in CRYPTO if r[0] == symbol), None)
    if product is None:
        raise ValueError('UNKNOWN_CRYPTO_SYMBOL')
    config = data_sync.settings()
    if not config['network_enabled'] or not config['realtime_enabled']:
        return {'status': 'CANCELLED', 'rows': 0}
    ticker, ticker_path = crypto_response(product, 'ticker')
    stats, stats_path, stats_error = {}, None, None
    try:
        stats, stats_path = crypto_response(product, 'stats')
    except Exception as exc:
        stats_error = type(exc).__name__
    row = parse_crypto(symbol, ticker, stats)
    raw = json.dumps(dict(ticker=ticker, stats=stats, ticker_path=ticker_path,
                          stats_path=stats_path), ensure_ascii=False).encode('utf8')
    with closing(connect()) as db, db:
        db.execute('''INSERT OR IGNORE INTO data_sources
            (code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
            VALUES(?,?,'market','public_http',40,1,'公开行情',?)''',
                   (CRYPTO_SOURCE, 'Coinbase Exchange公开行情', CRYPTO_HOME))
        db.execute('''INSERT OR IGNORE INTO assets(symbol,name,market,asset_type,currency,data_status)
            VALUES(?,?,'CRYPTO','CRYPTO','USD','REALTIME_ONLY')''', (symbol, row['name']))
    result = market._write_quotes([row], raw, CRYPTO_SOURCE)
    return dict(result, status='PARTIAL' if stats_error else 'SUCCESS', received=1, requested=1,
                symbol=symbol, error=('24h 涨跌幅请求失败：' + stats_error) if stats_error else None)


def fetch_raw(instruments=INSTRUMENTS):
    import requests
    from .data_sources.market import _raw_path
    response = requests.get('https://hq.sinajs.cn/list=' + ','.join(r[3] for r in instruments),
                            headers={'Referer': HOMEPAGE, 'User-Agent': 'Mozilla/5.0'}, timeout=10)
    response.raise_for_status()
    raw = response.content
    path = _raw_path(SOURCE, 'overview_quotes', suffix='txt')
    path.write_bytes(raw)
    return raw, str(path)


def finite(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def parse(raw):
    fields = {code: value.split(',') for code, value in
              re.findall(r'var\s+hq_str_(\w+)="([^"\r\n]*)";', raw.decode('gb18030')) if value}
    rows = []
    for symbol, name, group, code in INSTRUMENTS:
        d = fields.get(code, [])
        try:
            if group == 'YIELD':
                price, previous = finite(d[3]), finite(d[2])
                # The text clock is US Eastern time for BOTH countries. Use
                # the supplied Unix timestamp, including during DST changes.
                stamp = datetime.fromtimestamp(float(d[11]), TZ).isoformat()
                op, high, low = map(finite, (d[1], d[4], d[5]))
            elif group == 'HK':
                price, previous = finite(d[6]), finite(d[3])
                stamp = d[17].replace('/', '-') + ' ' + d[18]
                op, high, low = map(finite, (d[2], d[4], d[5]))
            elif group == 'US':
                price, previous = finite(d[1]), finite(d[26])
                stamp = d[3]
                op, high, low = map(finite, (d[5], d[6], d[7]))
            else:
                price, previous = finite(d[3]), finite(d[2])
                stamp = d[30] + ' ' + d[31]
                op, high, low = map(finite, (d[1], d[4], d[5]))
            if price is None or (group != 'YIELD' and price <= 0):
                continue
            moment = datetime.fromisoformat(stamp)
            observed = (moment.replace(tzinfo=TZ) if moment.tzinfo is None else moment.astimezone(TZ)).isoformat()
            change = price - previous if previous is not None else None
            rows.append(dict(symbol=symbol, name=name, observed_at=observed, price=price,
                             previous_close=previous, open=op, high=high, low=low,
                             change_value=change, change_pct=change / previous * 100 if previous else None,
                             volume=None, amount=None))
        except (IndexError, ValueError, OverflowError, OSError):
            continue
    return rows


def collect(symbols=None):
    from . import data_sync
    from .data_sources import market
    config = data_sync.settings()
    if not config['network_enabled'] or not config['realtime_enabled']:
        return {'status': 'CANCELLED', 'rows': 0}
    instruments = [r for r in INSTRUMENTS if (symbols is None or r[0] in symbols)
                   and market_sessions.state_for(r[0])['poll']]
    if not instruments:
        return {'status': 'IDLE', 'rows': 0, 'requested': 0, 'received': 0, 'note': '该组市场休市，停止行情请求'}
    raw, path = fetch_raw(instruments)
    chosen = {r[0] for r in instruments}
    rows = [r for r in parse(raw) if r['symbol'] in chosen]
    with closing(connect()) as db, db:
        db.execute('''INSERT OR IGNORE INTO data_sources
            (code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
            VALUES(?,?,'market','public_http',35,1,'公开行情',?)''',
                   (SOURCE, '新浪全球指数与国债行情', HOMEPAGE))
        db.executemany('''INSERT OR IGNORE INTO assets(symbol,name,market,asset_type,currency,data_status)
            VALUES(?,?,?,'INDEX',?,'REALTIME_ONLY')''',
                       [(s,n,g,'USD' if g=='US' else 'HKD' if g=='HK' else 'CNY')
                        for s,n,g,_ in INSTRUMENTS if g!='YIELD'])
    if rows:
        market._write_quotes(rows, raw, SOURCE)
    missing = [r[0] for r in instruments if r[0] not in {v['symbol'] for v in rows}]
    return dict(status='PARTIAL' if missing else 'SUCCESS', rows=len(rows), received=len(rows),
                requested=len(instruments), missing_symbols=missing, raw_path=path)


def payload(db):
    """Read local quotes only. Daily fallback is explicitly labelled and dated."""
    indices, yields = [], []
    instant = market_sessions.now()
    for symbol, name, group, _ in INSTRUMENTS + CRYPTO:
        row = dict(symbol=symbol, name=name, market=group, asset_type=group if group in ('YIELD','CRYPTO') else 'INDEX',
                   unit='%' if group == 'YIELD' else 'USD' if group == 'CRYPTO' else 'POINT', price=None, change_pct=None,
                   trade_date=None, source=None, frequency=None)
        quote = db.execute('''SELECT q.price,q.change_pct,q.previous_close,q.observed_at AS trade_date,
            q.captured_at,ds.code AS source FROM quote_snapshots q JOIN data_sources ds ON ds.id=q.source_id
            WHERE q.asset_symbol=? ORDER BY q.observed_at DESC,
            CASE ds.code WHEN 'emquant' THEN 0 ELSE 1 END,q.captured_at DESC LIMIT 1''', (symbol,)).fetchone()
        if group == 'YIELD':
            try:
                daily = db.execute('''SELECT r.value AS price,r.data_date AS trade_date,ds.code AS source
                    FROM research_series_observations r JOIN data_sources ds ON ds.id=r.source_id
                    WHERE r.symbol=? ORDER BY r.data_date DESC,r.observed_at DESC LIMIT 1''', (symbol,)).fetchone()
            except Exception:
                daily = None
        else:
            daily = db.execute('''SELECT b.close AS price,b.trade_date,ds.code AS source,
                (b.close/(SELECT b2.close FROM market_daily_bars b2 WHERE b2.asset_symbol=b.asset_symbol
                    AND b2.source_id=b.source_id AND b2.adjust_mode='none' AND b2.trade_date<b.trade_date
                    ORDER BY b2.trade_date DESC LIMIT 1)-1)*100 AS change_pct
                FROM market_daily_bars b JOIN data_sources ds ON ds.id=b.source_id
                WHERE b.asset_symbol=? AND b.adjust_mode='none'
                ORDER BY b.trade_date DESC,b.captured_at DESC LIMIT 1''', (symbol,)).fetchone()
        if daily:
            row.update(dict(daily), frequency='daily')
        if quote and (not daily or quote['trade_date'][:10] >= daily['trade_date']):
            row.update(dict(quote), frequency='quote')
            if group == 'CRYPTO':
                row['change_basis'] = '24h' if row['source'] == CRYPTO_SOURCE else None
            if group not in ('YIELD','CRYPTO') and row['change_pct'] is None:
                # Some SDK ticks omit yesterday's close. Use a same-session
                # quote's reference close, then the preceding raw daily close.
                previous = db.execute('''SELECT previous_close FROM quote_snapshots
                    WHERE asset_symbol=? AND substr(observed_at,1,10)=? AND previous_close>0
                    ORDER BY observed_at DESC LIMIT 1''', (symbol, row['trade_date'][:10])).fetchone()
                if not previous:
                    previous = db.execute('''SELECT close FROM market_daily_bars WHERE asset_symbol=?
                        AND adjust_mode='none' AND trade_date<?
                        ORDER BY trade_date DESC,captured_at DESC LIMIT 1''', (symbol, row['trade_date'][:10])).fetchone()
                if previous and previous[0] > 0:
                    row['change_pct'] = (row['price'] / previous[0] - 1) * 100
        row['session'] = market_sessions.quote_state(symbol, row['trade_date'], instant=instant)
        (yields if group == 'YIELD' else indices).append(row)
    return {'markets': indices, 'bond_yields': yields, 'read_at': instant.astimezone(TZ).isoformat()}
