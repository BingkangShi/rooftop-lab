"""Content-based source labels; independent of subscriptions and scheduling."""

CATEGORIES = (
    dict(key='market', label='行情数据', description='价格、K线、成交量、指数及市场交易数据'),
    dict(key='macro', label='宏观与利率', description='经济指标、政策日历、国债收益率及市场情绪指标'),
    dict(key='filings', label='财报与公告', description='公司、基金和监管机构发布的财务报告与正式披露'),
    dict(key='research', label='研报', description='券商、投行和研究机构的分析报告与市场展望'),
    dict(key='news', label='财经新闻', description='媒体报道、财经快讯和新闻检索'),
    dict(key='social', label='社交网络', description='社交平台公开帖子、视频、评论及创作者内容'),
)
LABELS = {r['key']: r['label'] for r in CATEGORIES} | {'system': '系统记录', 'other': '其他资料'}
RETIRED_CODES = frozenset({'eastmoney_search'})
OVERSEAS_CODES = frozenset({'pool_yahoo_chart', 'pool_coinbase', 'pool_cnn_fgi',
    'us_treasury_public_xml', 'goldman_public', 'jpmorgan_public', 'morganstanley_public',
    'x_official', 'sec_edgar'})
BY_CODE = {
    'emquant': ('market',), 'tencent': ('market',), 'eastmoney': ('market',),
    'akshare': ('market', 'macro', 'filings', 'research', 'news'),
    'qmt': ('market',), 'futu': ('market',), 'baostock': ('market',),
    'sina_overview': ('market', 'macro'), 'official_exchange_calendar': ('market',),
    'pool_csindex': ('market',), 'cnindex_components': ('market',),
    'pool_yahoo_chart': ('market',), 'pool_coinbase': ('market',),
    'pool_sina_us': ('market',), 'pool_sina_hk': ('market',),
    'pool_em_index': ('market',), 'pool_ths_index': ('market',),
    'pool_chinabond': ('macro',), 'us_treasury_public_xml': ('macro',),
    'pool_cnn_fgi': ('macro',), 'wscn_calendar': ('macro',),
    'em_fund_announcements': ('filings',), 'sec_edgar': ('filings',),
    'capco': ('filings',), 'em_research': ('research',),
    'goldman_public': ('research',), 'jpmorgan_public': ('research',),
    'morganstanley_public': ('research',), 'eastmoney_roll': ('news',),
    'eastmoney_news': ('news',), 'eastmoney_search': ('news',), 'sina_news': ('news',),
    'ths_news': ('news',), 'jin10_news': ('news',), 'xueqiu_news': ('news',),
    'bilibili': ('social',), 'x_official': ('social',),
    'research_references_public': ('system',),
}
BY_KIND = {
    'broker_market_data': 'market', 'public_quote': 'market', 'broker_desktop': 'market',
    'market': 'market', 'aggregator': 'market', 'official_calendar': 'market',
    'official_macro': 'macro', '宏观日历': 'macro',
    'disclosure': 'filings', 'filing': 'filings', '公告': 'filings',
    'research': 'research', '研报': 'research', '投行研究': 'research',
    'news': 'news', '新闻': 'news', 'social_media': 'social', '社交': 'social',
    'diagnostic': 'system', 'local_cache': 'system', 'desktop_cache': 'system',
}


def classify(code, source_kind=''):
    code = str(code).lower()
    if code.endswith(('_aggregate', '_diagnostic', '_probe')) or code.startswith('tdx_'):
        keys = ('system',)
    else:
        keys = BY_CODE.get(code, (BY_KIND.get(str(source_kind).lower(), 'other'),))
    return dict(category=keys[0], category_label=LABELS[keys[0]],
                content_types=[dict(key=k, label=LABELS[k]) for k in keys])


def source_region(code):
    """Endpoint location, independent of proxy settings and security venue."""
    return 'overseas' if code in OVERSEAS_CODES else 'domestic'


def catalog_rows(db, subscriptions):
    """Join the provider registry with research subscriptions without changing either."""
    feeds = {r['key']: r for r in subscriptions}
    rows = []
    for record in db.execute('''SELECT code,name,source_kind,access_mode,homepage,enabled,
        health_status,last_success_at,last_error_at FROM data_sources ORDER BY priority,code'''):
        item = dict(record)
        if item['code'] in RETIRED_CODES:
            continue
        feed = feeds.pop(item['code'], None)
        item.update(key=item['code'], url=item.pop('homepage') or '', subscription_managed=feed is not None)
        if feed:
            # Keep recognizable registry names (e.g. 哔哩哔哩公开内容).
            item.update({k: v for k, v in feed.items() if k not in ('name',)})
        item.update(classify(item['code'], item['source_kind']))
        item.setdefault('region', source_region(item['code']))
        item['archived'] = item['health_status'] == 'RETIRED' or item['category'] == 'system'
        rows.append(item)
    for feed in feeds.values():
        rows.append(dict(feed, code=feed['key'], subscription_managed=True, archived=False,
                         health_status='UNKNOWN'))
    return rows
