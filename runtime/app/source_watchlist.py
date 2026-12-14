"""User-selected free research feeds, shared by GUI and download workers."""
import json
from contextlib import closing
from datetime import datetime, timezone

from .db import connect
from .source_taxonomy import CATEGORIES, classify, catalog_rows

CATALOG = {
    'em_research': dict(name='东方财富券商研报', kind='研报', region='domestic', url='https://data.eastmoney.com/report/', coverage='最新研报标题、机构、日期及原文 PDF 链接'),
    'em_fund_announcements': dict(name='东方财富基金公告', kind='公告', region='domestic', url='https://fundf10.eastmoney.com/', coverage='自选 ETF、场外基金的定期报告公告'),
    'eastmoney_roll': dict(name='东方财富财经要闻', kind='新闻', region='domestic', url='https://finance.eastmoney.com/a/cywjh.html', coverage='最新20条新闻摘要、发布时间、链接；每批补齐前3篇正文'),
    'sina_news': dict(name='新浪财经快讯', kind='新闻', region='domestic', url='https://finance.sina.com.cn/7x24/', coverage='最新快讯正文、发布时间与原文链接'),
    'ths_news': dict(name='同花顺财经快讯', kind='新闻', region='domestic', url='https://news.10jqka.com.cn/realtimenews.html', coverage='最新快讯标题、摘要、发布时间与原文链接'),
    'jin10_news': dict(name='金十公开快讯', kind='新闻', region='domestic', url='https://www.jin10.com/', coverage='公开最新快讯正文与发布时间；不请求 VIP 历史'),
    'xueqiu_news': dict(name='雪球快讯', kind='新闻', region='domestic', url='https://xueqiu.com/', coverage='最新快讯；登录失效时提示重新登录'),
    'wscn_calendar': dict(name='华尔街见闻财经日历', kind='宏观日历', region='domestic', url='https://wallstreetcn.com/calendar', coverage='经济事件、公布值、预期值、前值与修订值'),
    'goldman_public': dict(name='高盛公开研究', kind='投行研究', region='overseas', url='https://www.goldmansachs.com/insights/goldman-sachs-research', coverage='官网公开研究文章正文与 PDF 链接'),
    'jpmorgan_public': dict(name='摩根大通公开研究', kind='投行研究', region='overseas', url='https://www.jpmorgan.com/insights/research', coverage='Global Research 公开市场展望正文'),
    'morganstanley_public': dict(name='摩根士丹利公开研究', kind='投行研究', region='overseas', url='https://www.morganstanley.com/insights', coverage='官网公开研究文章正文'),
    'bilibili': dict(name='哔哩哔哩公开内容', kind='社交', region='domestic', url='https://space.bilibili.com/3706972811561025', coverage='土豆看财报：公开动态、图文和视频目录；视频正文单独转写'),
    'x_official': dict(name='X', kind='社交', region='overseas', url='https://x.com/', blocked='现有适配依赖付费官方 API；未加入'),
    'sec_edgar': dict(name='SEC EDGAR', kind='公告', region='overseas', url='https://www.sec.gov/edgar/search/', blocked='尚未配置采集身份和目标公司 CIK 名单'),
}


def now():
    return datetime.now(timezone.utc).isoformat()


def setup():
    with closing(connect()) as db, db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS research_source_watchlist(source_key TEXT PRIMARY KEY, added_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_source_checks(source_key TEXT PRIMARY KEY, checked_at TEXT NOT NULL,
            status TEXT NOT NULL, result_json TEXT NOT NULL);
        ''')
        for key, item in CATALOG.items():
            if item.get('blocked'): continue
            db.execute('''INSERT OR IGNORE INTO data_sources
                (code,name,source_kind,access_mode,priority,license_note,homepage)
                VALUES(?,?,'research','public',80,'免费公开页面；保存原文链接',?)''',
                       (key, item['name'], item['url']))


def selected_keys(db=None):
    if db is not None:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='research_source_watchlist'").fetchone()
        return {r[0] for r in db.execute('SELECT source_key FROM research_source_watchlist') if r[0] in CATALOG} if exists else set()
    with closing(connect()) as conn:
        return selected_keys(conn)


def payload():
    with closing(connect()) as db:
        selected = selected_keys(db)
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='research_source_checks'").fetchone()
        checks = {r['source_key']: dict(r) for r in db.execute('SELECT * FROM research_source_checks')} if exists else {}
    rows = []
    for key, item in CATALOG.items():
        check = checks.get(key, {})
        result = json.loads(check.get('result_json', '{}'))
        rows.append(dict(key=key, **item, **classify(key, item['kind']), selected=key in selected,
                         available=not item.get('blocked') and check.get('status') == 'SUCCESS',
                         checked_at=check.get('checked_at'), last_status=check.get('status'),
                         rows=result.get('rows'), error=result.get('error')))
    from .data_sync import settings
    config = settings()
    with closing(connect()) as db:
        catalog = catalog_rows(db, rows)
    return {'sources': rows, 'selected_count': len(selected),
            'categories': list(CATEGORIES), 'catalog': catalog,
            'news_enabled': config['news_enabled'], 'news_poll_seconds': config['news_poll_seconds']}


def change(key, enabled):
    if key not in CATALOG: raise ValueError('信源不存在')
    with closing(connect()) as db, db:
        if enabled:
            check = db.execute('SELECT status FROM research_source_checks WHERE source_key=?', (key,)).fetchone()
            if CATALOG[key].get('blocked') or not check or check[0] != 'SUCCESS':
                raise ValueError('该信源尚未通过免费访问检测，不能加入')
            db.execute('INSERT OR IGNORE INTO research_source_watchlist VALUES(?,?)', (key, now()))
        else:
            db.execute('DELETE FROM research_source_watchlist WHERE source_key=?', (key,))
    return {'key': key, 'selected': bool(enabled)}


def tasks(region='all'):
    from . import data_sync
    stamp = datetime.now(data_sync.TZ).date().isoformat()
    output = []
    for key in sorted(selected_keys()):
        item = CATALOG.get(key)
        if not item or item.get('blocked') or region not in ('all', item['region']): continue
        targets = [None]
        if key == 'em_fund_announcements':
            targets = [r for r in data_sync.watchlist() if r['asset_type'] in ('ETF', 'FUND')
                       and r['symbol'].startswith(('SHSE.', 'SZSE.', 'FUND.'))]
        for target in targets:
            code = target['symbol'].split('.')[-1] if target else None
            output.append(dict(dataset='source_documents', provider='source_watchlist', source_key=key,
                               symbol=code, start=stamp, end=stamp,
                               instruments=[dict(symbol='SOURCE.' + key + ('.' + code if code else ''),
                                                 local_symbol=key, name=item['name'] + (' · ' + target['name'] if target else ''),
                                                 asset_type='SOURCE')]))
    return output


def collect(key, symbol=None, *, probe=False):
    from .data_sources.sync_worker import allowed
    from .data_sources.source_documents import collect as fetch
    if key not in CATALOG or CATALOG[key].get('blocked'):
        return dict(status='FAILED', rows=0, error='该信源未开放免费采集')
    if not probe and key not in selected_keys():
        return dict(status='SUCCESS', rows=0, skipped=True, note='已移出自选信源，跳过请求')
    allowed()
    try:
        result = fetch(key, symbol=symbol, probe=probe)
    except Exception as exc:
        message = str(exc)
        safe = message if message.startswith(('RESEARCH_', 'SOURCE_', 'NEWS_', 'MACRO_')) and len(message) < 100 else type(exc).__name__
        result = dict(status='FAILED', rows=0, error=safe)
    if result.get('status') != 'SUCCESS' and not result.get('error'):
        result['error'] = '未取得可解析内容'
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO research_source_checks VALUES(?,?,?,?)',
                   (key, now(), result['status'], json.dumps(result, ensure_ascii=False)))
    return result
