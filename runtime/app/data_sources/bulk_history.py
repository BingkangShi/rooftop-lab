"""Resumable, rate-bounded three-year backfill of the platform's actual universe.

Each request runs in a disposable process with a wall-clock timeout. Completed
responses are persisted by existing writers before a task is acknowledged.
No synthetic candles, orders, browser accounts, or paid-data subscriptions.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from ..db import ROOT, DATA_LAKE, connect, initialize
from . import market

SCHEMA = """
CREATE TABLE IF NOT EXISTS history_backfill_tasks(
 id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, period TEXT NOT NULL, provider TEXT NOT NULL,
 start_date TEXT NOT NULL, end_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
 attempts INTEGER NOT NULL DEFAULT 0, started_at TEXT, finished_at TEXT,
 row_count INTEGER NOT NULL DEFAULT 0, error TEXT,
 UNIQUE(symbol,period,provider,start_date,end_date));
CREATE TABLE IF NOT EXISTS history_instruments(
 symbol TEXT PRIMARY KEY,name TEXT NOT NULL,reasons_json TEXT NOT NULL,
 listed_date TEXT,listing_source TEXT,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history_suspensions(
 symbol TEXT NOT NULL,start_date TEXT NOT NULL,resume_date TEXT NOT NULL,
 source_url TEXT NOT NULL,document_id INTEGER,verified_at TEXT NOT NULL,
 PRIMARY KEY(symbol,start_date));
"""


def setup():
    initialize()
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def cutoff(today=None):
    today = today or date.today()
    try:
        return today.replace(year=today.year - 3)
    except ValueError:
        return today.replace(year=today.year - 3, day=28)


def discover():
    config = json.loads((ROOT / 'data/history_watchlist.json').read_text(encoding='utf-8'))
    result = {}
    def add(symbol, name, reason):
        if not re.fullmatch(r'\d{6}(?:\.(?:SH|SZ|BJ))?', str(symbol)):
            return
        if symbol in config['not_exchange_bars']:
            return
        item = result.setdefault(symbol, {'name': name or symbol, 'reasons': []})
        if name and item['name'] == symbol:
            item['name'] = name
        if reason not in item['reasons']:
            item['reasons'].append(reason)
    for symbol, name in config['symbols'].items():
        add(symbol, name, 'user_watchlist')
    from .reports import WATCHLIST
    for group in WATCHLIST.values():
        for symbol in group:
            add(symbol, None, 'report_theme_anchor')
    for symbol in market.DEFAULT_SYMBOLS:
        add(symbol, None, 'default_chart_or_backtest')
    with closing(connect()) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, field, namefield in (
            ('assets','symbol','name'), ('comparison_watchlist','symbol','name'),
            ('report_watchlist','symbol','name'), ('a_share_universe_assets','symbol','name'),
            ('quant_portfolio_positions','symbol','name'), ('fundamental_reports','symbol',None),
            ('market_daily_bars','asset_symbol',None), ('minute_bars','asset_symbol',None),
            ('quote_snapshots','asset_symbol','asset_name')):
            if table not in tables:
                continue
            for row in conn.execute(f'SELECT DISTINCT {field},{namefield or field} FROM {table}'):
                add(row[0], row[1], table)
        for symbol, item in result.items():
            conn.execute('INSERT OR REPLACE INTO history_instruments VALUES(?,?,?,?,?,?)',
                (symbol,item['name'],json.dumps(item['reasons']),config['listed_dates'].get(symbol),
                 config['listing_sources'].get(symbol),market.utc_now()))
        conn.commit()
    return result


def plan(retry=False):
    setup()
    universe = discover()
    start, end = str(cutoff()), str(date.today())
    with closing(connect()) as conn:
        for symbol in universe:
            tasks = [('1d','tencent')]
            # BaoStock gives deep 5m history for equities; ETFs and indices use
            # Eastmoney. All native periods are attempted and audited.
            equity = '.' not in symbol and not symbol.startswith(('5','15','16'))
            if equity:
                tasks += [('5m','baostock')]
            tasks += [(f'{interval}m','eastmoney') for interval in (1,5,15,30,60)]
            for period, provider in tasks:
                conn.execute('INSERT OR IGNORE INTO history_backfill_tasks(symbol,period,provider,start_date,end_date) VALUES(?,?,?,?,?)',
                    (symbol,period,provider,start,end))
        if retry:
            conn.execute("UPDATE history_backfill_tasks SET status='PENDING',error=NULL WHERE status IN ('FAILED','TIMEOUT') AND provider NOT IN ('tdx_public','tdx_local')")
        conn.commit()
    return {'instruments':len(universe),'start':start,'end':end}


def derive(rows, source, raw_path, source_minutes):
    """Aggregate native end-stamped bars, never span the lunch break or gaps."""
    derived_source = source + '_aggregate'
    with closing(connect()) as conn:
        conn.execute('''INSERT OR IGNORE INTO data_sources(code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
            VALUES(?,?,'MARKET','LOCAL',90,1,?,?)''',
            (derived_source,source+' 本地真实分钟聚合','源记录可追溯；非原生；不补插缺失值','local://minute_bars'))
        conn.commit()
    for interval in (5,15,30,60,120):
        if interval <= source_minutes or interval % source_minutes:
            continue
        buckets = {}
        for row in rows:
            when = datetime.fromisoformat(row['bar_time'])
            clock = when.hour * 60 + when.minute
            session_start = 570 if 570 < clock <= 690 else (780 if 780 < clock <= 900 else None)
            if session_start is None:
                continue
            slot = (clock-session_start-1)//interval
            buckets.setdefault((when.date(),session_start,slot),[]).append(row)
        output = []
        for group in buckets.values():
            group.sort(key=lambda row:row['bar_time'])
            stamps = [datetime.fromisoformat(row['bar_time']) for row in group]
            if len(group) != interval//source_minutes or any((b-a).total_seconds()!=source_minutes*60 for a,b in zip(stamps,stamps[1:])):
                continue
            output.append({'symbol':group[0]['symbol'],'bar_time':group[-1]['bar_time'],
                'interval_minutes':interval,'open':group[0]['open'],'close':group[-1]['close'],
                'high':max(r['high'] for r in group),'low':min(r['low'] for r in group),
                'volume':sum(r['volume'] for r in group) if all(r.get('volume') is not None for r in group) else None,
                'amount':sum(r['amount'] for r in group) if all(r.get('amount') is not None for r in group) else None,
                'bar_kind':'AGGREGATED_OHLC'})
        if output:
            output.sort(key=lambda r:r['bar_time'])
            raw = json.dumps({'transformation':'session_aligned_ohlc','input_raw_path':raw_path,
                'source_minutes':source_minutes,'interval_minutes':interval,'rows':output},ensure_ascii=False).encode()
            market._write_minutes(output[0]['symbol'],output,raw,derived_source)


def worker(task_id):
    with closing(connect()) as conn:
        task = dict(conn.execute('SELECT * FROM history_backfill_tasks WHERE id=?',(task_id,)).fetchone())
    symbol, period, provider = task['symbol'],task['period'],task['provider']
    if provider not in ('tencent','eastmoney','baostock'):
        raise ValueError('SOURCE_RETIRED_OR_UNSUPPORTED')
    if period == '1d':
        rows, raw = market.fetch_tencent_daily(symbol, count=1200)
        validate_rows(rows)
        result = market._write_daily(symbol,rows,raw,provider)
    else:
        interval = int(period[:-1])
        fetcher = {'eastmoney':market.fetch_eastmoney_history_minutes,
                   'baostock':market.fetch_baostock_history_minutes}[provider]
        if provider == 'baostock':
            # Persist each quarter before requesting the next one. A late
            # timeout must not discard all earlier successful history pages.
            rows = []
            start,end = date.fromisoformat(task['start_date']),date.fromisoformat(task['end_date'])
            while start<=end:
                stop=min(end,start+timedelta(days=90))
                with closing(connect()) as conn:
                    expected=conn.execute('''SELECT COUNT(DISTINCT trade_date) FROM market_daily_bars
                        WHERE asset_symbol=? AND adjust_mode='qfq' AND trade_date BETWEEN ? AND ?''',
                        (symbol,str(start),str(stop))).fetchone()[0]
                    cached=[dict(r) for r in conn.execute('''SELECT m.*,m.asset_symbol AS symbol FROM minute_bars m
                        JOIN data_sources d ON d.id=m.source_id WHERE asset_symbol=? AND interval_minutes=?
                        AND d.code=? AND substr(bar_time,1,10) BETWEEN ? AND ? ORDER BY bar_time''',
                        (symbol,interval,provider,str(start),str(stop)))]
                if expected and len(cached)>=expected*(240//interval):
                    derive(cached,provider,'local://minute_bars/'+symbol+'/'+str(start)+'/'+str(stop),interval)
                    rows.extend(cached)
                    start=stop+timedelta(days=1)
                    continue
                batch,raw=fetcher(symbol,interval,start_date=str(start),end_date=str(stop))
                validate_rows(batch)
                result=market._write_minutes(symbol,batch,raw,provider)
                derive(batch,provider,result['raw_path'],interval)
                rows.extend(batch)
                print(json.dumps({'task_id':task_id,'batch_rows':len(batch),'end':str(stop)}),flush=True)
                start=stop+timedelta(days=1)
        else:
            rows, raw = fetcher(symbol,interval,start_date=task['start_date'])
            validate_rows(rows)
            result = market._write_minutes(symbol,rows,raw,provider)
            if interval in (1,5) and all(r['bar_kind']=='OHLC' for r in rows):
                derive(rows,provider,result['raw_path'],interval)
    with closing(connect()) as conn:
        conn.execute("UPDATE history_backfill_tasks SET status='FETCHED',row_count=?,finished_at=?,error=NULL WHERE id=?",
            (len(rows),market.utc_now(),task_id))
        conn.commit()
    print(json.dumps({'task_id':task_id,'rows':len(rows)}),flush=True)


def validate_rows(rows):
    for row in rows:
        prices=[float(row[key]) for key in ('open','high','low','close')]
        if any(not math.isfinite(value) or value<=0 for value in prices):
            raise ValueError('Non-positive or non-finite OHLC in historical response')
        if row['low']>min(row['open'],row['close']) or row['high']<max(row['open'],row['close']):
            raise ValueError('OHLC range is inconsistent')
        if float(row.get('volume') or 0)<0 or float(row.get('amount') or 0)<0:
            raise ValueError('Negative historical volume or amount')


def execute(task):
    if task['provider'] not in ('tencent','eastmoney','baostock'):
        with closing(connect()) as conn,conn:
            conn.execute("UPDATE history_backfill_tasks SET status='CANCELLED',error='SOURCE_RETIRED' WHERE id=?",(task['id'],))
        return
    logdir = DATA_LAKE / 'logs/history_backfill'
    logdir.mkdir(parents=True,exist_ok=True)
    with closing(connect()) as conn:
        if task['period'] != '1d':
            interval = int(task['period'][:-1])
            expected_days = conn.execute('''SELECT COUNT(DISTINCT trade_date) FROM market_daily_bars
                WHERE asset_symbol=? AND adjust_mode='qfq' AND trade_date BETWEEN ? AND ?''',
                (task['symbol'],task['start_date'],task['end_date'])).fetchone()[0]
            coverage = conn.execute('''SELECT COUNT(*) AS n,MIN(bar_time) AS first,MAX(bar_time) AS last
                FROM minute_bars WHERE asset_symbol=? AND interval_minutes=? AND bar_kind IN ('OHLC','AGGREGATED_OHLC')
                AND substr(bar_time,1,10) BETWEEN ? AND ? GROUP BY source_id ORDER BY n DESC LIMIT 1''',
                (task['symbol'],interval,task['start_date'],task['end_date'])).fetchone()
            if (coverage and expected_days>=600 and coverage['n']>=expected_days*(240//interval)
                    and coverage['last'][:10]>=task['end_date']):
                conn.execute("UPDATE history_backfill_tasks SET status='SKIPPED_COVERED',finished_at=? WHERE id=? AND status='PENDING'",
                    (market.utc_now(),task['id']))
                conn.commit()
                return
        claimed = conn.execute("UPDATE history_backfill_tasks SET status='RUNNING',attempts=attempts+1,started_at=? WHERE id=? AND status='PENDING'",
            (market.utc_now(),task['id']))
        conn.commit()
        if not claimed.rowcount:
            return
    status, error = None, None
    limit = 180 if task['provider']=='baostock' else 40
    with (logdir/f"{task['id']}.log").open('w',encoding='utf-8') as log:
        try:
            from .. import platform_adapter
            process = subprocess.Popen([sys.executable,'-m','app.data_sources.bulk_history','--worker',str(task['id'])],
                cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                **platform_adapter.popen_background_kwargs())
            code = process.wait(timeout=limit)
            if code:
                status,error='FAILED',f'worker exit {code}; see task log'
        except subprocess.TimeoutExpired:
            from .. import platform_adapter
            platform_adapter.terminate_owned_process(process, force=True)
            process.wait(timeout=10)
            status,error='TIMEOUT',f'provider exceeded {limit}s; see task log'
    if status:
        with closing(connect()) as conn:
            # A successfully persisted response must survive a shutdown timeout.
            conn.execute("UPDATE history_backfill_tasks SET status=?,error=?,finished_at=? WHERE id=? AND status='RUNNING'",
                (status,error,market.utc_now(),task['id']))
            conn.commit()
        market._mark_failure(task['provider'],task['period'],task['symbol'],market.utc_now(),RuntimeError(error))
    print(json.dumps({'task':task['id'],'symbol':task['symbol'],'period':task['period'],
        'provider':task['provider'],'status':status or 'FETCHED'}),flush=True)
    time.sleep(.4)


def register_instruments():
    symbols = list(discover())
    count = 0
    for offset in range(0,len(symbols),10):
        quotes,raw = market.fetch_tencent_quotes(symbols[offset:offset+10])
        market._write_quotes(quotes,raw,'tencent')
        with closing(connect()) as conn:
            for quote in quotes:
                symbol = quote['symbol']
                kind = 'INDEX' if '.' in symbol else ('ETF' if symbol.startswith(('5','15','16')) else 'EQUITY')
                conn.execute('''INSERT INTO assets(symbol,exchange_symbol,name,market,asset_type,currency,data_status)
                    VALUES(?,?,?,'CN',?,'CNY','REAL_REGISTERED') ON CONFLICT(symbol) DO NOTHING''',
                    (symbol,market.provider_code(symbol),quote['name'],kind))
                conn.execute('UPDATE history_instruments SET name=? WHERE symbol=?',(quote['name'],symbol))
            conn.commit()
        count += len(quotes)
        time.sleep(.4)
    print(json.dumps({'validated_instruments':count}),flush=True)


def report():
    setup()
    universe = discover()
    config = json.loads((ROOT/'data/history_watchlist.json').read_text(encoding='utf-8'))
    out = {'generated_at':market.utc_now(),'required_start':str(cutoff()),'instruments':[],
           'excluded':config['not_exchange_bars'],'unresolved':config['unresolved']}
    with closing(connect()) as conn:
        benchmark = {r[0] for r in conn.execute("SELECT DISTINCT trade_date FROM market_daily_bars WHERE asset_symbol='000001.SH' AND trade_date>=?",(str(cutoff()),))}
        for symbol,item in sorted(universe.items()):
            entry = {'symbol':symbol,**item,'periods':{}}
            required = max(str(cutoff()),config['listed_dates'].get(symbol,''))
            for interval in (0,1,5,15,30,60):
                if interval==0:
                    records = conn.execute('''SELECT trade_date AS stamp,d.code AS source FROM market_daily_bars m
                        JOIN data_sources d ON d.id=m.source_id WHERE asset_symbol=? AND adjust_mode='qfq' ORDER BY trade_date''',(symbol,)).fetchall()
                else:
                    records = conn.execute('''SELECT bar_time AS stamp,d.code AS source FROM minute_bars m
                        JOIN data_sources d ON d.id=m.source_id WHERE asset_symbol=? AND interval_minutes=?
                        AND bar_kind IN ('OHLC','AGGREGATED_OHLC') ORDER BY bar_time''',(symbol,interval)).fetchall()
                stamps = {r['stamp'] for r in records}
                days = {s[:10] for s in stamps}
                target = {day for day in benchmark if day>=required}
                suspended = set()
                for suspension in conn.execute('SELECT start_date,resume_date FROM history_suspensions WHERE symbol=?',(symbol,)):
                    suspended.update(day for day in target if suspension[0]<=day<suspension[1])
                target -= suspended
                missing = sorted(target-days)
                first,last = min(stamps,default=''),max(stamps,default='')
                envelope = bool(first and first[:10]<=str(date.fromisoformat(required)+timedelta(days=7)) and last[:10]>=max(benchmark,default=str(date.today())))
                entry['periods']['1d' if interval==0 else f'{interval}m'] = {
                    'rows':len(stamps),'first':first or None,'last':last or None,'sources':sorted({r['source'] for r in records}),
                    'range_covered':envelope,'missing_benchmark_sessions':len(missing),'missing_examples':missing[:8],
                    'explained_suspension_sessions':len(suspended),
                    'status':'MISSING' if not stamps else ('RANGE_COVERED_NEEDS_GAP_AUDIT' if envelope else 'PARTIAL'),
                    'required_start':required}
            out['instruments'].append(entry)
        out['tasks'] = {r[0]:r[1] for r in conn.execute('SELECT status,count(*) FROM history_backfill_tasks GROUP BY status')}
        out['documents'] = [dict(r) for r in conn.execute('''SELECT source_name,document_type,COUNT(*) AS rows,MIN(published_at) AS first,MAX(published_at) AS last FROM source_documents GROUP BY source_name,document_type''')]
        out['fundamentals'] = [dict(r) for r in conn.execute('SELECT symbol,COUNT(*) AS rows,MIN(report_date) AS first,MAX(report_date) AS last FROM fundamental_reports GROUP BY symbol')]
        out['research_counts'] = {table:conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in
            ('graph_nodes','graph_edges','fundamental_valuations','a_share_universe_assets','a_share_sector_memberships','semantic_documents','reports')}
    path = DATA_LAKE/'research/history_coverage.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    write_coverage_markdown(out)
    return out


def write_coverage_markdown(out):
    lines=['# 三年行情回填实时清单','',
        '（事实）本表由本地数据库生成；成功抓取不等于完整覆盖。股票池包含当前持仓、行情缓存、研究对比/主题锚点和用户已说明的关注标的，不是全交易所股票清单。','',
        '目录：覆盖表；任务与存储；判断口径。','',
        f"生成时间（UTC）：{out['generated_at']}。三年起点：{out['required_start']}。",'',
        '## 覆盖表','',
        '| 代码 | 名称 | 日线 | 1分 | 5分 | 15分 | 30分 | 60分 |',
        '|---|---|---|---|---|---|---|---|']
    def cell(period):
        if not period['first']:
            return '缺失'
        prefix='范围覆盖' if period['range_covered'] else '不足三年'
        if period['required_start']>out['required_start'] and period['range_covered']:
            prefix='上市以来'
        return f"{prefix}：{period['first'][:10]}—{period['last'][:10]}（{period['rows']:,}）"
    for item in out['instruments']:
        lines.append('| '+' | '.join([item['symbol'],item['name']]+[cell(item['periods'][key]) for key in ('1d','1m','5m','15m','30m','60m')])+' |')
    lines+=['','## 任务与存储','',
        '- 任务状态：'+', '.join(f'{k}={v}' for k,v in out['tasks'].items())+'。',
        '- 金融库：`data_lake/db/market_intelligence.db`；原始响应：`data_lake/raw/market/`。',
        '- 明细与缺口：`data_lake/research/history_coverage.json`；任务日志：`data_lake/logs/history_backfill/`。',
        '- 日/周/月/季/年共用日线；120 分钟由 60 分钟按交易时段聚合；五日只是展示范围，不额外伪造历史。','',
        '## 判断口径','',
        '- 范围覆盖只表示首尾日期和基准交易日边界满足要求，仍须检查盘中缺条、停牌、复权、单位和跨源差异。',
        '- 日期缺口以本地上证指数真实日线作为参照，扣除已留存证据的停牌区间；不是完整的独立交易日历。',
        '- 本表分钟统计只包含 OHLC 或真实 OHLC 聚合，排除只有最新价的分时点。',
        '- 分钟数据可以由更细的真实分钟线合并，不能从日线或五分钟反推一分钟。聚合逐交易时段进行，缺条的桶不生成。',
        '- 表内按多来源去重统计，图表可能选择某一个来源；原始来源、复权方式和聚合来源均须保留。',
        '- 159559 于 2023-12-12 上市，上市前没有交易 K 线；来源见 `data/history_watchlist.json`。',
        '- FETCHED 是接口批次已落盘；SKIPPED_COVERED 是已有单源分钟记录达到日线对应条数而跳过重复请求；TIMEOUT/FAILED 不是数据已齐。',
        '- 场外基金 003359、002236 需要净值，不当成同代码股票；未导出的同花顺自选、未明确代码的合肥长鑫不冒名抓取。','']
    (DATA_LAKE/'research/DATA_COVERAGE_CURRENT.md').write_text('\n'.join(lines),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',type=int)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--retry',action='store_true')
    parser.add_argument('--report',action='store_true')
    parser.add_argument('--metadata',action='store_true')
    parser.add_argument('--provider',choices=['tencent','baostock','eastmoney'])
    args=parser.parse_args()
    if args.worker:
        worker(args.worker)
        return
    setup()
    if args.metadata:
        register_instruments()
        return
    if args.report:
        out=report()
        print(json.dumps({'instruments':len(out['instruments']),'tasks':out['tasks'],'report':'data_lake/research/history_coverage.json'}))
        return
    print(json.dumps(plan(args.retry)),flush=True)
    if args.run:
        with closing(connect()) as conn:
            tasks=[dict(row) for row in conn.execute("SELECT * FROM history_backfill_tasks WHERE status='PENDING' AND provider IN ('tencent','eastmoney','baostock') ORDER BY CASE period WHEN '1d' THEN 0 ELSE 1 END,CASE provider WHEN 'baostock' THEN 0 ELSE 1 END,id")]
        if args.provider:
            tasks=[task for task in tasks if task['provider']==args.provider]
        # BaoStock's anonymous session must not be logged out by another
        # concurrent request. Other public providers retain bounded parallelism.
        groups=([task for task in tasks if task['period']=='1d'],
                [task for task in tasks if task['provider']=='baostock'],
                [task for task in tasks if task['period']!='1d' and task['provider']!='baostock'])
        for group in groups:
            workers=1 if group and group[0]['provider']=='baostock' else 3
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for completed,_ in enumerate(pool.map(execute,group),1):
                    if completed%10==0:
                        report()
        out=report()
        print(json.dumps({'finished':True,'tasks':out['tasks']}),flush=True)


if __name__=='__main__':
    main()
