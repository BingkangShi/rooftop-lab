"""Persistent forward simulation using the same frozen rules as backtests.

Advance only after a complete new session is stored. Replay from activation is
deterministic; earlier input hashes and results must remain unchanged. No fetch.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import copy
import hashlib
import json
import math
from pathlib import Path
import threading
import uuid
from .db import connect, DATA_LAKE
from .strategy_library import dumps, version
from .research import utcnow

TZ=timezone(timedelta(hours=8))
LOCK=threading.Lock()

class IntegrityError(ValueError):pass


def clock():return datetime.now(TZ)


def payload():
    with closing(connect()) as db:
        accounts=[]
        for row in db.execute('SELECT * FROM workflow_paper_accounts ORDER BY created_at DESC'):
            item=dict(row);item['config']=json.loads(item.pop('config_json'))
            item['result']=json.loads(item.pop('result_json'));item.pop('input_hashes_json')
            item['notify']=bool(item['notify']);accounts.append(item)
    return dict(accounts=accounts,worker_running=service.is_alive(),
                note='每60秒检查本地数据；完整交易日入库后推进。分钟策略按该日分钟顺序模拟成交。')


def create(value):
    ref=version(value.get('template_id'),value.get('revision'))
    if ref['archived']:raise ValueError('请先恢复归档策略')
    cfg=copy.deepcopy(ref['config'])
    if cfg['execution_mode']=='qfq_approx':raise ValueError('持续模拟盘请选择原价或价格/净值模式；前复权历史会随新事件改写')
    if type(value.get('notify',False)) is not bool:raise ValueError('邮件开关须为布尔值')
    # Even an account created mid-session never receives trades from before creation.
    start=(clock().date()+timedelta(days=1)).isoformat()
    key=value.get('request_key')
    if not isinstance(key,str) or len(key)!=32 or any(c not in '0123456789abcdef' for c in key):raise ValueError('需要32位请求标识')
    stamp=utcnow()
    with closing(connect()) as db,db:
        db.execute('INSERT OR IGNORE INTO workflow_paper_accounts(id,name,template_id,template_revision,config_json,status,notify,start_date,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (key,cfg['label'],ref['id'],ref['revision'],dumps(cfg),'ACTIVE',int(value.get('notify',False)),start,stamp,stamp))
    service.wake.set();return dict(id=key,start_date=start)


def control(value):
    if value.get('action') not in ('pause','resume','notifications','step'):raise ValueError('未知模拟盘操作')
    key=value.get('id')
    if value['action']=='step':
        service.wake.set();return dict(status='QUEUED_LOCAL_CHECK')
    with closing(connect()) as db,db:
        row=db.execute('SELECT id FROM workflow_paper_accounts WHERE id=?',(key,)).fetchone()
        if not row:raise ValueError('模拟账户不存在')
        if value['action']=='notifications':
            if type(value.get('enabled')) is not bool:raise ValueError('邮件开关须为布尔值')
            db.execute('UPDATE workflow_paper_accounts SET notify=?,revision=revision+1,updated_at=? WHERE id=?',(int(value['enabled']),utcnow(),key))
        else:
            db.execute('UPDATE workflow_paper_accounts SET status=?,revision=revision+1,updated_at=? WHERE id=?',('PAUSED' if value['action']=='pause' else 'ACTIVE',utcnow(),key))
    service.wake.set();return dict(id=key,status='SAVED')


def cutoff(cfg,instant):
    """Use the last session for which every member has a closed daily observation."""
    from .backtest_workflow import catalogue
    members={i['local_symbol']:i for i in catalogue()}
    ceiling=instant.date() if instant.hour>=18 else instant.date()-timedelta(days=1)
    latest=[]
    with closing(connect()) as db:
        for s in cfg['symbols']:
            item=members.get(s)
            if not item:raise ValueError(s+' 已不在研究池；请暂停账户或恢复该标的')
            if item['asset_type']=='FUND':
                row=db.execute('SELECT max(nav_date) FROM fund_nav_observations WHERE symbol=? AND nav_date<=?',(item['symbol'],str(ceiling))).fetchone()
            else:
                row=db.execute("SELECT max(trade_date) FROM market_daily_bars b JOIN data_sources d ON d.id=b.source_id WHERE asset_symbol=? AND adjust_mode='none' AND d.enabled=1 AND d.code NOT LIKE 'tdx%' AND trade_date<=?",(s,str(ceiling))).fetchone()
            if not row or not row[0]:return None
            latest.append(row[0])
    return min(latest)


def input_hashes(frames,calendar):
    def clean(v):
        if isinstance(v,dict):return {str(k):clean(x) for k,x in v.items() if k not in ('source_document_id','source_raw_path','raw_path','observed_at')}
        if isinstance(v,(list,tuple)):return [clean(x) for x in v]
        if hasattr(v,'item'):v=v.item()
        if isinstance(v,float) and not math.isfinite(v):return None
        return v
    result={}
    for i,day in enumerate(calendar):
        record={}
        for s,f in frames.items():
            row=f.iloc[i];bundle=f.attrs.get('cash_inputs',{})
            record[s]={'bar':{k:clean(row[k]) for k in ('open','high','low','close','volume','amount') if k in row},
                       'rules':clean(bundle.get('rules',{}).get(day,{}).get(s)),
                       'minutes':clean(bundle.get('minutes',{}).get('series',{}).get(s,{}).get(day)),
                       'actions':clean([e for e in bundle.get('review',{}).get('events',[]) if e.get('record_date',e.get('ex_date','9999'))<=day]),
                       'stock_actions':clean([e for e in (bundle.get('review',{}).get('stock_cash_dividend_bundle') or {}).get('events',[]) if e.get('record_date',e.get('ex_date','9999'))<=day])}
        result[day]=hashlib.sha256(dumps(record).encode()).hexdigest()
    return result


def advance(identifier,instant=None):
    from .backtest_workflow import VERSION
    from . import remote_backtest
    if not LOCK.acquire(blocking=False):return {'status':'BUSY'}
    try:
        with closing(connect()) as db:
            row=db.execute('SELECT * FROM workflow_paper_accounts WHERE id=?',(identifier,)).fetchone()
        if not row:raise ValueError('模拟账户不存在')
        row=dict(row)
        if row['status']!='ACTIVE':return {'status':'PAUSED'}
        cfg=json.loads(row['config_json']);end=cutoff(cfg,instant or clock())
        if not end or end<row['start_date'] or (row['through_date'] and end<=row['through_date']):return {'status':'WAITING_FOR_NEW_SESSION'}
        cfg.update(start_date=row['start_date'],end_date=end,_forward_account=True)
        cfg['validation']['mode']='none'
        remote_res=remote_backtest.run_remote_sandbox("workflow_execute",parameters=cfg)
        result=remote_res["result"]
        hashes=remote_res.get("input_hashes") or {}
        provenance=remote_res.get("provenance") or {}
        old_hashes=json.loads(row['input_hashes_json'])
        if any(hashes.get(day)!=h for day,h in old_hashes.items()):raise IntegrityError('已记账区间的行情或规则发生变化；账户已停止推进，原记录保留。请核对数据后另建账户')
        old=json.loads(row['result_json'])
        # Detect an engine change that would rewrite existing trades or balances.
        for key in ('equity_curve','account_curve','trades','account_ledger'):
            if old.get(key) and result[key][:len(old[key])]!=old[key]:raise IntegrityError('引擎重算与既有模拟账本不同；原记录保留，请检查策略版本或另建账户')
        result.update(config={**cfg,'version':VERSION},data_provenance=provenance)
        events=[]
        for signal in result.get('signals',[]):
            if signal['date'][:10] < row['start_date']:continue
            for symbol,weight in signal['targets'].items():
                quantity=sum(t['quantity']*(1 if t['side']=='BUY' else -1) for t in result.get('trades',[]) if t['symbol']==symbol and t['time']<=signal['date'])
                if quantity<=1e-8:events.append(('ENTRY:'+signal['date']+':'+symbol,'ENTRY',dict(date=signal['date'],symbol=symbol,weight=weight,held=False)))
        for event in result.get('events',[]):
            if event.get('kind') in ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','ACCOUNT_RISK_EXIT','ACCOUNT_DRAWDOWN_HALT','DAILY_LOSS','RISK_SIGNAL'):
                events.append(('RISK:'+event['date']+':'+event.get('symbol','ACCOUNT')+':'+event['kind'],'RISK',event))
        for symbol,why in result.get('pending_exits',{}).items():
            events.append(('RISK:'+end+':'+symbol+':'+why,'RISK',dict(date=end,symbol=symbol,reason=why)))
        # Include every blocked/fill record so a paused or restarted server loses no audit trail.
        for i,trade in enumerate(result.get('trades',[])):
            events.append(('TRADE:'+str(i),'TRADE',trade))
            if trade['side']=='BUY':events.append(('BUY:'+str(i),'ENTRY',dict(date=trade['time'],symbol=trade['symbol'],reason='模拟买入已记账',quantity=trade['quantity'])))
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            changed=db.execute('UPDATE workflow_paper_accounts SET through_date=?,updated_at=?,input_hashes_json=?,result_json=?,error=NULL,revision=revision+1 WHERE id=? AND revision=? AND status=\'ACTIVE\'',
                (end,utcnow(),dumps(hashes),dumps(result),identifier,row['revision'])).rowcount
            if not changed:return {'status':'CONFIG_CHANGED_DURING_CHECK'}
            for key,kind,event in events:
                db.execute('INSERT OR IGNORE INTO workflow_paper_events(account_id,event_key,kind,payload_json,created_at) VALUES(?,?,?,?,?)',(identifier,key,kind,dumps(event),utcnow()))
        return dict(status='ADVANCED',through_date=end,trades=len(result.get('trades',[])))
    except ValueError as exc:
        with closing(connect()) as db,db:
            db.execute('UPDATE workflow_paper_accounts SET error=?,updated_at=? WHERE id=?',(str(exc),utcnow(),identifier))
            if isinstance(exc,IntegrityError):db.execute("UPDATE workflow_paper_accounts SET status='NEEDS_REVIEW' WHERE id=? AND status='ACTIVE'",(identifier,))
        return {'status':'DATA_REQUIRED','error':str(exc)}
    finally:LOCK.release()


def notifications(instant=None,connection_factory=None):
    """Per-strategy candidate/risk alerts, with current-date and quote-age gates."""
    from .mail_delivery import smtp_status,queue_alert
    from .portfolio_valuation import clock_key
    instant=instant or clock()
    if not smtp_status()['send_enabled']:return []
    sent=[]
    with closing((connection_factory or connect)()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workflow_paper_accounts'").fetchone():return []
        latest_signal_day=str(instant.date())
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='trading_calendar'").fetchone():
            ceiling=instant.date() if instant.hour>=18 else instant.date()-timedelta(days=1)
            latest=db.execute("SELECT max(trade_date) FROM trading_calendar WHERE market='CN' AND is_open=1 AND trade_date<=?",(str(ceiling),)).fetchone()[0]
            # A missing calendar is not permission to forward ancient signals.
            latest_signal_day=latest if latest and (instant.date()-datetime.fromisoformat(latest).date()).days<=10 else str(instant.date())
        accounts=[dict(r) for r in db.execute("SELECT * FROM workflow_paper_accounts WHERE status='ACTIVE' AND notify=1")]
        for a in accounts:
            cfg=json.loads(a['config_json']);result=json.loads(a['result_json']);risk=cfg['risk']
            # Entry alerts include unheld candidates. Older backfill never sends stale signals.
            for e in db.execute("SELECT * FROM workflow_paper_events WHERE account_id=? AND kind IN ('ENTRY','RISK')",(a['id'],)):
                event=json.loads(e['payload_json'])
                if event.get('date','')[:10]!=latest_signal_day:continue
                key='paper:'+a['id']+':'+e['event_key']
                body=f"（模型输出）策略：{a['name']} v{a['template_revision']}\n信号：{e['kind']}；{event.get('symbol','账户')}；时点：{event['date']}\n详情：{dumps(event)}\n请人工查看策略及专属风控；这条提醒不会执行交易。"
                if queue_alert(key,'[RoofTop Lab] '+a['name']+' 策略信号',body):sent.append(key)
            for s,p in result.get('held_at_end',{}).items():
                quotes=db.execute('''SELECT q.price,q.observed_at,q.raw_path FROM quote_snapshots q JOIN data_sources d ON d.id=q.source_id
                 WHERE q.asset_symbol=? AND d.enabled=1 AND d.code NOT LIKE 'tdx%' ORDER BY q.observed_at DESC LIMIT 4''',(s,)).fetchall()
                for quote in quotes:
                    try:
                        age=(instant-clock_key(quote['observed_at'])[0]).total_seconds()
                        raw=Path(quote['raw_path'] or '')
                        if not 0<=age<=300 or not raw.is_file() or not raw.resolve().is_relative_to(DATA_LAKE.resolve()):continue
                        price=quote['price']
                        if not math.isfinite(price) or price<=0:continue
                    except (TypeError,ValueError,OSError):continue
                    cost=p['entry_price'];peak=p['peak_price']
                    why='STOP_LOSS' if price<=cost*(1-risk['stop_loss_pct']) else 'TAKE_PROFIT' if price>=cost*(1+risk['take_profit_pct']) else 'TRAILING_STOP' if price<=peak*(1-risk['trailing_stop_pct']) else None
                    if why:
                        key=f"paper:{a['id']}:live:{instant.date()}:{s}:{why}"
                        body=f"（模型输出）{a['name']} v{a['template_revision']}：{s} {why}\n报价 {price}，时间 {quote['observed_at']}；模拟成本 {cost}；收盘记录最高价 {peak}。\n止损 {cost*(1-risk['stop_loss_pct']):.4f}，止盈 {cost*(1+risk['take_profit_pct']):.4f}，移动止损 {peak*(1-risk['trailing_stop_pct']):.4f}。\n请人工复核；不会发送交易指令。"
                        if queue_alert(key,'[RoofTop Lab] '+a['name']+' 风控提醒',body):sent.append(key)
                    break
    return sent


class PaperService(threading.Thread):
    def __init__(self):
        super().__init__(name='workflow-paper',daemon=True);self.wake=threading.Event();self.stopping=threading.Event()
    def stop(self):self.stopping.set();self.wake.set()
    def run(self):
        while not self.stopping.is_set():
            try:
                with closing(connect()) as db:
                    has_table = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_paper_accounts'"
                    ).fetchone()
                    keys = (
                        [r[0] for r in db.execute("SELECT id FROM workflow_paper_accounts WHERE status='ACTIVE'")]
                        if has_table
                        else []
                    )
                for key in keys:
                    if self.stopping.is_set():break
                    try:advance(key)
                    except Exception as exc:
                        with closing(connect()) as db,db:db.execute('UPDATE workflow_paper_accounts SET error=? WHERE id=?',('本地推进失败：'+type(exc).__name__,key))
            except Exception:
                pass
            self.wake.wait(60);self.wake.clear()

service=PaperService()
