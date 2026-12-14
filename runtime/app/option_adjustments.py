"""Official-notice adjustment tables, not an option contract master/backtester.

Never infer a historical contract identity from a strike or a current quote.
Decimal table values are authoritative; do not reconstruct them from rounded
cash dividends. This module only resolves a declared pre-event specification.
"""
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
from pathlib import Path

from .db import connect, DATA_LAKE

NOTICES = (
    dict(key='sse-510300-20250618', underlying='510300', published_date='2025-06-17', effective_date='2025-06-18',
         expected_rows=14, url='https://www.sse.com.cn/assortment/options/disclo/update/c/c_20250617_10782153.shtml'),
    dict(key='sse-510300-20260119', underlying='510300', published_date='2026-01-16', effective_date='2026-01-19',
         expected_rows=17, url='https://www.sse.com.cn/assortment/options/disclo/update/c/c_20260116_10805396.shtml'),
)
VERSION = 'official-option-adjustments-1'
CONTRACT_PROBES=tuple(dict(key='sse-contracts-'+day,kind='risk_snapshot',date=day,
    url='https://query.sse.com.cn/commonQuery.do',params={'isPagination':'false','trade_date':day.replace('-',''),
    'sqlId':'SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L','contractSymbol':''})
    for day in ('2025-06-17','2025-06-18','2026-01-16','2026-01-19'))


def risk_snapshot_document(raw,spec):
    rows=json.loads(raw)['result']
    if not isinstance(rows,list) or not rows: raise ValueError('官方历史风险指标未返回合约列表')
    fields=('TRADE_DATE','SECURITY_ID','CONTRACT_ID','CONTRACT_SYMBOL')
    selected=[]
    for row in rows:
        if not all(row.get(k) for k in fields): raise ValueError('历史合约字段缺失')
        if str(row['TRADE_DATE']).replace('-','')[:8]!=spec['date'].replace('-',''):
            raise ValueError('接口返回日期与请求不符，不得把当日合约冒充历史合约')
        if str(row['CONTRACT_ID']).startswith('510300'):
            selected.append({k:str(row[k]) for k in fields})
    if not selected: raise ValueError('没有510300合约；不表示该日期不存在合约')
    meta=dict(date=spec['date'],records=selected,raw_sha256=hashlib.sha256(raw).hexdigest(),request=spec,
              unit_from_this_source=False)
    yield dict(document_type='option_contract_observation',source_item_id=spec['key'],
               title='上交所510300合约代码观察 '+spec['date'],source_name='上海证券交易所历史风险指标',
               source_url=spec['url'],body=json.dumps(meta,ensure_ascii=False),metadata=meta,version_metadata=meta,
               observed_at=spec['date'])


def number(value):
    try: result = Decimal(str(value))
    except InvalidOperation: raise ValueError('数值格式错误') from None
    if not result.is_finite() or result <= 0: raise ValueError('行权价和合约单位必须为有限正数')
    return result


def parse_notice(raw, spec):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw.decode('utf-8'), 'html.parser')
    text = soup.get_text(' ', strip=True)
    compact = re.sub(r'\s+', '', text)
    effective = date.fromisoformat(spec['effective_date'])
    if (f'{effective.year}年{effective.month}月{effective.day}日除息' not in compact or
        '沪深300ETF期权合约调整的公告' not in compact or '第12位由“M”调整为“A”' not in compact):
        raise ValueError('公告标的、生效日或 M→A 规则不匹配，禁止自动接纳')
    rows = []
    for table in soup.find_all('table'):
        if '原行权价' not in table.get_text() or '调整后合约单位' not in table.get_text(): continue
        for tr in table.find_all('tr'):
            cells = [re.sub(r'\s+', '', td.get_text()) for td in tr.find_all(['td','th'])]
            if not cells or not cells[0].isdigit(): continue
            if len(cells) != 5: raise ValueError('调整表列数变化')
            a,b,u,v = map(number, cells[1:])
            if u != u.to_integral_value() or v != v.to_integral_value(): raise ValueError('合约单位必须为整数')
            rows.append(dict(old_strike=str(a), new_strike=str(b), old_unit=int(u), new_unit=int(v)))
    if len(rows) != spec['expected_rows'] or len({r['old_strike'] for r in rows}) != len(rows):
        raise ValueError('公告调整表缺行或重复；图片表格不能猜测录入')
    return dict(version=VERSION, event_id=spec['key'], underlying=spec['underlying'],
                published_date=spec['published_date'], effective_date=spec['effective_date'],
                source_url=spec['url'], raw_sha256=hashlib.sha256(raw).hexdigest(),
                from_series='M', to_series='A', rows=rows,
                scope='仅适用生效日前已挂牌且生效日未到期、与表中原条款吻合的 M 系列合约',
                historical_contracts_verified=False)


def notice_document(raw, spec):
    event = parse_notice(raw, spec)
    yield dict(document_type='option_adjustment_notice', source_item_id=spec['key'],
               title='沪深300ETF期权调整 '+spec['effective_date'], source_url=spec['url'], source_name='上海证券交易所',
               published_at=spec['published_date'], body=json.dumps(event, ensure_ascii=False),
               metadata=event, version_metadata=event)


def load_events():
    result=[]
    with closing(connect()) as db:
        for row in db.execute("SELECT id,metadata_json,raw_path FROM source_documents WHERE document_type='option_adjustment_notice' ORDER BY published_at"):
            event=json.loads(row['metadata_json']); spec=next((s for s in NOTICES if s['key']==event.get('event_id')),None)
            if not spec: continue
            path=Path(row['raw_path']).resolve()
            if not path.is_relative_to((DATA_LAKE/'raw').resolve()): raise ValueError('公告原文不在主数据湖')
            # Reparse archived evidence: a changed metadata row is not an approval.
            actual=parse_notice(path.read_bytes(),spec)
            if event != actual: raise ValueError('公告原文与规范化条款不一致')
            result.append(dict(event, document_id=row['id']))
    return result


def load_observations():
    result={}
    with closing(connect()) as db:
        for row in db.execute("SELECT id,metadata_json,raw_path FROM source_documents WHERE document_type='option_contract_observation' ORDER BY id"):
            meta=json.loads(row['metadata_json']);spec=next((s for s in CONTRACT_PROBES if s['date']==meta.get('date')),None)
            if not spec:continue
            path=Path(row['raw_path']).resolve()
            if not path.is_relative_to((DATA_LAKE/'raw').resolve()):raise ValueError('合约原文不在主数据湖')
            actual=list(risk_snapshot_document(path.read_bytes(),spec))[0]['metadata']
            if actual!=meta:raise ValueError('历史合约原文与结构化数据不一致')
            result[meta['date']]=dict(meta,document_id=row['id'])
    return result


def bind_contracts(event,before,after):
    """Match unchanged SecurityID + documented M→A trade-code transition.

    Contract names independently carry the changed strike; the last five trade
    code digits intentionally do NOT change and cannot be read as the new strike.
    Units come from the official announcement, not the risk-indicator endpoint.
    """
    if not before['date'] < event['effective_date'] == after['date']:raise ValueError('快照日期不包围公告生效日')
    def indexed(snapshot):
        rows=snapshot['records'];values={r['SECURITY_ID']:r for r in rows}
        if len(values)!=len(rows):raise ValueError('快照合约编码重复')
        return values
    old=indexed(before);new=indexed(after);matched=[];unmatched=[]
    for key,b in old.items():
        a=new.get(key);code=b['CONTRACT_ID']
        if not a:unmatched.append(dict(contract_id=key,reason='调整日快照没有该编码，不能猜测摘牌日'));continue
        if not re.fullmatch(r'510300[CP]\d{4}M\d{5}',code) or a['CONTRACT_ID']!=code[:11]+'A'+code[12:]:
            unmatched.append(dict(contract_id=key,reason='代码变化不符合本公告 M→A 范围'));continue
        old_strike=Decimal(code[12:])/1000
        changes=[r for r in event['rows'] if number(r['old_strike'])==old_strike]
        if len(changes)!=1:unmatched.append(dict(contract_id=key,reason='原行权价不在公告表'));continue
        change=changes[0]; side='购' if code[6]=='C' else '沽'; month=int(code[9:11])
        old_name=re.search(side+str(month)+r'月(\d+)$',b['CONTRACT_SYMBOL'])
        new_name=re.search(side+str(month)+r'月(\d+)A$',a['CONTRACT_SYMBOL'])
        if (not old_name or not new_name or Decimal(old_name[1])/1000!=old_strike or
            Decimal(new_name[1])/1000!=number(change['new_strike'])):
            unmatched.append(dict(contract_id=key,reason='合约简称中的实际行权价与公告不一致'));continue
        matched.append(dict(contract_id=key,old_trade_code=code,new_trade_code=a['CONTRACT_ID'],
            old_name=b['CONTRACT_SYMBOL'],new_name=a['CONTRACT_SYMBOL'],**change,
            expiry_month='20'+code[7:9]+'-'+code[9:11],right=code[6]))
    return dict(event_id=event['event_id'],effective_date=event['effective_date'],before_date=before['date'],
                after_date=after['date'],records=matched,unmatched=unmatched,
                new_standard_count=sum(1 for k,v in new.items() if k not in old and len(v['CONTRACT_ID'])==17 and v['CONTRACT_ID'][11]=='M'),
                evidence=[dict(document_id=x['document_id'],raw_sha256=x['raw_sha256']) for x in (event,before,after)],
                method='合约编码同一性＋交易代码M→A＋新旧简称行权价＋官方公告单位表',
                availability_note='代码快照为日级资料；本记录不证明盘中发布时间，不得用作当日开盘前预测信号。',
                complete_contract_lifecycle=False,option_backtest_ready=False)


def verified_bindings(events=None):
    observations=load_observations();result=[]
    for event in (load_events() if events is None else events):
        # Only the explicitly collected pair is accepted; no generic nearest-date
        # interpolation over unknown contract changes.
        pairs={'sse-510300-20260119':('2026-01-16','2026-01-19'),
               'sse-510300-20250618':('2025-06-17','2025-06-18')}
        pair=pairs.get(event['event_id'])
        if pair and all(d in observations for d in pair):
            result.append(bind_contracts(event,observations[pair[0]],observations[pair[1]]))
    return result


def register_bindings():
    from .persistence import persist_source_documents
    items=verified_bindings()
    def docs():
        for item in items:
            yield dict(document_type='option_contract_adjustment_mapping',source_item_id=item['event_id'],
                title='已对应历史合约调整 '+item['effective_date'],source_name='上交所原始资料的本地关联结果',
                body=json.dumps(item,ensure_ascii=False),metadata=item,version_metadata=item)
    return persist_source_documents('local_cache','option_contract_bindings',VERSION,docs(),
        json.dumps(items,ensure_ascii=False),initialize_database=False)


def status():
    events=load_events()
    bindings=verified_bindings(events)
    return dict(version=VERSION, events=events, rule_rows=sum(len(e['rows']) for e in events),bindings=bindings,
                matched_contracts=sum(len(b['records']) for b in bindings),
                complete_history=False, option_backtest_ready=False,
                limitations=['目前只收录510300的2025-06-18、2026-01-19两次官方调整；不是全部历史。',
                             '已能核对的合约见下表；仍缺逐合约完整挂牌/摘牌历史与四腿连续报价。',
                             '未接入历史保证金和到期实物交割流水；规则计算器不是铁鹰历史回测。'])


def resolve(event, contract, as_of):
    """One declared event only. Result is a scenario, never verified identity.

    Dates use the exchange calendar date. Date-only announcements are made
    available the following day, preventing an assumed intraday release time.
    """
    for value in (as_of,contract.get('listed_date'),contract.get('expiry_date')):
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError('日期必须为YYYY-MM-DD')
    as_of=date.fromisoformat(as_of)
    effective=date.fromisoformat(event['effective_date']); published=date.fromisoformat(event['published_date'])
    listed=date.fromisoformat(contract['listed_date']); expiry=date.fromisoformat(contract['expiry_date'])
    if listed > expiry: raise ValueError('挂牌日不能晚于到期日')
    strike=number(contract['strike']); unit=number(contract['unit'])
    if unit != unit.to_integral_value(): raise ValueError('合约单位必须为整数')
    if contract.get('underlying')!=event['underlying']: raise ValueError('标的与公告不一致')
    result=dict(strike=str(strike),unit=int(unit),series=contract['series'],applied=False,
                event_id=event['event_id'],source_url=event['source_url'],raw_sha256=event['raw_sha256'],
                identity_verified=False, option_backtest_ready=False)
    if as_of <= published or as_of < effective:
        return dict(result,reason='尚未到调整生效日；不提前使用公告条款')
    if listed >= effective: return dict(result,reason='生效日或之后新挂牌，不套用老合约调整')
    if expiry < effective: return dict(result,reason='调整前已到期，不适用本次公告')
    if contract['series']!=event['from_series']: raise ValueError('不是公告的 M 系列；禁止重复调整或猜测 A/B 系列条款')
    match=[r for r in event['rows'] if number(r['old_strike'])==strike and number(r['old_unit'])==unit]
    if len(match)!=1: raise ValueError('原行权价或单位不在公告表内；需要该合约的历史资料')
    row=match[0]
    return dict(result,strike=row['new_strike'],unit=row['new_unit'],series=event['to_series'],
                applied=True,reason='按指定公告的原条款匹配；未证明输入对应某个真实历史合约')


def scenario(payload):
    if not isinstance(payload,dict) or not isinstance(payload.get('contract'),dict): raise ValueError('缺少合约条款对象')
    required={'listed_date','expiry_date','strike','unit','series','underlying'}
    if not required.issubset(payload['contract']) or not payload.get('as_of'): raise ValueError('缺少挂牌/到期/观察日或原合约条款')
    event=next((e for e in load_events() if e['event_id']==payload.get('event_id')),None)
    if not event: raise ValueError('公告尚未入库')
    return resolve(event,payload['contract'],payload['as_of'])
