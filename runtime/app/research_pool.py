"""Explicit, editable update universe. Catalogue and archived prices are not membership.

CLI changes metadata only; never downloads data or touches positions/history.
"""
from collections import Counter
from contextlib import closing
import argparse
import json

from .db import connect

SCHEMA = '''
CREATE TABLE IF NOT EXISTS research_pool(symbol TEXT PRIMARY KEY, item_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_pool_meta(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS research_pool_audit(id INTEGER PRIMARY KEY, changed_at TEXT NOT NULL,
 action TEXT NOT NULL, symbol TEXT NOT NULL, item_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_series_observations(symbol TEXT NOT NULL, data_date TEXT NOT NULL,
 value REAL NOT NULL, unit TEXT NOT NULL, source_id INTEGER NOT NULL, observed_at TEXT NOT NULL,
 raw_path TEXT NOT NULL, PRIMARY KEY(symbol,data_date,source_id));
'''


def seed():
    output=[]
    def add(group, kind, pairs, provider='emquant', unit='CNY', exposure=None):
        for code,name in pairs:
            symbol=code if '.' in code else ('SHSE.' if code[0] in '569' else 'SZSE.')+code
            local=code if '.' not in code else code
            if kind=='INDEX' and symbol.startswith(('SHSE.','SZSE.')):
                local=symbol.split('.')[1]+('.SH' if symbol.startswith('SHSE') else '.SZ')
            output.append(dict(symbol=symbol,local_symbol=local,name=name,asset_type=kind,
                group=group,provider=provider,unit=unit,exposure_group=exposure or group,
                realtime=provider=='emquant',capability='日线/适用估值与交易状态/适用前复权' if provider=='emquant' else '日频；待手动联网验收'))
    add('宽基资金观察','ETF',[('510300','沪深300ETF华泰柏瑞'),('510050','上证50ETF华夏'),('510500','中证500ETF南方'),('512100','中证1000ETF南方')])
    add('科技','ETF',[('512760','芯片ETF国泰'),('588200','科创芯片ETF嘉实'),('159559','机器人ETF景顺'),('159516','半导体设备ETF国泰'),('515230','软件ETF国泰')])
    add('有色与黄金股','ETF',[('516650','有色金属ETF华夏'),('517400','黄金股ETF国泰')])
    add('有色与黄金股','EQUITY',[('601600','中国铝业'),('601899','紫金矿业'),('600111','北方稀土')])
    add('银行','ETF',[('512800','银行ETF华宝')])
    add('银行','EQUITY',[('601398','工商银行'),('601288','农业银行'),('601988','中国银行'),('601939','建设银行'),('601328','交通银行'),('601658','邮储银行'),('600036','招商银行'),('601998','中信银行'),('601166','兴业银行'),('000001','平安银行')])
    add('保险','EQUITY',[('601318','中国平安'),('601628','中国人寿'),('601601','中国太保'),('601336','新华保险'),('601319','中国人保')])
    add('煤炭与红利','ETF',[('515220','煤炭ETF国泰'),('512890','红利低波ETF华泰柏瑞')])
    add('煤炭与红利','EQUITY',[('601088','中国神华')])
    add('石油与实物黄金','EQUITY',[('601857','中国石油'),('600028','中国石化'),('600938','中国海油')])
    add('石油与实物黄金','ETF',[('159937','黄金ETF博时')])
    add('传媒与食品','ETF',[('512980','传媒ETF广发'),('515840','食品ETF南方')])
    add('债基观察','ETF',[('511260','十年国债ETF国泰')])
    add('债基观察','FUND',[('FUND.010353','南方崇元纯债债券A')],'fund_nav')
    add('小盘风格观察（非纯微盘）','FUND',[('FUND.002236','大成360互联网+大数据100A'),('FUND.003359','大成360互联网+大数据100C')],'fund_nav',exposure='CSI.930734')
    add('小盘风格观察（非纯微盘）','INDEX',[('CSI.930734','中证360互联网+大数据100')],'csindex','POINT',exposure='CSI.930734')
    add('境内大盘指数','INDEX',[('SHSE.000001','上证指数'),('SZSE.399001','深证成指'),('SHSE.000688','科创50'),('SZSE.399006','创业板指')],unit='POINT')
    add('境内大盘指数','INDEX',[('BJSE.899050','北证50')],'em_index','POINT')
    add('海外大盘指数','INDEX',[('USI.DJI','道琼斯工业平均'),('USI.GSPC','标普500'),('USI.IXIC','纳斯达克综合'),('USI.RUT','罗素2000')],'yahoo_chart','POINT')
    add('跨市场参考','INDEX',[('USI.SOX','费城半导体指数')],'yahoo_chart','POINT')
    add('跨市场参考','SENTIMENT',[('CNN.FGI','CNN美股恐惧与贪婪指数')],'cnn','SCORE_0_100')
    add('跨市场参考','CRYPTO',[('CRYPTO.BTCUSD','比特币 BTC/USD'),('CRYPTO.ETHUSD','以太坊 ETH/USD')],'coinbase','USD')
    for country,provider,tenors in [('CN','chinabond',['3M','1Y','5Y','10Y','30Y']),('US','treasury',['3M','1Y','2Y','5Y','10Y','30Y'])]:
        add(('中国' if country=='CN' else '美国')+'国债收益率','YIELD',
            [(country+'GB.'+t,('中国' if country=='CN' else '美国')+'国债 '+t) for t in tenors],provider,'PERCENT_PER_ANNUM')
    return output


def ensure(db):
    db.executescript(SCHEMA)
    # This marker must survive even an intentionally empty pool.
    if not db.execute('SELECT 1 FROM research_pool_meta WHERE id=1').fetchone():
        db.executemany('INSERT INTO research_pool VALUES(?,?)',[(r['symbol'],json.dumps(r,ensure_ascii=False)) for r in seed()])
        db.execute('INSERT INTO research_pool_meta VALUES(1,1)')
    for r in db.execute('SELECT item_json FROM research_pool').fetchall():register_asset(db,json.loads(r[0]))


def registered_items():
    """Supported additions, without automatically enlarging anyone's update pool."""
    additions = [
        ('US.BABA', '阿里巴巴（美股）', 'EQUITY', 'yahoo_chart', 'US', 'USD', 'USD', ['BABA']),
        ('HKI.HSTECH', '恒生科技指数', 'INDEX', 'em_global_index', 'HK', 'HKD', 'POINT', ['HS2083', 'THS.HS2083', 'HSTECH']),
        ('FX.DXY', '美元指数', 'INDEX', 'yahoo_chart', 'US', 'USD', 'POINT', ['USDIND', 'THS.USDIND', 'DX-Y.NYB']),
        ('THS.885916', '同花顺漂亮100', 'INDEX', 'ths_index', 'CN', 'CNY', 'POINT', ['885916']),
        ('THS.881157', '同花顺证券行业指数', 'INDEX', 'ths_index', 'CN', 'CNY', 'POINT', ['881157']),
    ]
    return seed() + [dict(symbol=s, local_symbol=s, name=n, asset_type=k, provider=p,
                         market=m, currency=c, unit=u, aliases=a, group='同花顺自选导入',
                         exposure_group=s, realtime=False, capability='公开日线；非实时，分钟暂不提供')
                     for s,n,k,p,m,c,u,a in additions]


def register_asset(db,row):
    market=row.get('market') or ('US' if row['symbol'].startswith(('US.','USI.','USGB.','CNN.')) else ('GLOBAL' if row['asset_type']=='CRYPTO' else 'CN'))
    currency=row.get('currency') or ('USD' if market in ('US','GLOBAL') else 'CNY')
    db.execute('''INSERT OR IGNORE INTO assets(symbol,name,market,asset_type,currency,data_status)
        VALUES(?,?,?,?,?,'PENDING')''',(row['local_symbol'],row['name'],market,row['asset_type'],currency))


def items():
    from .db import connect as _default_connect
    if connect is _default_connect:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled():
            on_demand_remote.ensure_market_basics_hydrated()
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='research_pool'").fetchone():
            return []
        return [json.loads(r[0]) for r in db.execute('SELECT item_json FROM research_pool ORDER BY rowid')]


def coverage(rows):
    """Cheap indexed local counts; a count is never a completeness claim."""
    output={}
    with closing(connect()) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for item in rows:
            if item['provider']=='fund_nav':
                if 'fund_nav_observations' not in tables:
                    output[item['symbol']]=dict(rows=0,first=None,last=None);continue
                sql='SELECT COUNT(DISTINCT nav_date),MIN(nav_date),MAX(nav_date) FROM fund_nav_observations WHERE symbol=?';key=item['symbol']
            elif item['provider'] in ('treasury','chinabond','cnn','csindex'):
                sql='SELECT COUNT(DISTINCT data_date),MIN(data_date),MAX(data_date) FROM research_series_observations WHERE symbol=?';key=item['symbol']
            else:
                sql="SELECT COUNT(DISTINCT trade_date),MIN(trade_date),MAX(trade_date) FROM market_daily_bars WHERE asset_symbol=? AND adjust_mode='none'";key=item['local_symbol']
            n,first,last=db.execute(sql,(key,)).fetchone()
            output[item['symbol']]=dict(rows=n,first=first,last=last)
    return output


def make_item(payload):
    from .data_sync import identity
    kind=payload.get('asset_type','EQUITY')
    symbol,local=identity(payload.get('symbol',''),kind)
    known=next((r for r in registered_items() if r['symbol']==symbol),None)
    if known:
        if known['asset_type']!=kind:raise ValueError('代码与资产类型不匹配')
        row=dict(known)
    else:
        if kind in ('CRYPTO','YIELD','SENTIMENT') or symbol.startswith(('USI.','CSI.')):
            raise ValueError('该参考序列尚无已登记适配器；请先添加并测试数据源')
        if symbol.startswith('US.'):
            row=dict(symbol=symbol,local_symbol=local,asset_type=kind,provider='yahoo_chart',
                     market='US',currency='USD',unit='USD',realtime=False,
                     exposure_group=symbol,capability='公开日线；非实时，分钟暂不提供')
        else:
            row=dict(symbol=symbol,local_symbol=local,asset_type=kind,provider='fund_nav' if kind=='FUND' else 'emquant',
                     realtime=kind!='FUND',unit='POINT' if kind=='INDEX' else 'CNY',exposure_group=symbol,capability='待手动联网验收')
    row['name']=str(payload.get('name') or row.get('name') or symbol).strip()[:100]
    row['group']=str(payload.get('group') or row.get('group') or '自定义').strip()[:60]
    return row


LAST_ONBOARDING: dict | None = None


def change_with_onboarding(payload):
    global LAST_ONBOARDING
    from .data_sync import now, invalidate_status_cache
    action=payload.get('action','add')
    if action not in ('add','remove'):raise ValueError('未知研究池操作')
    row=make_item(payload) if action=='add' else None
    symbol=row['symbol'] if row else str(payload.get('symbol','')).strip().upper()
    if not row and '.' not in symbol:
        from .data_sync import identity
        symbol=identity(symbol,payload.get('asset_type','EQUITY'))[0]
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM market_sync_jobs WHERE status IN ('QUEUED','PLANNING','RUNNING')").fetchone():
            raise ValueError('请先停止本次批量更新，待停止后再修改研究池，避免更新范围中途改变')
        previous=db.execute('SELECT item_json FROM research_pool WHERE symbol=?',(symbol,)).fetchone()
        if row:
            registered=db.execute('SELECT asset_type FROM assets WHERE symbol=?',(row['local_symbol'],)).fetchone()
            if registered and registered[0]!=row['asset_type']:
                raise ValueError('类型与本地已登记标的不一致，请使用正确类型')
            if not previous and db.execute('SELECT count(*) FROM research_pool').fetchone()[0]>=200:
                raise ValueError('研究池上限200个，请先移除不需要的标的')
            encoded=json.dumps(row,ensure_ascii=False)
            db.execute('INSERT OR REPLACE INTO research_pool VALUES(?,?)',(symbol,encoded))
            register_asset(db,row)
        else:
            if previous is None:raise ValueError('该代码不在研究池中；请使用 list 查看完整代码')
            encoded=previous[0] if previous else '{}'
            db.execute('DELETE FROM research_pool WHERE symbol=?',(symbol,))
            db.execute('DELETE FROM market_watchlist WHERE symbol=?',(symbol,))
        db.execute('INSERT INTO research_pool_audit(changed_at,action,symbol,item_json) VALUES(?,?,?,?)',(now(),action,symbol,encoded))
        db.execute('UPDATE research_pool_meta SET version=version+1 WHERE id=1')
    onboard_info = None
    if action == 'add' and row is not None:
        from . import on_demand_remote
        from .data_backend_client import BackendError
        try:
            onboard_info = on_demand_remote.onboard_research_pool_item(dict(row))
        except BackendError as exc:
            onboard_info = {
                'onboarded': False,
                'reason': 'backend_error',
                'error': str(exc),
                'code': getattr(exc, 'code', ''),
            }
        except Exception as exc:
            onboard_info = {'onboarded': False, 'reason': 'error', 'error': str(exc)}
        LAST_ONBOARDING = onboard_info
    invalidate_status_cache()
    return items(), onboard_info


def change(payload):
    rows, _ = change_with_onboarding(payload)
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['list','add','remove'])
    parser.add_argument('symbol',nargs='?')
    parser.add_argument('--type',dest='asset_type',default='EQUITY')
    parser.add_argument('--name');parser.add_argument('--group')
    args=parser.parse_args()
    if args.action!='list' and not args.symbol:parser.error('增删操作需要代码')
    rows=items() if args.action=='list' else change(vars(args))
    result={'count':len(rows),'by_type':dict(Counter(r['asset_type'] for r in rows))}
    result.update({'items':rows} if args.action=='list' else {'action':args.action,'symbol':args.symbol,'downloads_started':False})
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
