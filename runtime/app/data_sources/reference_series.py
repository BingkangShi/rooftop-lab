"""Free reference data with bounded requests and raw-first storage.

Yahoo and CNN are public website interfaces, not contracted APIs. Failures are
reported without retries or bypassing access controls. All historical responses
are current snapshots, not verified publication vintages.
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import math
import re
import time
from urllib.parse import quote
from xml.etree import ElementTree as ET

from ..db import connect
from ..persistence import persist_source_documents
from .. import data_sync as sync

YAHOO_TICKERS = {'USI.DJI':'^DJI','USI.GSPC':'^GSPC','USI.IXIC':'^IXIC','USI.NDX':'^NDX',
                 'USI.RUT':'^RUT','USI.SOX':'^SOX','USI.VIX':'^VIX','USI.MOVE':'^MOVE',
                 'FX.DXY':'DX-Y.NYB','FX.USDJPY':'USDJPY=X','FX.USDCNY':'USDCNY=X','FX.EURUSD':'EURUSD=X',
                 'COM.WTI':'CL=F','COM.BRENT':'BZ=F','COM.GOLD':'GC=F',
                 'COM.SILVER':'SI=F','COM.COPPER':'HG=F','COM.SOYBEAN':'ZS=F',
                 'US.NVDA':'NVDA','US.MSFT':'MSFT','US.AMZN':'AMZN','US.GOOGL':'GOOGL',
                 'US.META':'META','US.ORCL':'ORCL','US.TSM':'TSM','US.BABA':'BABA','US.SOXX':'SOXX'}
THS_CODES = {'THS.885916':'885916', 'THS.881157':'881157'}

SOURCES={
    'cnindex_components':('cnindex_components','国证指数（成分股日线量额）','https://www.cnindex.com.cn/'),
    'treasury':('us_treasury_public_xml','U.S. Treasury','https://home.treasury.gov/treasury-daily-interest-rate-xml-feed'),
    'chinabond':('pool_chinabond','中债国债收益率','https://yield.chinabond.com.cn/'),
    'csindex':('pool_csindex','中证指数','https://www.csindex.com.cn/'),
    'csindex_bse':('pool_csindex','中证指数（北证50备用）','https://www.csindex.com.cn/'),
    'em_index':('pool_em_index','东财公开指数行情','https://quote.eastmoney.com/center/hszs.html'),
    'yahoo_chart':('pool_yahoo_chart','Yahoo历史行情（非正式API）','https://finance.yahoo.com/'),
    'ths_index':('pool_ths_index','同花顺公开指数日线','https://q.10jqka.com.cn/'),
    'em_global_index':('pool_em_global_index','东财公开海外指数日线','https://quote.eastmoney.com/gb/zsHSTECH.html'),
    'sina_hk':('pool_sina_hk','新浪恒生科技指数日线','https://stock.finance.sina.com.cn/hkstock/quotes/hstech.html'),
    'sina_us':('pool_sina_us','新浪美股指数历史','https://stock.finance.sina.com.cn/usstock/quotes/.IXIC.html'),
    'coinbase':('pool_coinbase','Coinbase Exchange公开行情','https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles'),
    'cnn':('pool_cnn_fgi','CNN恐惧与贪婪（非正式API）','https://www.cnn.com/markets/fear-and-greed'),
}


def finite(value):
    if value is None or isinstance(value,bool):return None
    try:n=float(value)
    except (TypeError,ValueError):return None
    return n if math.isfinite(n) else None


def midnight(day):
    return datetime.combine(date.fromisoformat(day),datetime.min.time(),timezone.utc)


def request(spec):
    """One request per task (AKShare internals may vary); no model/trading calls."""
    from .sync_worker import allowed
    from scripts.collect_subjective_valuations import sdk_json_value
    allowed();p=spec['provider'];item=spec['instruments'][0]
    if p in ('chinabond','csindex','csindex_bse','em_index'):
        import akshare as ak
        params=dict(start_date=spec['start'].replace('-',''),end_date=spec['end'].replace('-',''))
        if p=='chinabond':frame=ak.bond_china_yield(**params)
        elif p in ('csindex','csindex_bse'):frame=ak.stock_zh_index_hist_csindex(symbol=item['symbol'].split('.')[1],**params)
        else:
            if item['symbol']!='BJSE.899050':raise ValueError('UNREGISTERED_INDEX')
            frame=ak.stock_zh_index_daily_em(symbol='bj899050',**params)
        return sync.dumps(sdk_json_value(frame.to_dict('records'))).encode(),SOURCES[p][2],'SDK_SERIALIZED_NOT_WIRE_BYTES'
    start=midnight(spec['start']);end=midnight(spec['end'])+timedelta(days=1)
    if p=='cnindex_components':
        from ..index_quantity import INDEXES,URL
        if len(spec['instruments'])!=1 or item['symbol'] not in INDEXES:raise ValueError('INDEX_IDENTITY_MISMATCH')
        url=URL;params=dict(indexCode=item['symbol'].split('.')[1],startDate=spec['start'],endDate=spec['end'],frequency='day')
    elif p=='sina_us':
        ticker={'USI.DJI':'.DJI','USI.GSPC':'.INX','USI.IXIC':'.IXIC'}[item['symbol']]
        url='https://finance.sina.com.cn/staticdata/us/'+ticker;params={}
    elif p=='sina_hk':
        if len(spec['instruments'])!=1 or item['symbol']!='HKI.HSTECH':raise ValueError('INDEX_IDENTITY_MISMATCH')
        url='https://finance.sina.com.cn/stock/hkstock/HSTECH/klc2_kl.js'
        params={'d':spec['end'].replace('-','_')}
    elif p=='treasury':
        url='https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml'
        params={'data':'daily_treasury_yield_curve','field_tdr_date_value':spec['start'][:4]}
    elif p=='coinbase':
        product={'CRYPTO.BTCUSD':'BTC-USD','CRYPTO.ETHUSD':'ETH-USD'}[item['symbol']]
        if (end-start).days>300:raise ValueError('CANDLE_REQUEST_TOO_LARGE')
        url=f'https://api.exchange.coinbase.com/products/{product}/candles'
        params={'granularity':86400,'start':start.isoformat(),'end':end.isoformat()}
    elif p=='yahoo_chart':
        ticker=YAHOO_TICKERS[item['symbol']]
        url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(ticker,safe='')
        params={'interval':'1d','period1':int(start.timestamp()),'period2':int(end.timestamp()),'events':'history'}
    elif p=='ths_index':
        if len(spec['instruments'])!=1 or spec['start'][:4]!=spec['end'][:4]:raise ValueError('THS_REQUIRES_SINGLE_SECURITY_YEAR')
        code=THS_CODES[item['symbol']]
        url=f"https://d.10jqka.com.cn/v4/line/bk_{code}/01/{spec['start'][:4]}.js";params={}
    elif p=='em_global_index':
        if len(spec['instruments'])!=1 or item['symbol']!='HKI.HSTECH':raise ValueError('INDEX_IDENTITY_MISMATCH')
        url='https://push2his.eastmoney.com/api/qt/stock/kline/get'
        params={'secid':'124.HSTECH','klt':'101','fqt':'0','beg':spec['start'].replace('-',''),
                'end':spec['end'].replace('-',''),'lmt':'2000','fields1':'f1,f2,f3,f4,f5,f6',
                'fields2':'f51,f52,f53,f54,f55,f56,f57,f58'}
    elif p=='cnn':
        url='https://production.dataviz.cnn.io/index/fearandgreed/graphdata/'+spec['start'];params={}
    else:raise ValueError('UNKNOWN_REFERENCE_PROVIDER')
    import requests
    started=time.monotonic()
    with requests.get(url,params=params,headers={'User-Agent':'RoofTopInvestmentHarness/1.0 (personal research)',
                      'Referer':SOURCES[p][2]},timeout=(8,20),stream=True,allow_redirects=False) as response:
        if response.status_code!=200:raise ValueError('REFERENCE_HTTP_'+str(response.status_code))
        chunks=[];size=0
        for chunk in response.iter_content(65536):
            size+=len(chunk)
            if size>8_000_000 or time.monotonic()-started>40:raise ValueError('RESPONSE_SIZE_OR_TIME_LIMIT')
            chunks.append(chunk)
        return b''.join(chunks),response.url,'EXACT_RESPONSE_BYTES'


def parse(raw,spec):
    """Return real OHLC rows and separately typed scalar observations."""
    p=spec['provider'];items=spec['instruments'];bars=[];values=[]
    if p=='cnindex_components':
        from ..index_quantity import parse_daily
        return parse_daily(raw,spec),[]
    def value(item,d,v):
        n=finite(v)
        if not spec['start']<=d<=spec['end'] or n is None:return
        date.fromisoformat(d)
        if item['asset_type']=='SENTIMENT' and not 0<=n<=100:raise ValueError('INVALID_SENTIMENT_SCORE')
        if item['unit']=='POINT' and n<=0:return
        values.append((item['symbol'],d,n,item['unit']))
    def bar(item,d,o,h,l,c,v=None):
        if not spec['start']<=d<=spec['end']:return
        prices=[finite(x) for x in (o,h,l,c)]
        # Missing OHLC excludes the row.
        if any(x is None for x in prices):return
        bars.append(dict(symbol=item['symbol'],eob=d,open=prices[0],high=prices[1],low=prices[2],close=prices[3],volume=finite(v),amount=None))
    if p=='treasury':
        from scripts.collect_subjective_us_yields import ATOM,META,DATA,NOMINAL
        text=raw.decode('utf-8-sig')
        if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper() or '\x00' in text:raise ValueError('UNSAFE_XML')
        root=ET.fromstring(text)
        if root.tag!='{'+ATOM+'}feed':raise ValueError('INVALID_TREASURY_FEED')
        if any(r.get('rel')=='next' for r in root.findall('{'+ATOM+'}link')):raise ValueError('UNEXPECTED_XML_PAGINATION')
        for entry in root.findall('{'+ATOM+'}entry'):
            props=entry.find('{'+ATOM+'}content/{'+META+'}properties')
            if props is None:raise ValueError('MISSING_CURVE_PROPERTIES')
            fields={e.tag.removeprefix('{'+DATA+'}'):(None if e.get('{'+META+'}null')=='true' else e.text) for e in props}
            if 'BC_10YEAR' not in fields or any(k.startswith('TC_') for k in fields):raise ValueError('WRONG_TREASURY_CURVE')
            d=str(fields['NEW_DATE'])[:10]
            yields={tenor:fields.get(key) for key,tenor in NOMINAL.items()}
            for item in items:value(item,d,yields.get(item['symbol'].split('.')[1]))
    elif p=='ths_index':
        item=items[0];code=THS_CODES[item['symbol']];year=spec['start'][:4]
        if len(items)!=1 or year!=spec['end'][:4]:raise ValueError('THS_REQUIRES_SINGLE_SECURITY_YEAR')
        wrapper=f'quotebridge_v4_line_bk_{code}_01_{year}'
        match=re.fullmatch(r'\s*'+re.escape(wrapper)+r'\((\{.*\})\);?\s*',raw.decode('utf-8-sig'),re.S)
        if not match:raise ValueError('THS_IDENTITY_OR_PAYLOAD_MISMATCH')
        payload=json.loads(match[1])
        for record in payload['data'].split(';'):
            if not record:continue
            fields=record.split(',')
            if len(fields)<7 or not re.fullmatch(r'\d{8}',fields[0]):raise ValueError('INVALID_THS_RECORD')
            d=datetime.strptime(fields[0],'%Y%m%d').date().isoformat()
            if d[:4]!=year:raise ValueError('THS_YEAR_MISMATCH')
            bar(item,d,*fields[1:5])
        # Keep index quantities in raw storage until their units are mapped.
    elif p=='sina_hk':
        import py_mini_racer
        from akshare.index.index_stock_hk import hk_js_decode
        if len(items)!=1 or items[0]['symbol']!='HKI.HSTECH':raise ValueError('INDEX_IDENTITY_MISMATCH')
        # Only extract the known variable's encoded string and optional
        # checksum comment. Never execute downloaded JavaScript.
        match=re.fullmatch(r'\s*var\s+KLC_K2_HSTECH\s*=\s*"([A-Za-z0-9+/=]+)"\s*;?\s*(?:/\*\s*[A-Za-z0-9+/=\s]+\*/\s*)?',raw.decode('utf-8-sig'))
        if not match:raise ValueError('INVALID_SINA_HK_PAYLOAD')
        js=py_mini_racer.MiniRacer();js.eval(hk_js_decode)
        records=js.call('d',match[1])
        for r in records:
            d=datetime.fromtimestamp(r['date']/1000,timezone.utc).date().isoformat() if isinstance(r['date'],(float,int)) else str(r['date'])[:10]
            # HSTECH is quoted to .01 points. Sina float32 close can decode as
            # 3854.31006 against high 3854.31; use quote precision, not clamping.
            prices=[finite(r.get(k)) for k in ('open','high','low','close')]
            bar(items[0],d,*[round(v,2) if v is not None else None for v in prices])
    elif p=='sina_us':
        # Reuse AKShare's fixed decoder, never eval JavaScript from the response.
        import py_mini_racer
        from akshare.stock.cons import zh_js_decode
        match=re.fullmatch(r'\s*var\s+[\w$]+\s*=\s*"([A-Za-z0-9+/=]+)"\s*;?\s*',raw.decode('utf-8-sig'))
        if not match:raise ValueError('INVALID_SINA_INDEX_PAYLOAD')
        js=py_mini_racer.MiniRacer();js.eval(zh_js_decode)
        records=js.call('d',match[1])
        for r in records:
            day=datetime.fromtimestamp(r['date']/1000,timezone.utc).date().isoformat() if isinstance(r['date'],(float,int)) else str(r['date'])[:10]
            bar(items[0],day,*[r.get(k) for k in ('open','high','low','close')],r.get('volume'))
    else:
        payload=json.loads(raw);item=items[0]
        if p=='chinabond':
            for r in payload:
                # A missing identity must not mix policy-bank/corporate curves.
                if str(r.get('曲线名称','')).strip()!='中债国债收益率曲线':continue
                for item in items:
                    tenor=item['symbol'].split('.')[1].replace('M','月').replace('Y','年')
                    value(item,str(r['日期'])[:10],r.get(tenor))
        elif p in ('csindex','csindex_bse'):
            for r in payload:
                if str(r.get('指数代码','')).strip()!=item['symbol'].split('.')[1]:raise ValueError('INDEX_IDENTITY_MISMATCH')
                if p=='csindex_bse':
                    if item['symbol']!='BJSE.899050':raise ValueError('UNREGISTERED_BSE_INDEX')
                    bar(item,str(r['日期'])[:10],*[r.get(k) for k in ('开盘','最高','最低','收盘')])
                else:value(item,str(r['日期'])[:10],r.get('收盘'))
        elif p=='em_index':
            for r in payload:
                bar(item,str(r['date'])[:10],*[r.get(k) for k in ('open','high','low','close')])
                # Volume units in public index APIs are provider-dependent;
                # retain raw rather than silently label index lots as shares.
        elif p=='em_global_index':
            data=payload.get('data')
            if (item['symbol']!='HKI.HSTECH' or not isinstance(data,dict) or data.get('code')!='HSTECH'
                    or data.get('market')!=124 or data.get('name')!='恒生科技指数'):
                raise ValueError('INDEX_IDENTITY_MISMATCH')
            for record in data.get('klines') or []:
                fields=record.split(',')
                if len(fields)<5:raise ValueError('INVALID_GLOBAL_INDEX_RECORD')
                bar(item,fields[0],fields[1],fields[3],fields[4],fields[2])
        elif p=='cnn':
            # The latest point may repeat a historical day, with an intraday
            # timestamp. Keep the latest observation of that day, not two rows.
            daily={}
            for r in payload['fear_and_greed_historical']['data']:
                stamp=float(r['x']);d=datetime.fromtimestamp(stamp/1000,timezone.utc).date().isoformat()
                old=daily.get(d)
                if old and old['x']==r['x'] and old['y']!=r['y']:raise ValueError('CONFLICTING_SENTIMENT_TIMESTAMP')
                if old is None or stamp>=float(old['x']):daily[d]=r
            for d,r in sorted(daily.items()):value(item,d,r['y'])
        elif p=='coinbase':
            for r in payload:
                d=datetime.fromtimestamp(r[0],timezone.utc).date().isoformat()
                bar(item,d,r[3],r[2],r[1],r[4],r[5])
        elif p=='yahoo_chart':
            result=payload['chart']['result'][0]
            if result['meta']['symbol']!=YAHOO_TICKERS[item['symbol']]:raise ValueError('INDEX_IDENTITY_MISMATCH')
            if item['symbol'] in ('US.BABA','FX.DXY'):
                expected_kind='EQUITY' if item['symbol']=='US.BABA' else 'INDEX'
                if result['meta'].get('instrumentType')!=expected_kind or result['meta'].get('currency')!='USD':
                    raise ValueError('REFERENCE_TYPE_OR_CURRENCY_MISMATCH')
            q=result['indicators']['quote'][0]
            for i,t in enumerate(result.get('timestamp',[])):
                d=datetime.fromtimestamp(t,timezone.utc).date().isoformat()
                bar(item,d,*[q[k][i] for k in ('open','high','low','close')],q.get('volume',[None]*len(result['timestamp']))[i])
    keys=[(r[0],r[1]) for r in values]
    if len(set(keys))!=len(keys):raise ValueError('DUPLICATE_REFERENCE_DATE')
    return bars,values


def perform(spec,task_id):
    if spec['provider']=='em_global_index' and spec['instruments'][0]['symbol']=='HKI.HSTECH':
        try:
            result=_perform(spec,task_id)
            if result['status']=='SUCCESS':return result
            reason=result['status']
        except PermissionError:raise
        except Exception as exc:reason=type(exc).__name__
        result=_perform({**spec,'provider':'sina_hk'},str(task_id)+'-sina-hk')
        return {**result,'fallback_from':'em_global_index','primary_status':reason,'actual_provider':'sina_hk'}
    if spec['provider']=='yahoo_chart' and spec['instruments'][0]['symbol'] in ('USI.DJI','USI.GSPC','USI.IXIC'):
        try:
            result=_perform(spec,task_id)
            if result['status']=='SUCCESS':return result
            reason=result['status']
        except PermissionError:raise
        except Exception as exc:reason=type(exc).__name__
        result=_perform({**spec,'provider':'sina_us'},str(task_id)+'-sina')
        return {**result,'fallback_from':'yahoo_chart','primary_status':reason,'actual_provider':'sina_us'}
    if spec['provider']=='em_index' and spec['instruments'][0]['symbol']=='BJSE.899050':
        try:
            result=_perform(spec,task_id)
            if result['status']=='SUCCESS':return result
            reason=result['status']
        except PermissionError:raise
        except Exception as exc:reason=type(exc).__name__
        result=_perform({**spec,'provider':'csindex_bse'},task_id)
        return {**result,'fallback_from':'em_index','primary_status':reason,'actual_provider':'csindex_bse'}
    return _perform(spec,task_id)


def _perform(spec,task_id):
    from .sync_worker import normalize,allowed
    allowed();p=spec['provider'];source,name,homepage=SOURCES[p]
    raw,url,raw_kind=request(spec)
    with closing(connect()) as db,db:
        db.execute('''INSERT OR IGNORE INTO data_sources(code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
            VALUES(?,?,'reference','public_http',60,0,?,?)''',(source,name,'Free public research; historical vintage unverified.',homepage))
    stamp=sync.now()
    stored=persist_source_documents(source,'platform_reference_sync',str(task_id),[{
        'document_type':'platform_reference_sync','source_item_id':'reference-task-'+str(task_id),
        'title':name,'source_url':url,'body':'参考序列原始响应；待解析。',
        'observed_at':stamp,'metadata':{'spec':spec,'raw_kind':raw_kind,'historical_vintage_verified':False}}],raw,initialize_database=False)
    bars,values=parse(raw,spec)
    if p in ('coinbase','yahoo_chart','sina_us','sina_hk','em_index','csindex_bse','cnindex_components','ths_index','em_global_index'):
        normalized_spec={**spec,'source':source}
        if p=='cnindex_components':normalized_spec['cursor_dataset']='daily_cnindex_components'
        result=normalize(bars,normalized_spec,stored,stamp)
        if p=='sina_hk':result.update(price_decimals=2,note='恒生科技指数价格统一到0.01点，去除解码浮点尾差；原始响应完整保留。')
        return result
    with closing(connect()) as db,db:
        sid=db.execute('SELECT id FROM data_sources WHERE code=?',(source,)).fetchone()[0]
        db.executemany('INSERT OR REPLACE INTO research_series_observations VALUES(?,?,?,?,?,?,?)',
                       [(*r,sid,stamp,stored['raw_path']) for r in values])
        for symbol in {r[0] for r in values}:
            db.execute('INSERT INTO market_sync_cursors VALUES(?,?,?,?) ON CONFLICT(symbol,dataset) DO UPDATE SET through_date=MAX(through_date,excluded.through_date),updated_at=excluded.updated_at',
                (symbol,'daily',max(r[1] for r in values if r[0]==symbol),stamp))
    missing=sorted({r['symbol'] for r in spec['instruments']}-{r[0] for r in values})
    return dict(status='EMPTY' if not values else ('PARTIAL' if missing else 'SUCCESS'),rows=len(values),
                missing_symbols=missing,raw_path=stored['raw_path'],coverage_complete=False,
                historical_vintage_verified=False,note='日频参考值；非OHLC、非债券投资收益，非原始发布版本')
