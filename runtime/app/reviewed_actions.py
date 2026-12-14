"""Register already-reviewed local ETF decisions; never approve pending drafts.

This bridge is deliberately separate from the fixed-ten-ETF experiment gate.
Every original decision, draft and cited source remains immutable. No network.
"""
import copy
from contextlib import closing
import hashlib
import json
from pathlib import Path

from . import etf_action_evidence as evidence
from .db import DATA_LAKE, connect

VERSION = 'workflow-reviewed-actions-1'
ACCEPTED = 'ACCEPTED_WITHIN_DECLARED_ARCHIVED_SOURCE_SCOPE'


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False).encode()).hexdigest()


def economics(bundle):
    """Ignore approval annotations only, not dates, amounts or source identity."""
    result = copy.deepcopy(bundle)
    result.pop('digest', None)
    for row in result['coverage']:
        row.pop('status', None)
        row['evidence'] = sorted(row['evidence'], key=digest)
    for event in result['events']:
        check = event['verification']
        check.pop('status', None)
        check.pop('verified_fields', None)
        check['sources'] = sorted(check['sources'], key=digest)
    result['events'] = sorted(result['events'], key=lambda x: x['id'])
    return result


def read_decision(path, db, lake=DATA_LAKE):
    lake = Path(lake).resolve(strict=True)
    allowed = lake / 'research/etf_daily_actions'
    path = Path(path).resolve(strict=True)
    if not path.is_relative_to(allowed) or path.stat().st_size > 2_000_000:
        raise ValueError('核对决定必须是本数据湖内的小型 JSON 文件')
    raw = path.read_bytes()
    decision = json.loads(raw)
    if decision.get('schema') != 'single-etf-coverage-decision-1' or decision.get('decision') != ACCEPTED:
        raise ValueError('仅接入已接受的单标的核对决定；不自动批准草稿')
    draft_path = Path(decision['draft_path'])
    if not draft_path.is_absolute():
        draft_path = lake.parent / draft_path
    draft_path = draft_path.resolve(strict=True)
    if not draft_path.is_relative_to(allowed) or draft_path.stat().st_size > 2_000_000:
        raise ValueError('核对草稿路径或大小不合规')
    draft_raw = draft_path.read_bytes()
    if hashlib.sha256(draft_raw).hexdigest() != decision.get('draft_sha256'):
        raise ValueError('原始核对草稿已改变')
    draft = json.loads(draft_raw)
    calculated = digest({k:v for k,v in draft.items() if k not in ('created_at','decision_digest')})
    if calculated != draft.get('decision_digest') or calculated != decision.get('draft_decision_digest'):
        raise ValueError('核对决定与草稿摘要不一致')
    bundle = decision['accepted_symbol_bundle']
    symbol, start, end = (decision[k] for k in ('symbol','start','end'))
    if (draft.get('symbol'),draft.get('start'),draft.get('end')) != (symbol,start,end):
        raise ValueError('核对决定改变了草稿的标的或区间')
    if economics(bundle) != economics(draft['candidate_bundle']):
        raise ValueError('核对决定改变了原始条款或引用，需重新核对')
    checked = evidence.validate_bundle(bundle, [symbol], start, end, db, lake/'raw/documents')
    return dict(version=VERSION, decision_sha256=hashlib.sha256(raw).hexdigest(),
                decision_path=str(path), verified_bundle=checked,
                limitations=decision.get('limitations', []),
                accounting_field_evidence=decision.get('accepted_accounting_field_evidence', []),
                source_scope=decision.get('scope'), full_ten_etf_approved=False,
                raw_decision=decision)


def registered_metadata(row, raw_root):
    """Check the registration envelope as well as each cited primary source."""
    meta = json.loads(row['metadata_json'])
    if meta.get('version') != VERSION:
        return meta  # Legacy full-bundle reviews retain their existing validator.
    path = Path(row['raw_path']).resolve(strict=True)
    if not path.is_relative_to(Path(raw_root).resolve(strict=True)) or path.stat().st_size > 4_000_000:
        raise ValueError('已接入核对资料的存档路径异常')
    saved = json.loads(path.read_bytes())
    if saved.get('registration') != meta:
        raise ValueError('已接入核对资料与原始存档不一致')
    if economics(saved['decision']['accepted_symbol_bundle']) != economics(meta['verified_bundle']):
        raise ValueError('已接入核对资料的条款发生变化')
    return meta


def register(paths, *, write=False):
    """Explicit CLI operation. Idempotent, backup before first production write."""
    with closing(connect()) as db:
        checked = [read_decision(path, db) for path in paths]
        existing = {json.loads(r[0]).get('decision_sha256') for r in db.execute(
            "SELECT metadata_json FROM source_documents WHERE document_type='workflow_cash_review'")}
    pending = {r['decision_sha256']:r for r in checked if r['decision_sha256'] not in existing}
    result = {'checked':len(checked),'new':len(pending),'written':0,'reviews':[
        {'symbol':r['verified_bundle']['universe'][0],
         'start':r['verified_bundle']['coverage'][0]['start'],
         'end':r['verified_bundle']['coverage'][0]['end'],
         'events':len(r['verified_bundle']['events'])} for r in checked]}
    if not write or not pending:
        return result
    from scripts.collect_subjective_stock_daily import backup
    from .persistence import persist_source_documents
    result['backup_path'] = backup(DATA_LAKE)
    for row in pending.values():
        row = copy.deepcopy(row)
        decision = row.pop('raw_decision')
        symbol = row['verified_bundle']['universe'][0]
        envelope = json.dumps({'registration':row,'decision':decision},ensure_ascii=False,allow_nan=False)
        saved = persist_source_documents('local_cache','workflow_cash_review',row['decision_sha256'],[{
            'source_item_id':row['decision_sha256'],'document_type':'workflow_cash_review',
            'title':symbol+' 已核对分红与份额资料（虚拟回测）','body':envelope,
            'source_name':'本地已核对历史资料','metadata':row,'version_metadata':row}],
            envelope,initialize_database=False)
        result['written'] += 1
    return result
