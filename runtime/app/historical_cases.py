"""Two fixed-date event replays with frozen inputs and separately scored outcomes."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import threading
import time
from urllib.parse import quote

from . import db, event_simulation as sim, llm_budget, persistence

VERSION = '2026-10-11-v1'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS historical_event_cases(
 case_key TEXT PRIMARY KEY, version TEXT NOT NULL, graph_id INTEGER NOT NULL,
 manifest_json TEXT NOT NULL, created_at TEXT NOT NULL, run_id TEXT UNIQUE,
 evaluation_json TEXT);
CREATE TABLE IF NOT EXISTS historical_case_observations(
 case_key TEXT NOT NULL, symbol TEXT NOT NULL, trade_date TEXT NOT NULL,
 close REAL NOT NULL, source_url TEXT NOT NULL, raw_path TEXT NOT NULL,
 captured_at TEXT NOT NULL, PRIMARY KEY(case_key,symbol,trade_date));
'''
_lock = threading.Lock()
_TTL_LOCK = threading.Lock()
_SETUP_TTL_SECONDS = 60.0
_HYDRATE_TTL_SECONDS = 60.0
_SETUP_DONE_AT: dict[tuple, float] = {}
_HYDRATE_DONE_AT: dict[tuple, float] = {}

CASES = {
 'ai_2026': dict(title='AI主题与中美股市：2026年6月至9月', cutoff='2026-06-20', end='2026-09-20',
    scenario='站在2026年6月20日，依据当时已公开的AI盈利、宏观和价格资料，预测至2026年9月20日的中国和美国股市大致走势，比较7月20日、8月20日、9月20日相对起点的方向。',
    targets=[('000300.SH','沪深300'),('USI.GSPC','标普500'),('USI.SOX','费城半导体指数')],
    references=['000001.SH','USI.IXIC','588200','512760'], checkpoints=['2026-07-20','2026-08-20','2026-09-20'],
    primary=['fed_june','nvidia_may','china_may'], post_event=['nasdaq_july']),
 'iran_2026': dict(title='美以伊冲突与油价、中美股市：2026年2月至4月', cutoff='2026-02-28', end='2026-04-28',
    scenario='站在2026年2月28日当天公开声明发布后，美国与以色列已对伊朗发动打击，伊朗已有反击；预测未来两个月原油期货及中美股市大致走势，比较3月28日与4月28日相对2月27日收盘的方向，不假定未来停火或升级已经发生。',
    targets=[('000300.SH','沪深300'),('USI.GSPC','标普500'),('CL=F','WTI近月连续期货参考')],
    references=['000001.SH','USI.IXIC'], checkpoints=['2026-03-28','2026-04-28'],
    primary=['uk_iran','fed_january','eia_hormuz'], post_event=[]),
}

# Short analyst-written summaries; exact fetched responses are archived separately.
SOURCES = {
 'fed_june': dict(title='美联储2026年6月17日议息声明', published_at='2026-06-17',
    url='https://www.federalreserve.gov/newsevents/pressreleases/monetary20260617a.htm', markers=['June 17, 2026','3-1/2'],
    summary='（事实）美联储6月17日维持联邦基金利率目标区间3.50%至3.75%，表决12比0。声明称经济活动稳健扩张、生产率与资本投资强劲，就业增长与劳动力规模相称；通胀仍高于2%，能源等供给冲击是原因之一。该声明没有预先承诺下次降息。'),
 'nvidia_may': dict(title='英伟达2027财年第一季度业绩（2026年5月20日发布）', published_at='2026-05-20',
    url='https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-First-Quarter-Fiscal-2027/default.aspx', markers=['81.6','May 20, 2026'],
    summary='（事实）英伟达截至2026年4月26日季度营收816亿美元，同比增85%，环比增20%；数据中心收入752亿美元，同比增92%。公司对下一季度营收指引为910亿美元上下2%，其中没有计入中国数据中心计算收入。（观点）指引是公司当时预测，不是已实现收入；本材料不含6月20日之后的业绩或股价。'),
 'china_may': dict(title='国家统计局2026年5月国民经济数据', published_at='2026-06-16',
    url='https://www.stats.gov.cn/sj/zxfb/202606/t20260616_1963954.html', markers=['2026','5月份','1.1%'],
    summary='（事实）国家统计局6月16日公布5月经济数据：货物进出口总额44516亿元，同比增16.9%；扣除食品和能源后的核心CPI同比增1.1%。官方描述生产供给稳中有升、就业物价总体稳定，并称需应对外部冲击；这不是对股市未来涨跌的保证。'),
 'uk_iran': dict(title='英国首相2026年2月28日伊朗局势声明', published_at='2026-02-28',
    url='https://www.gov.uk/government/speeches/pm-statement-on-iran-28-february-2026', markers=['28 February 2026','United States and Israel struck targets in Iran'],
    summary='（事实）英国首相2月28日公开声明说，美国和以色列当日早晨打击了伊朗目标，伊朗随后对地区多处目标发动打击。英国称自己没有参与最初的美以打击，并呼吁停止升级、恢复外交进程。此处只确认截至当天的冲突事实，不假定后续海峡关闭、停火时间或战争持续期。'),
 'fed_january': dict(title='美联储2026年1月28日议息声明', published_at='2026-01-28',
    url='https://www.federalreserve.gov/newsevents/pressreleases/monetary20260128a.htm', markers=['January 28, 2026','3/4'],
    summary='（事实）美联储1月28日维持政策利率3.50%至3.75%。声明称经济稳健扩张、就业增长偏低、失业率有所企稳，通胀仍略高；两名委员倾向降息25个基点。政策后续取决于数据与风险平衡。这是2月28日冲突发生前的政策背景。'),
 'eia_hormuz': dict(title='EIA：霍尔木兹海峡能源流量与绕行能力', published_at='2025-06-16',
    url='https://www.eia.gov/todayinenergy/detail.php?id=65504', markers=['2025','20 million','2.6 million'],
    summary='（事实）EIA在2025年6月16日材料中估计，2024年经霍尔木兹海峡的石油约2000万桶/日，约占全球石油液体消费20%；沙特与阿联酋可用绕行管线能力约260万桶/日。（假设）这些存量结构说明中断时的供给脆弱性，不能证明2026年2月28日海峡已经关闭，也不能当作2026年精确流量。'),
 'nasdaq_july': dict(title='Nasdaq：2026年7月ETF市场回顾（仅供事后核对）', published_at='2026-08-26',
    url='https://www.nasdaq.com/articles/global-indexes/chatetp-july-2026', markers=['July 2026','13%','25%'],
    summary='（事实）Nasdaq研究团队8月26日回顾7月，称科技基金当月跌13%、半导体跌逾25%，并描述AI相关硬件仓位去杠杆与板块轮动。该材料晚于6月20日，只用于核对用户所指事件，绝不进入6月20日预测输入。'),
}


def setup():
    use_ttl = os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
    key = (str(db.DATA_LAKE), str(getattr(db, 'DB_PATH', '')), id(db.connect))
    if use_ttl:
        now_m = time.monotonic()
        with _TTL_LOCK:
            last_ts = _SETUP_DONE_AT.get(key, 0.0)
            if last_ts > 0.0 and (now_m - last_ts) < _SETUP_TTL_SECONDS:
                return
    sim.setup()
    with closing(db.connect()) as conn:
        conn.executescript(SCHEMA)
    if use_ttl:
        with _TTL_LOCK:
            _SETUP_DONE_AT[key] = time.monotonic()


def case_spec(key):
    if key not in CASES:
        raise ValueError('历史案例应为 ai_2026 或 iran_2026')
    return CASES[key]


def consistent_backup():
    return ''


def _get(url):
    import requests
    with requests.get(url, headers={'User-Agent':'RoofTopInvestmentHarness/1.0 (personal research)'},
                      timeout=(8,25), stream=True) as response:
        if response.status_code != 200:
            raise ValueError('HISTORICAL_SOURCE_HTTP_' + str(response.status_code))
        parts=[]; size=0
        for part in response.iter_content(65536):
            size += len(part)
            if size > 4_000_000:
                raise ValueError('历史案例单个来源超出4MB限制')
            parts.append(part)
        return b''.join(parts)


def archive_primary(key, source_key, getter=None):
    item = SOURCES[source_key]
    raw = (getter or _get)(item['url'])
    text = html.unescape(re.sub('<[^>]+>', ' ', raw.decode('utf-8',errors='replace')))
    text = re.sub(r'\s+', ' ', text)
    if not all(marker.casefold() in text.casefold() for marker in item['markers']):
        raise ValueError('来源正文与案例资料不符：' + source_key)
    result = persistence.persist_source_documents('research_references_public','historical_primary',key + '-' + source_key,
        [dict(title=item['title'],body=item['summary'],source_url=item['url'],published_at=item['published_at'],
              source_name=item['url'].split('/')[2], document_type='historical_primary',
              metadata={'case_key':key,'original_response_sha256':hashlib.sha256(raw).hexdigest(),
                        'text_kind':'verified_paraphrase','version':VERSION})], raw, initialize_database=False)
    with closing(db.connect()) as conn:
        row = dict(conn.execute('SELECT * FROM source_documents WHERE id=?',(result['ids'][0],)).fetchone())
    return dict(document_id=row['id'],title=row['title'],source_url=row['source_url'],published_at=row['published_at'],
                excerpt=row['body'],content_hash=row['content_hash'],captured_at=row['captured_at'],raw_path=row['raw_path'])


def local_series(symbol, start, end, *, adjust_mode='none'):
    with closing(db.connect()) as conn:
        rows = conn.execute('''SELECT b.trade_date,b.close,b.raw_path,b.captured_at,s.code,s.homepage,s.priority
            FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
            WHERE b.asset_symbol=? AND b.adjust_mode=? AND b.trade_date BETWEEN ? AND ?
            ORDER BY b.trade_date,s.priority,b.captured_at DESC''',(symbol,adjust_mode,start,end)).fetchall()
    by_day={}
    for row in rows:
        if row['trade_date'] not in by_day and math.isfinite(row['close']) and row['close']>0:
            by_day[row['trade_date']] = dict(date=row['trade_date'],close=row['close'],source=row['code'],
                source_url=row['homepage'],captured_at=row['captured_at'],raw_path=row['raw_path'])
    return list(by_day.values())


def oil_series(key, start, end, getter=None):
    setup()
    _ensure_remote_cases_hydrated()
    with closing(db.connect()) as conn:
        saved=[dict(r) for r in conn.execute('SELECT * FROM historical_case_observations WHERE case_key=? AND symbol=? ORDER BY trade_date',(key,'CL=F'))]
    if saved and saved[0]['trade_date'] <= start and saved[-1]['trade_date'] >= end:
        return [dict(date=r['trade_date'],close=r['close'],source='Yahoo CL=F',source_url=r['source_url'],raw_path=r['raw_path'],captured_at=r['captured_at']) for r in saved]
    first=int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    last=int((datetime.fromisoformat(end)+timedelta(days=1)).replace(tzinfo=timezone.utc).timestamp())
    url=f'https://query1.finance.yahoo.com/v8/finance/chart/{quote("CL=F",safe="")}?interval=1d&period1={first}&period2={last}&events=history'
    raw=(getter or _get)(url)
    raw_path=db.DATA_LAKE/'raw/market/historical_cases'/f'{key}-CL-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json'
    raw_path.parent.mkdir(parents=True,exist_ok=True);raw_path.write_bytes(raw)
    parsed=json.loads(raw); series=parsed['chart']['result'][0]
    if series['meta']['symbol']!='CL=F':raise ValueError('WTI标的代码不匹配')
    prices=series['indicators']['quote'][0]['close']; rows=[]
    from zoneinfo import ZoneInfo
    tz=ZoneInfo(series['meta'].get('exchangeTimezoneName') or 'America/New_York')
    for stamp,value in zip(series['timestamp'],prices):
        day=datetime.fromtimestamp(stamp,tz).date().isoformat()
        if value is not None and math.isfinite(value) and value>0 and start<=day<=end:
            rows.append(dict(date=day,close=float(value),source='Yahoo CL=F',source_url=url,raw_path=str(raw_path),captured_at=sim.now()))
    if not rows:raise ValueError('WTI历史接口没有有效收盘数据')
    with closing(db.connect()) as conn,conn:
        conn.executemany('INSERT OR REPLACE INTO historical_case_observations VALUES(?,?,?,?,?,?,?)',
            [(key,'CL=F',r['date'],r['close'],url,str(raw_path),r['captured_at']) for r in rows])
    return rows


def _direction(pct):
    return 'up' if pct>2 else 'down' if pct< -2 else 'flat'


def metrics(rows, cutoff, end):
    before=[r for r in rows if r['date']<=cutoff]
    after=[r for r in rows if cutoff<r['date']<=end]
    if not before or not after:return {'status':'MISSING','rows':len(after)}
    base=before[-1]; last=after[-1]; peak=base['close']; drawdown=0.
    for row in after:
        peak=max(peak,row['close']);drawdown=min(drawdown,row['close']/peak-1)
    pct=(last['close']/base['close']-1)*100
    gaps=[(date.fromisoformat(b['date'])-date.fromisoformat(a['date'])).days for a,b in zip(after,after[1:])]
    return dict(status='AVAILABLE',baseline_date=base['date'],baseline=base['close'],end_date=last['date'],last=last['close'],
        return_pct=round(pct,4),direction=_direction(pct),max_drawdown_pct=round(drawdown*100,4),rows=len(after),
        largest_calendar_gap_days=max(gaps,default=0),source_codes=sorted({r['source'] for r in [base,*after]}),
        end_gap_days=(date.fromisoformat(end)-date.fromisoformat(last['date'])).days)


def prepare(key, *, getter=None):
    """Acquire a bounded source set once; never change the watchlist or research pool."""
    spec=case_spec(key);setup()
    with closing(db.connect()) as conn:
        old=conn.execute('SELECT * FROM historical_event_cases WHERE case_key=?',(key,)).fetchone()
    if old:return detail(key)
    backup=consistent_backup()
    papers=[archive_primary(key,k,getter) for k in spec['primary']]
    post=[]; gaps=[]
    for source_key in spec['post_event']:
        try:post.append(archive_primary(key,source_key,getter))
        except Exception as exc:gaps.append(dict(source=source_key,error=str(exc)))
    start=(date.fromisoformat(spec['cutoff'])-timedelta(days=100)).isoformat()
    all_rows={}
    for symbol in [s for s,_ in spec['targets']]+spec['references']:
        try:all_rows[symbol]=oil_series(key,start,spec['end'],getter) if symbol=='CL=F' else local_series(symbol,start,spec['end'])
        except Exception as exc:all_rows[symbol]=[];gaps.append(dict(symbol=symbol,error=str(exc)))
    baseline=[]
    for symbol,rows in all_rows.items():
        permitted=[r for r in rows if r['date']<=spec['cutoff']]
        if not permitted:gaps.append(dict(symbol=symbol,error='NO_PRE_CUTOFF_PRICES'));continue
        first=permitted[max(0,len(permitted)-21)];last=permitted[-1]
        baseline.append(dict(symbol=symbol,date=last['date'],close=round(last['close'],4),
            preceding_20_sessions_pct=round((last['close']/first['close']-1)*100,3),
            source=last['source'],source_url=last['source_url']))
    market_body=sim.dumps(baseline)
    stored=persistence.persist_source_documents('research_references_public','historical_market_snapshot',key,
        [dict(title='预测起点前最后收盘与近20期涨跌',body=market_body,source_item_id=key+'-market-'+VERSION,
              published_at=spec['cutoff'],document_type='historical_market_snapshot',metadata={'cutoff':spec['cutoff'],'lookahead_filtered':True})],
        sim.dumps({'cutoff':spec['cutoff'],'rows':{s:[r for r in rows if r['date']<=spec['cutoff']] for s,rows in all_rows.items()}}),initialize_database=False)
    with closing(db.connect()) as conn:row=dict(conn.execute('SELECT * FROM source_documents WHERE id=?',(stored['ids'][0],)).fetchone())
    papers.append(dict(document_id=row['id'],title=row['title'],excerpt=row['body'],source_url=None,
        published_at=spec['cutoff'],content_hash=row['content_hash'],captured_at=row['captured_at'],raw_path=row['raw_path']))
    nodes=[dict(node_key='scenario',node_type='EVENT',label=spec['title'],fact_opinion='观点',properties={'cutoff':spec['cutoff'],'case_key':key})]
    edges=[]
    for item in papers:
        if item['published_at']>spec['cutoff']:raise ValueError('历史输入混入未来资料')
        nk='source-'+str(item['document_id'])
        nodes.append(dict(node_key=nk,node_type='SOURCE',label=item['title'],fact_opinion='事实',
            relational_ref='source_documents:'+str(item['document_id']),source_url=item['source_url'],observed_at=item['published_at'],
            properties={'content_hash':item['content_hash'],'case_key':key,'cutoff':spec['cutoff']}))
        edges.append(dict(from_=nk,to='scenario'))
    graph=persistence.persist_event_graph(dict(graph_key='historical-'+key+'-'+VERSION,title=spec['title'],thesis=spec['scenario'],status='ACTIVE'),
        nodes,[{'from':e['from_'],'to':e['to'],'relation_type':'INFORMS','confidence':1} for e in edges])
    targets=[dict(symbol=s,name=n,checkpoints=spec['checkpoints']) for s,n in spec['targets']]
    manifest=dict(case_key=key,version=VERSION,cutoff=spec['cutoff'],end=spec['end'],targets=targets,
        primary_sources=papers,post_event_verification_sources=post,baseline=baseline,market_rows=all_rows,gaps=gaps,backup=backup,
        classification='历史回放测试：输入按发布日期截断，现用模型可能在训练中见过这些事件；不能据此计算样本外预测胜率。',
        oil_series_note='CL=F为数据商拼接的近月连续参考，换月影响未剔除；仅比较方向，不代表可实现期货收益。')
    with closing(db.connect()) as conn,conn:
        conn.execute('INSERT INTO historical_event_cases(case_key,version,graph_id,manifest_json,created_at) VALUES(?,?,?,?,?)',
            (key,VERSION,graph['graph_id'],sim.dumps(manifest),sim.now()))
    with _TTL_LOCK:
        _HYDRATE_DONE_AT.clear()
    _archive(key,'manifest',manifest)
    return detail(key)


def _archive(key,name,value):
    folder=db.DATA_LAKE/'research/historical_cases'/key
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/(name+'.json');path.write_text(sim.dumps(value),encoding='utf-8')
    return str(path)


_REMOTE_CASES_CHECKED: set[str] = set()


def _ensure_remote_cases_hydrated() -> None:
    from . import data_backend_client, on_demand_remote
    if not on_demand_remote.is_live_remote_enabled():
        return
    ident = on_demand_remote._backend_identity()
    use_ttl = (
        os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
        and getattr(data_backend_client.domain_historical_cases, '__module__', '') == data_backend_client.__name__
    )
    hkey = (str(db.DATA_LAKE), ident)
    if use_ttl:
        now_m = time.monotonic()
        with _TTL_LOCK:
            last_ts = _HYDRATE_DONE_AT.get(hkey, 0.0)
            if last_ts > 0.0 and (now_m - last_ts) < _HYDRATE_TTL_SECONDS:
                return
    with closing(db.connect()) as conn:
        existing_cases = {r[0] for r in conn.execute('SELECT case_key FROM historical_event_cases').fetchall()}
        obs_cnt = int(conn.execute('SELECT COUNT(*) FROM historical_case_observations').fetchone()[0])
    if set(CASES.keys()) <= existing_cases and obs_cnt >= 100:
        if use_ttl:
            with _TTL_LOCK:
                _HYDRATE_DONE_AT[hkey] = time.monotonic()
        return
    if ident in _REMOTE_CASES_CHECKED and existing_cases:
        if use_ttl:
            with _TTL_LOCK:
                _HYDRATE_DONE_AT[hkey] = time.monotonic()
        return
    try:
        res = data_backend_client.domain_historical_cases()
    except Exception:
        if use_ttl:
            with _TTL_LOCK:
                _HYDRATE_DONE_AT[hkey] = time.monotonic() - (_HYDRATE_TTL_SECONDS - 10.0)
        return
    _REMOTE_CASES_CHECKED.add(ident)
    if use_ttl:
        with _TTL_LOCK:
            _HYDRATE_DONE_AT[hkey] = time.monotonic()
    if not isinstance(res, dict):
        return
    raw_cases = res.get('cases') if isinstance(res.get('cases'), list) else (res.get('items') if isinstance(res.get('items'), list) else [])
    raw_obs = res.get('observations') if isinstance(res.get('observations'), list) else []

    with closing(db.connect()) as conn, conn:
        for c in raw_cases:
            if not isinstance(c, dict) or not c.get('case_key'):
                continue
            ckey = str(c['case_key'])
            manifest_raw = c.get('manifest_json')
            if not isinstance(manifest_raw, str):
                manifest_raw = sim.dumps(c.get('manifest') or {})
            eval_raw = c.get('evaluation_json')
            if not isinstance(eval_raw, str) and c.get('evaluation') is not None:
                eval_raw = sim.dumps(c['evaluation'])
            conn.execute(
                '''INSERT OR IGNORE INTO historical_event_cases
                   (case_key, version, graph_id, manifest_json, created_at, run_id, evaluation_json)
                   VALUES (?,?,?,?,?,?,?)''',
                (
                    ckey,
                    str(c.get('version') or VERSION),
                    int(c.get('graph_id') or 0),
                    manifest_raw,
                    str(c.get('created_at') or sim.now()),
                    c.get('run_id'),
                    eval_raw,
                ),
            )
            if isinstance(c.get('observations'), list):
                raw_obs.extend(c['observations'])
        for ob in raw_obs:
            if not isinstance(ob, dict) or not ob.get('case_key') or not ob.get('symbol') or not ob.get('trade_date') or ob.get('close') is None:
                continue
            conn.execute(
                '''INSERT OR IGNORE INTO historical_case_observations
                   (case_key, symbol, trade_date, close, source_url, raw_path, captured_at)
                   VALUES (?,?,?,?,?,?,?)''',
                (
                    str(ob['case_key']),
                    str(ob['symbol']),
                    str(ob['trade_date'])[:10],
                    float(ob['close']),
                    str(ob.get('source_url') or 'https://finance.yahoo.com'),
                    str(ob.get('raw_path') or 'data_backend:historical_cases'),
                    str(ob.get('captured_at') or sim.now()),
                ),
            )


def listing():
    setup()
    _ensure_remote_cases_hydrated()
    with closing(db.connect()) as conn:stored={r['case_key']:dict(r) for r in conn.execute('SELECT case_key,graph_id,run_id,evaluation_json FROM historical_event_cases')}
    return [dict(case_key=k,title=v['title'],cutoff=v['cutoff'],end=v['end'],rounds=3,calls=34,
        graph_id=stored.get(k,{}).get('graph_id'),run_id=stored.get(k,{}).get('run_id')) for k,v in CASES.items()]


def detail(key):
    case_spec(key);setup()
    _ensure_remote_cases_hydrated()
    with closing(db.connect()) as conn:row=conn.execute('SELECT * FROM historical_event_cases WHERE case_key=?',(key,)).fetchone()
    if not row:raise ValueError('请先准备历史案例资料')
    result=dict(row);result['manifest']=json.loads(result.pop('manifest_json'));result['evaluation']=json.loads(result.pop('evaluation_json') or 'null')
    try:
        result['run']=sim.get(result['run_id']) if result['run_id'] else None
    except ValueError:
        result['run']=None
    return result


def fixed_completion(messages, *, context, purpose, validator):
    """Pinned model and official endpoint; never use a different-model fallback."""
    from . import chat
    return chat.pinned_completion(messages,chat.CHAT_MODEL,context,purpose=purpose,validator=validator)


def run(key, *, complete=None, background=True):
    """Idempotent start: an existing attempt is returned, never silently recharged."""
    spec=case_spec(key);setup()
    with _lock:
        item=detail(key)
        if item['run_id']:return item
        if complete is None:
            from . import chat
            from .data_backend_client import remote_models, model_preflight
            if remote_models():
                checked = model_preflight(chat.CHAT_MODEL)
                if not checked.get('configured') or not checked.get('currency_verified'):
                    raise ValueError('数据后端未确认 DeepSeek 调用条件')
            else:
                chat.require_chat_model(chat.CHAT_MODEL)
            upper=34*((llm_budget.MAX_PROMPT_BYTES+1024+64*22)*llm_budget.INPUT_NANO_PER_TOKEN+
                      llm_budget.MAX_OUTPUT_TOKENS*llm_budget.OUTPUT_NANO_PER_TOKEN)/llm_budget.NANO_PER_CNY
            budget=llm_budget.status()
            if not budget['available'] or budget['remaining_cny']<upper:raise ValueError('预算不足以预留历史案例34次调用上界')
        seed=sim.freeze(item['graph_id'],cutoff=spec['cutoff'])
        # The market snapshot has several symbols: preserve the bounded full body,
        # instead of the generic event graph's 600-character excerpt.
        by_doc={s['document_id']:s for s in item['manifest']['primary_sources']}
        for source in seed['sources']:source['excerpt']=by_doc[source['document_id']]['excerpt']
        seed.update(cutoff=spec['cutoff'],forecast_targets=item['manifest']['targets'],case_key=key)
        request=dict(graph_id=item['graph_id'],rounds=3,model='deepseek-flash',scenario=spec['scenario'],historical_case=key)
        run_id='historical-'+key+'-'+hashlib.sha256((VERSION+sim.dumps(seed['sources'])).encode()).hexdigest()[:16]
        with closing(db.connect()) as conn,conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute("SELECT 1 FROM event_simulation_runs WHERE status IN ('QUEUED','RUNNING')").fetchone():
                raise ValueError('已有事件模拟运行中，请等待结束')
            conn.execute('INSERT INTO event_simulation_runs(id,graph_id,created_at,status,request_json,seed_json,seed_sha256) VALUES(?,?,?,\'QUEUED\',?,?,?)',
                (run_id,item['graph_id'],sim.now(),sim.dumps(request),sim.dumps(seed),hashlib.sha256(sim.dumps(seed).encode()).hexdigest()))
            conn.execute('UPDATE historical_event_cases SET run_id=? WHERE case_key=?',(run_id,key))
        def work():
            sim.execute(run_id,complete or fixed_completion)
            evaluate(key)
        if background:
            threading.Thread(target=work,daemon=True,name='historical-event-'+key).start()
        else:work()
    return detail(key)


def evaluate(key):
    item=detail(key);spec=case_spec(key);run=item['run'];manifest=item['manifest']
    if 'evaluation_reference_rows' not in manifest:
        # ETF splits change nominal prices. Only the post-run reference comparison
        # uses adjusted series; frozen prompts retain actual pre-cutoff prices.
        with closing(db.connect()) as conn:
            etfs={r['symbol'] for r in conn.execute("SELECT symbol FROM assets WHERE asset_type='ETF'")}
        start=(date.fromisoformat(spec['cutoff'])-timedelta(days=100)).isoformat()
        manifest['evaluation_reference_rows']={s:local_series(s,start,spec['end'],adjust_mode='qfq')
            for s in spec['references'] if s in etfs}
        with closing(db.connect()) as conn,conn:
            conn.execute('UPDATE historical_event_cases SET manifest_json=? WHERE case_key=?',(sim.dumps(manifest),key))
        _archive(key,'manifest',manifest)
    forecasts={(f['symbol'],f['date']):f['direction'] for f in ((run or {}).get('report') or {}).get('forecasts',[])}
    comparisons=[]
    for symbol,name in spec['targets']:
        for checkpoint in spec['checkpoints']:
            actual=metrics(manifest['market_rows'].get(symbol,[]),spec['cutoff'],checkpoint)
            predicted=forecasts.get((symbol,checkpoint))
            comparisons.append(dict(symbol=symbol,name=name,checkpoint=checkpoint,predicted=predicted,actual=actual,
                matched=(predicted==actual.get('direction')) if predicted and actual['status']=='AVAILABLE' else None))
    costs=[]
    if run:
        with closing(db.connect()) as conn:
            costs=[json.loads(r[0]).get('accounting',{}).get('cost_upper_bound_cny',0) for r in conn.execute('SELECT model_result_json FROM event_simulation_turns WHERE run_id=?',(run['id'],))]
        costs.append(((run.get('report') or {}).get('accounting') or {}).get('cost_upper_bound_cny',0))
    result=dict(case_key=key,run_id=item['run_id'],status=run['status'] if run else 'PREPARED',comparisons=comparisons,
        completed_calls=run['completed_calls'] if run else 0,cost_upper_bound_cny=round(sum(costs),8),
        classification=manifest['classification'],gaps=manifest['gaps'],oil_series_note=manifest['oil_series_note'],
        scoring='相对起点累计涨跌，超过+2%记上涨，低于-2%记下跌，其余横盘；非交易日取此前最近收盘。',
        references=[dict(symbol=s,price_basis='qfq' if s in manifest['evaluation_reference_rows'] else 'none',
            metrics=metrics(manifest['evaluation_reference_rows'].get(s,manifest['market_rows'].get(s,[])),spec['cutoff'],spec['end']))
            for s in spec['references']])
    with closing(db.connect()) as conn,conn:conn.execute('UPDATE historical_event_cases SET evaluation_json=? WHERE case_key=?',(sim.dumps(result),key))
    _archive(key,'evaluation',result)
    if run:_archive(key,'simulation',run)
    return result
