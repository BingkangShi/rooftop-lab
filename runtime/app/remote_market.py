"""Read remote operator outputs into the application's existing market cache."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import quote, urlencode
import uuid

from . import data_backend_client as backend
from .db import DATA_LAKE

PERIODS = {'daily': '1d', 'qfq': '1d', **{'minute_' + str(n): str(n) + 'm' for n in (1, 5, 15, 30, 60)}}
TERMINAL = {'succeeded', 'failed', 'timed_out', 'interrupted', 'cancelled'}


def enabled():
    settings = backend.config()
    return bool(settings and settings.get('enabled', True) and settings.get('remote_market') is True)


def supports(item):
    return (item.get('asset_type') in ('EQUITY', 'ETF', 'INDEX')
            and re.fullmatch(r'(?:SHSE|SZSE|BJSE)\.[0-9]{6}', item.get('symbol', '')) is not None)


def supports_history(spec):
    items = spec.get('instruments', [])
    return (spec.get('provider', 'emquant') == 'emquant' and spec.get('dataset') in PERIODS
            and 1 <= len(items) <= 10 and all(supports(item) for item in items)
            and (not (spec['dataset'].startswith('minute_') or spec['dataset'] == 'qfq') or len(items) == 1))


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temporary.replace(path)


@contextmanager
def _locked(path):
    """OS-owned locks disappear if a sync worker is killed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b'0'); handle.flush()
        handle.seek(0)
        from . import platform_adapter
        platform_adapter.lock_file(handle, non_blocking=True)
        try:
            yield
        finally:
            handle.seek(0)
            platform_adapter.unlock_file(handle)


def _pending(state, *, note='数据后端任务仍在运行，下次同步继续读取同一任务'):
    return {'status': 'PARTIAL', 'rows': 0, 'backend_job_id': state.get('job_id'),
            'backend_job_status': state.get('status', 'queued'), 'backend_result_pending': True,
            'note': note, 'source': 'data_backend:emquant'}


def _fetch(operator, inputs, *, channel, generation, allowed, wait_seconds, existing_job_id=None):
    settings = backend.config()
    client = hashlib.sha256(settings.get('api_key', '').encode()).hexdigest()
    identity = hashlib.sha256((settings.get('base_url', '') + '|' + client + '|' + channel).encode()).hexdigest()
    folder = DATA_LAKE / 'cache' / 'data_backend' / 'market_jobs' / identity
    path = folder / 'state.json'
    deadline = time.monotonic() + wait_seconds
    with _locked(folder / 'state.lock'):
        state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        # Pending jobs retain both their original inputs and idempotency key across polling rounds.
        if not state or (existing_job_id and state.get('job_id') != existing_job_id) or (state.get('generation') != generation and state.get('status') in TERMINAL
                         and (state.get('status') != 'succeeded' or state.get('applied'))):
            state = {'operator': operator, 'input': inputs, 'generation': generation,
                     'idempotency_key': 'app-market:' + identity + ':' + hashlib.sha256(str(generation).encode()).hexdigest()[:24],
                     'status': 'queued', 'pages': [], 'seen_cursors': [], 'cursor': '', 'complete': False, 'applied': False}
            if existing_job_id:
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', str(existing_job_id)):
                    raise ValueError('REMOTE_MARKET_INVALID_JOB')
                state['job_id'] = existing_job_id
            _save(path, state)

        def request(route, body=None):
            allowed()
            remaining = deadline - time.monotonic()
            if remaining <= .1:
                raise TimeoutError('REMOTE_MARKET_WAIT_LIMIT')
            return backend.request(route, body=body, timeout=min(5, remaining))

        try:
            if not state.get('job_id'):
                job = request('/v1/operator-jobs', {'operator': state['operator'], 'input': state['input'],
                              'idempotency_key': state['idempotency_key']})
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', str(job.get('job_id', ''))):
                    raise ValueError('REMOTE_MARKET_INVALID_JOB')
                if job.get('operator') != state['operator'] or job.get('input') != state['input']:
                    raise ValueError('REMOTE_MARKET_JOB_MISMATCH')
                state.update(job_id=job['job_id'], status=job['status'], expected_records=job.get('record_count'),
                             error=job.get('error'), error_code=job.get('error_code'))
                _save(path, state)
            while state['status'] not in TERMINAL:
                job = request('/v1/operator-jobs/' + quote(state['job_id'], safe=''))
                if job.get('operator') != state['operator'] or job.get('input') != state['input']:
                    raise ValueError('REMOTE_MARKET_JOB_MISMATCH')
                state.update(status=job['status'], expected_records=job.get('record_count'),
                             error=job.get('error'), error_code=job.get('error_code'))
                _save(path, state)
                if state['status'] not in TERMINAL:
                    time.sleep(min(1, max(0, deadline - time.monotonic())))
            if state['status'] != 'succeeded':
                return None, state, path, {'status': 'FAILED', 'rows': 0, 'backend_job_id': state['job_id'],
                    'backend_job_status': state['status'], 'error_code': state.get('error_code'),
                    'error': '数据后端任务失败：' + (state.get('error') or state['status'])}
            while not state['complete']:
                page = request('/v1/operator-jobs/' + state['job_id'] + '/records?' + urlencode({'limit': 500, 'cursor': state['cursor']}))
                items = page.get('items')
                if not isinstance(items, list) or len(items) > 500:
                    raise ValueError('REMOTE_MARKET_INVALID_PAGE')
                cursor = page.get('next_cursor')
                if cursor is not None and (not isinstance(cursor, str) or not cursor or cursor in state.get('seen_cursors', []) or cursor == state['cursor']):
                    raise ValueError('REMOTE_MARKET_INVALID_CURSOR')
                name = 'page-' + str(len(state['pages'])) + '.json'
                _save(folder / name, items)
                state['pages'].append(name)
                if cursor is not None:
                    state.setdefault('seen_cursors', []).append(cursor)
                state.update(cursor=cursor, complete=cursor is None)
                _save(path, state)
            records = []
            for name in state['pages']:
                if not re.fullmatch(r'page-[0-9]+\.json', name):
                    raise ValueError('REMOTE_MARKET_INVALID_CACHE')
                records.extend(json.loads((folder / name).read_text(encoding='utf-8')))
            if state.get('expected_records') is not None and len(records) != state['expected_records']:
                raise ValueError('REMOTE_MARKET_RECORD_COUNT_MISMATCH')
            return records, state, path, None
        except backend.BackendError as exc:
            if exc.code and exc.code.startswith(('HTTP_4', 'UNAUTHORIZED')):
                return None, state, path, {'status': 'FAILED', 'rows': 0, 'error': str(exc),
                    'backend_job_id': state.get('job_id'), 'backend_job_status': 'failed'}
            return None, state, path, _pending(state, note='数据后端任务已保留，下次同步继续；不会重复提交下载')
        except TimeoutError:
            return None, state, path, _pending(state, note='数据后端任务已保留，下次同步继续；不会重复提交下载')


def clean_spec(spec):
    return {key: value for key, value in spec.items() if not key.startswith('backend_')}


def prepare_batch(job, specs, instruments):
    """Publish the update universe and create one visible backend batch."""
    market_specs = [clean_spec(spec) for spec in specs if spec.get('dataset') != 'source_documents']
    if not market_specs:
        return specs
    publish_universe(instruments)
    batch = backend.request('/v1/sync/jobs', body={'specs': market_specs,
        'region': job.get('network_region', 'all'), 'idempotency_key': 'application-sync:' + job['id']}, timeout=120)
    batch_id = batch['job_id']
    if not batch.get('tasks'):
        batch = backend.request('/v1/sync/jobs/' + quote(batch_id, safe=''), timeout=120)
    children = {}
    for task in batch.get('tasks', []):
        spec = task.get('spec')
        if isinstance(spec, dict) and task.get('operator_job_id'):
            key = json.dumps(clean_spec(spec), sort_keys=True, ensure_ascii=False)
            children[key] = task['operator_job_id']
    if len(children) != len({json.dumps(spec, sort_keys=True, ensure_ascii=False) for spec in market_specs}):
        raise ValueError('REMOTE_MARKET_BATCH_NOT_READY')
    result = []
    for spec in specs:
        clean = clean_spec(spec)
        if spec.get('dataset') == 'source_documents':
            result.append(spec)
        else:
            result.append({**clean, 'backend_batch_id': batch_id,
                'backend_job_id': children[json.dumps(clean, sort_keys=True, ensure_ascii=False)]})
    _save(DATA_LAKE / 'cache' / 'market_sync' / ('backend-' + job['id'] + '.json'),
          {'backend_batch_id': batch_id, 'created_at': datetime.now().isoformat()})
    return result


def publish_universe(instruments=None):
    from contextlib import closing
    from .db import connect
    from .data_sync import universe, watchlist
    instruments = instruments if instruments is not None else universe()
    watched = {item['symbol'] for item in watchlist()}
    with closing(connect()) as db:
        cursors = {}
        for row in db.execute('SELECT symbol,dataset,through_date FROM market_sync_cursors'):
            cursors.setdefault(row[0], {})[row[1]] = row[2]
    items = [{**item, 'watchlist': item['symbol'] in watched,
              'sync_cursors': cursors.get(item['symbol'], {})} for item in instruments]
    return backend.request('/v1/sync/universe', body={'items': items, 'replace': False}, timeout=60)


def cancel_batch(identifier):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', str(identifier)):
        raise ValueError('无效的更新任务编号')
    file = DATA_LAKE / 'cache' / 'market_sync' / ('backend-' + identifier + '.json')
    if file.is_file():
        value = json.loads(file.read_text(encoding='utf-8'))
        return backend.request('/v1/sync/jobs/' + quote(value['backend_batch_id'], safe='') + '/cancel', body={})


def sync(spec, task_id):
    """Download in the data backend; populate only the application cache here."""
    from contextlib import closing
    from .db import connect
    from .data_sources import sync_worker as worker, reference_series as refs
    inputs = {'spec': clean_spec(spec)}
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    records, state, path, pending = _fetch('market.sync', inputs,
        channel='sync:' + digest, generation=str(task_id), allowed=worker.allowed, wait_seconds=35,
        existing_job_id=spec.get('backend_job_id'))
    if pending:
        return pending
    rows, values = [], []
    actual_providers = set()
    symbols = {item['symbol'] for item in spec['instruments']}
    for record in records:
        metadata = record.get('metadata', {})
        if metadata.get('operator') != 'market.sync' or metadata.get('operator_job_id') != state['job_id']:
            raise ValueError('REMOTE_MARKET_RECORD_MISMATCH')
        row = metadata.get('sdk_row')
        value = metadata.get('series_row')
        if row is not None or value is not None:
            actual_providers.add(metadata.get('provider', spec.get('provider', 'emquant')))
        if row is not None:
            if not isinstance(row, dict):
                raise ValueError('REMOTE_MARKET_INVALID_ROW')
            if spec['instruments'][0]['asset_type'] != 'FUND' and row.get('symbol') not in symbols:
                raise ValueError('REMOTE_MARKET_RECORD_MISMATCH')
            rows.append(row)
        elif value is not None:
            if not isinstance(value, list) or len(value) != 4 or value[0] not in symbols or not spec['start'] <= value[1] <= spec['end']:
                raise ValueError('REMOTE_MARKET_INVALID_SERIES')
            values.append(value)
    provider = spec.get('provider', spec['instruments'][0].get('provider', 'emquant'))
    if len(actual_providers) > 1:
        raise ValueError('REMOTE_MARKET_MIXED_PROVIDERS')
    if actual_providers:
        provider = next(iter(actual_providers))
    stored, raw = worker.archive(rows + values, spec, task_id, 'data_backend.market.sync',
        {'job_id': state['job_id'], 'backend_batch_id': spec.get('backend_batch_id')},
        'emquant' if provider == 'emquant' else ('akshare' if provider == 'fund_nav' else refs.SOURCES[provider][0]))
    if provider == 'fund_nav' or spec['instruments'][0]['asset_type'] == 'FUND':
        result = worker.store_fund_nav(rows, spec, stored)
    elif values:
        source = refs.SOURCES[provider][0]
        observed = worker.sync.now()
        with closing(connect()) as db, db:
            sid = db.execute('SELECT id FROM data_sources WHERE code=?', (source,)).fetchone()[0]
            db.executemany('INSERT OR REPLACE INTO research_series_observations VALUES(?,?,?,?,?,?,?)',
                          [(*value, sid, observed, stored['raw_path']) for value in values])
            for symbol in {value[0] for value in values}:
                db.execute('INSERT INTO market_sync_cursors VALUES(?,?,?,?) ON CONFLICT(symbol,dataset) DO UPDATE SET through_date=MAX(through_date,excluded.through_date),updated_at=excluded.updated_at',
                    (symbol, 'daily', max(value[1] for value in values if value[0] == symbol), observed))
        result = {'status': 'SUCCESS', 'rows': len(values), 'raw_path': stored['raw_path']}
    else:
        normal_spec = {**spec, 'source': refs.SOURCES[provider][0]} if provider in refs.SOURCES else spec
        if provider == 'cnindex_components':
            normal_spec = {**normal_spec, 'cursor_dataset': 'daily_cnindex_components'}
        result = (worker.normalize_minutes(rows, normal_spec, stored, raw) if spec['dataset'].startswith('minute_')
                  else worker.normalize(rows, normal_spec, stored, worker.sync.now()))
    _applied(state, path)
    return {**result, 'backend_job_id': state['job_id'], 'backend_batch_id': spec.get('backend_batch_id'),
            'source': 'data_backend:' + provider}


def _sdk_rows(envelopes, state):
    inputs = state['input']; operator = state['operator']; symbols = set(inputs['symbols'])
    expected_type = 'quote' if operator == 'emquant.quotes' else ('daily_bar' if inputs['period'] == '1d' else 'minute_bar')
    rows = []
    for record in envelopes:
        payload = record.get('payload', {}); meta = record.get('metadata', {})
        if (record.get('data_type') != expected_type or record.get('source', {}).get('name') != 'emquant'
                or meta.get('operator') != operator or meta.get('operator_job_id') != state['job_id']
                or payload.get('asset_symbol') not in symbols):
            raise ValueError('REMOTE_MARKET_RECORD_MISMATCH')
        stamp = payload.get('observed_at') if expected_type == 'quote' else record.get('event_time')
        instant = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
        if instant.tzinfo is None:
            raise ValueError('REMOTE_MARKET_TIMEZONE_REQUIRED')
        if expected_type == 'quote':
            rows.append({'symbol': payload['asset_symbol'], 'created_at': stamp, 'price': payload.get('price'),
                         'pre_close': payload.get('previous_close'), **{k: payload.get(k) for k in ('open', 'high', 'low')},
                         'cum_volume': payload.get('volume'), 'cum_amount': payload.get('amount')})
        else:
            if payload.get('adjust_mode') != inputs['adjust'] or meta.get('period') != inputs['period']:
                raise ValueError('REMOTE_MARKET_ADJUSTMENT_MISMATCH')
            if inputs['adjust'] != 'none' and meta.get('adjustment_anchor') != inputs['end'][:10]:
                raise ValueError('REMOTE_MARKET_ADJUSTMENT_ANCHOR_MISMATCH')
            # Existing daily normalization reads local calendar dates from eob.
            from .data_sync import TZ
            rows.append({'symbol': payload['asset_symbol'], 'eob': instant.astimezone(TZ).isoformat(),
                         **{k: payload.get(k) for k in ('open', 'high', 'low', 'close', 'volume', 'amount')}})
    return rows


def _applied(state, path):
    with _locked(path.parent / 'state.lock'):
        current = json.loads(path.read_text(encoding='utf-8'))
        if current.get('job_id') == state['job_id']:
            current['applied'] = True
            _save(path, current)


def history(spec, task_id):
    from .data_sources import sync_worker as worker
    if not supports_history(spec):
        raise ValueError('REMOTE_MARKET_UNSUPPORTED_HISTORY')
    inputs = {'symbols': [item['symbol'] for item in spec['instruments']], 'start': spec['start'], 'end': spec['end'],
              'period': PERIODS[spec['dataset']], 'adjust': 'qfq' if spec['dataset'] == 'qfq' else 'none'}
    identity = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    envelopes, state, path, pending = _fetch('emquant.history', inputs, channel='history:' + identity,
        generation=str(task_id), allowed=worker.allowed, wait_seconds=35)
    if pending:
        return pending
    rows = _sdk_rows(envelopes, state)
    stored, raw = worker.archive(rows, spec, task_id, 'data_backend.emquant.history',
                                {'job_id': state['job_id'], **state['input'], 'envelope_cache': str(path.parent)})
    result = (worker.normalize_minutes(rows, spec, stored, raw) if spec['dataset'].startswith('minute_')
              else worker.normalize(rows, spec, stored, worker.sync.now()))
    _applied(state, path)
    return {**result, 'backend_job_id': state['job_id'], 'source': 'data_backend:emquant'}


def live(kind, items):
    from .data_sources import sync_worker as worker
    if kind not in ('quotes', 'minutes') or not items or not all(supports(item) for item in items):
        raise ValueError('REMOTE_MARKET_UNSUPPORTED_LIVE')
    symbols = sorted(item['symbol'] for item in items)
    end = datetime.now(worker.sync.TZ); begin = end - timedelta(minutes=3)
    inputs = {'symbols': symbols}
    if kind == 'minutes':
        inputs.update(start=begin.strftime('%Y-%m-%d %H:%M:%S'), end=end.strftime('%Y-%m-%d %H:%M:%S'), period='1m', adjust='none')
    interval = max(15, int(worker.sync.settings().get('minute_poll_seconds', 30) or 30)) if kind == 'minutes' else max(1, int(worker.sync.settings()['poll_seconds']))
    if backend.read_only():
        worker.allowed()
        response = backend.request('/v1/market/live?' + urlencode({'symbols': ','.join(symbols), 'kind': kind,
            'start': begin.isoformat(), 'end': end.isoformat()}), timeout=7)
        rows, envelopes = response['rows'], response['records']
        state, path, pending = {'job_id': None, 'status': 'succeeded'}, None, None
    else:
        envelopes, state, path, pending = _fetch('emquant.quotes' if kind == 'quotes' else 'emquant.history', inputs,
            channel='live:' + kind + ':' + ','.join(symbols), generation=int(end.timestamp()) // interval,
            allowed=worker.allowed, wait_seconds=7)
        if not pending:
            rows = _sdk_rows(envelopes, state)
    if pending:
        return {**pending, 'requested': len(items), 'received': 0, 'kind': kind}
    lookup = {item['symbol']: item for item in items}
    raw = worker.sync.dumps({'source': 'data_backend:emquant', 'job_id': state['job_id'], 'records': envelopes}).encode('utf-8')
    worker.market._raw_path('emquant', 'remote_watchlist_' + kind).write_bytes(raw)
    received = set(); row_count = 0
    if kind == 'quotes':
        normalized = []
        for row in rows:
            item = lookup[row['symbol']]
            value = worker.bridge.normalize_tick(row)
            value.update(symbol=item['local_symbol'], name=item['name'])
            normalized.append(value); received.add(item['symbol'])
        if normalized:
            worker.market._write_quotes(normalized, raw, 'emquant')
        row_count = len(normalized)
    else:
        grouped = {}
        for row in rows:
            item = lookup[row['symbol']]
            value = worker.bridge.normalize_bar(row)
            value['symbol'] = item['local_symbol']
            grouped.setdefault(item['local_symbol'], []).append(value); received.add(item['symbol'])
        for symbol, values in grouped.items():
            worker.market._write_minutes(symbol, values, raw, 'emquant')
            row_count += len(values)
    if path is not None:
        _applied(state, path)
    return {'status': 'SUCCESS' if len(received) == len(items) else 'PARTIAL', 'rows': row_count,
            'received': len(received), 'requested': len(items), 'updated_at': worker.sync.now(), 'kind': kind,
            'source': 'data_backend:emquant', 'backend_job_id': state['job_id']}


_LIVE_SYM_CACHE: dict = {'ts': 0.0, 'sym_to_local': {}, 'name_by_local': {}}
_OVERVIEW_LIVE_QSYMS: tuple[str, ...] = (
    'SHSE.000001', 'SZSE.399001', 'SZSE.399006', 'SHSE.000688', 'BJSE.899050',
    'HKI.HSI', 'HKI.HSTECH', 'USI.DJI', 'USI.GSPC', 'USI.IXIC',
    'CRYPTO.BTCUSD', 'CRYPTO.ETHUSD',
    'CNGB.1Y', 'CNGB.2Y', 'CNGB.10Y', 'USGB.2Y', 'USGB.10Y',
)


def _qualify_live_symbol(sym: str, ex_sym: str | None = None) -> str:
    if ex_sym:
        return ex_sym.replace('SH.', 'SHSE.').replace('SZ.', 'SZSE.')
    s = str(sym or '').strip()
    if s.endswith('.SH'):
        return 'SHSE.' + s[:-3]
    if s.endswith('.SZ'):
        return 'SZSE.' + s[:-3]
    if len(s) == 6 and s.isdigit():
        return ('SHSE.' if s[0] in '569' else 'SZSE.') + s
    return s


def refresh_live_quotes(
    *,
    sym_to_local: dict | None = None,
    name_by_local: dict | None = None,
    timeout: float = 12.0,
    overview_only: bool = True,
    extra_symbols: list[str] | tuple[str, ...] | None = None,
) -> dict:
    """Fast 2-second live quote pull from Data Backend into local SQLite quote_snapshots without raw file bloat."""
    from contextlib import closing
    from datetime import timezone
    from .db import connect
    from .data_sync import TZ
    from .portfolio_valuation import update_position_price

    if not backend.enabled():
        return {'status': 'SKIPPED', 'quotes': 0}

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    mono = time.monotonic()
    if sym_to_local is None or name_by_local is None:
        if mono - _LIVE_SYM_CACHE['ts'] < 60.0 and _LIVE_SYM_CACHE['sym_to_local']:
            sym_to_local = _LIVE_SYM_CACHE['sym_to_local']
            name_by_local = _LIVE_SYM_CACHE['name_by_local']
        else:
            from . import research_pool as rpool
            sym_to_local = {}
            name_by_local = {}
            try:
                pool_rows = rpool.items()
            except Exception:
                pool_rows = []
            for r in pool_rows:
                sym_to_local[r['symbol']] = r['local_symbol']
                sym_to_local[r['local_symbol']] = r['local_symbol']
                name_by_local[r['local_symbol']] = r.get('name') or r['local_symbol']
                name_by_local[r['symbol']] = r.get('name') or r['symbol']
            for qsym, lsym in (
                ('SHSE.000001', '000001.SH'), ('SZSE.399001', '399001.SZ'),
                ('SZSE.399006', '399006.SZ'), ('SHSE.000688', '000688.SH'),
                ('BJSE.899050', 'BJSE.899050'), ('HKI.HSI', 'HKI.HSI'), ('HKI.HSTECH', 'HKI.HSTECH'),
                ('USI.DJI', 'USI.DJI'), ('^DJI', 'USI.DJI'),
                ('USI.GSPC', 'USI.GSPC'), ('^GSPC', 'USI.GSPC'),
                ('USI.IXIC', 'USI.IXIC'), ('^IXIC', 'USI.IXIC'),
                ('CNGB.1Y', 'CNGB.1Y'), ('CNGB.2Y', 'CNGB.2Y'), ('CNGB.5Y', 'CNGB.5Y'),
                ('CNGB.10Y', 'CNGB.10Y'), ('CNGB.30Y', 'CNGB.30Y'),
                ('USGB.2Y', 'USGB.2Y'), ('USGB.10Y', 'USGB.10Y'), ('USGB.30Y', 'USGB.30Y'),
                ('CRYPTO.BTCUSD', 'CRYPTO.BTCUSD'), ('CRYPTO.ETHUSD', 'CRYPTO.ETHUSD'),
            ):
                sym_to_local.setdefault(qsym, lsym)
            with closing(connect()) as conn:
                for r in conn.execute("SELECT symbol, name, exchange_symbol FROM assets"):
                    name_by_local.setdefault(r['symbol'], r['name'] or r['symbol'])
                    if r['exchange_symbol']:
                        ex_norm = r['exchange_symbol'].replace('SH.', 'SHSE.').replace('SZ.', 'SZSE.')
                        sym_to_local.setdefault(ex_norm, r['symbol'])
            _LIVE_SYM_CACHE['ts'] = mono
            _LIVE_SYM_CACHE['sym_to_local'] = sym_to_local
            _LIVE_SYM_CACHE['name_by_local'] = name_by_local

    symbols_batches: list[str] = ['ALL']
    if overview_only:
        qsyms = list(_OVERVIEW_LIVE_QSYMS)
        seen_q = set(qsyms)

        def _add_q(raw_sym: str | None, ex_sym: str | None = None) -> None:
            q = _qualify_live_symbol(raw_sym or '', ex_sym)
            if q and q not in seen_q:
                seen_q.add(q)
                qsyms.append(q)

        if extra_symbols:
            for es in extra_symbols:
                _add_q(str(es), None)
        try:
            with closing(connect()) as conn:
                has_wl_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_watchlist'"
                ).fetchone()
                if has_wl_tbl:
                    for r in conn.execute("SELECT symbol, local_symbol FROM market_watchlist"):
                        _add_q(r[0] or r[1], None)
                for r in conn.execute(
                    "SELECT a.symbol, a.exchange_symbol FROM positions p JOIN assets a ON a.id=p.asset_id WHERE p.quantity>0"
                ):
                    _add_q(r[0], r[1])
                has_watch_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_watch_strategies'"
                ).fetchone()
                if has_watch_tbl:
                    w_rows = conn.execute("SELECT state_json FROM user_watch_strategies").fetchall()
                    if w_rows:
                        from .overview_strategies import _WATCH_PRIORITY_UNIVERSE
                        for w_sym in _WATCH_PRIORITY_UNIVERSE:
                            _add_q(w_sym, None)
                        for wr in w_rows:
                            try:
                                wst = json.loads(wr[0] or '{}')
                            except Exception:
                                wst = {}
                            for wp in (wst.get('positions') or []):
                                if float(wp.get('quantity') or 0) > 0 and wp.get('symbol'):
                                    _add_q(str(wp['symbol']), None)
        except Exception:
            pass
        # Filter to symbols supported by /v1/market/live and chunk <= 150 per request
        valid_qsyms = [
            q for q in qsyms
            if re.fullmatch(r'(?:(?:SHSE|SZSE|BJSE)\.[0-9]{6}|(?:HKI|USI|US|FX|COM|CNGB|USGB|CRYPTO)\.[A-Z0-9._-]+)', q)
        ]
        symbols_batches = [
            ','.join(valid_qsyms[i:i + 150])
            for i in range(0, len(valid_qsyms), 150)
        ] or [','.join(_OVERVIEW_LIVE_QSYMS)]

    records = []
    for symbols_param in symbols_batches:
        res = backend.request('/v1/market/live?' + urlencode({'symbols': symbols_param, 'kind': 'quotes'}), timeout=timeout)
        records.extend(res.get('records') or [])
    quote_items = []
    seen_local = set()

    for env in records:
        p = env.get('payload') or {}
        qsym = str(p.get('qualified_symbol') or p.get('asset_symbol') or p.get('symbol') or '').strip()
        if not qsym:
            continue
        is_ov = qsym.startswith(('HKI.', 'USI.', 'CNGB.', 'USGB.', 'CRYPTO.', 'BJSE.899050'))
        lsym = qsym if is_ov else (sym_to_local.get(qsym) or (qsym.split('.', 1)[1] if '.' in qsym else qsym))
        if not lsym or lsym in seen_local:
            continue
        price = p.get('price')
        is_yield = lsym.startswith(('CNGB.', 'USGB.'))
        if price is None or (not is_yield and float(price) <= 0):
            continue
        seen_local.add(lsym)
        price_f = float(price)
        pre = p.get('previous_close')
        pre_f = float(pre) if pre is not None and (is_yield or float(pre) > 0) else None
        stamp_raw = str(p.get('observed_at') or env.get('event_time') or now_iso)
        stamp_cn = datetime.fromisoformat(stamp_raw.replace('Z', '+00:00')).astimezone(TZ).isoformat()
        chg = (price_f - pre_f) if pre_f is not None and pre_f != 0 else None
        chg_pct = p.get('change_pct')
        if chg_pct is None and chg is not None and pre_f:
            chg_pct = chg / pre_f * 100
        src_name = str((env.get('source') or {}).get('name') or '')
        if lsym.startswith('CRYPTO.') or 'coinbase' in src_name:
            src_code = 'pool_coinbase'
        elif lsym.startswith(('HKI.', 'USI.', 'CNGB.', 'USGB.')) or 'sina' in src_name:
            src_code = 'sina_overview'
        else:
            src_code = 'emquant'
        quote_items.append({
            'symbol': lsym,
            'name': str(p.get('name') or name_by_local.get(lsym) or name_by_local.get(qsym) or lsym),
            'observed_at': stamp_cn,
            'price': price_f,
            'previous_close': pre_f,
            'open': float(p['open']) if p.get('open') is not None else None,
            'high': float(p['high']) if p.get('high') is not None else None,
            'low': float(p['low']) if p.get('low') is not None else None,
            'change_value': chg,
            'change_pct': float(chg_pct) if chg_pct is not None else None,
            'volume': float(p['volume']) if p.get('volume') is not None else None,
            'amount': float(p['amount']) if p.get('amount') is not None else None,
            'turnover_rate': None,
            'source_code': src_code,
        })

    if not quote_items:
        return {'status': 'EMPTY', 'quotes': 0, 'updated_at': now_iso}

    with closing(connect()) as conn, conn:
        conn.execute(
            """INSERT OR IGNORE INTO data_sources
               (code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
               VALUES('sina_overview','新浪全球指数与国债行情','market','public_http',35,1,'公开行情','https://stock.finance.sina.com.cn/forex/globalbd/cn10yt.html')"""
        )
        conn.execute(
            """INSERT OR IGNORE INTO data_sources
               (code,name,source_kind,access_mode,priority,enabled,license_note,homepage)
               VALUES('pool_coinbase','Coinbase Exchange公开行情','market','public_http',40,1,'公开行情','https://api.exchange.coinbase.com')"""
        )
        source_ids = {row[0]: int(row[1]) for row in conn.execute("SELECT code, id FROM data_sources")}
        default_sid = source_ids.get('emquant') or next(iter(source_ids.values()), 1)
        touched_sids = set()
        for item in quote_items:
            sid = source_ids.get(item['source_code'], default_sid)
            touched_sids.add(sid)
            prev_close = item['previous_close']
            if prev_close is None and not item['symbol'].startswith(('CNGB.', 'USGB.', 'CRYPTO.')):
                old_prev = conn.execute(
                    "SELECT previous_close FROM quote_snapshots WHERE asset_symbol=? AND substr(observed_at,1,10)=? AND previous_close>0 ORDER BY julianday(observed_at) DESC LIMIT 1",
                    (item['symbol'], item['observed_at'][:10]),
                ).fetchone()
                if old_prev and old_prev[0]:
                    prev_close = float(old_prev[0])
                    if item['change_pct'] is None and prev_close > 0:
                        item['change_value'] = item['price'] - prev_close
                        item['change_pct'] = item['change_value'] / prev_close * 100
            conn.execute(
                "DELETE FROM quote_snapshots WHERE asset_symbol=? AND source_id=? AND observed_at!=?",
                (item['symbol'], sid, item['observed_at']),
            )
            conn.execute(
                """INSERT INTO quote_snapshots(
                    asset_symbol,asset_name,observed_at,price,previous_close,open,high,low,
                    change_value,change_pct,volume,amount,turnover_rate,source_id,captured_at,raw_path
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(asset_symbol,observed_at,source_id) DO UPDATE SET
                    asset_name=excluded.asset_name,price=excluded.price,
                    previous_close=COALESCE(excluded.previous_close,quote_snapshots.previous_close),
                    open=excluded.open,high=excluded.high,low=excluded.low,
                    change_value=excluded.change_value,change_pct=excluded.change_pct,
                    volume=excluded.volume,amount=excluded.amount,
                    turnover_rate=excluded.turnover_rate,
                    captured_at=excluded.captured_at,raw_path=excluded.raw_path""",
                (
                    item['symbol'], item['name'], item['observed_at'], item['price'], prev_close,
                    item['open'], item['high'], item['low'], item['change_value'], item['change_pct'],
                    item['volume'], item['amount'], item['turnover_rate'], sid, now_iso, 'data_backend:live_quotes',
                ),
            )
            update_position_price(conn, item['symbol'], item['price'], item['source_code'], item['observed_at'])
        for sid in touched_sids:
            conn.execute(
                "UPDATE data_sources SET enabled=1,health_status='HEALTHY',last_success_at=?,last_error=NULL WHERE id=?",
                (now_iso, sid),
            )

    return {'status': 'OK', 'quotes': len(quote_items), 'updated_at': now_iso}


def refresh_market_cache(*, max_security_pages: int = 12, max_bar_pages: int = 2, quick: bool = False) -> dict:
    """Lightweight startup/refresh pull of live quotes, recent macro yields, and 10-day overview index reference closes.

    Historical K-lines, intraday minute bars, and cross-sectional backtest panels are fetched strictly
    on demand via ``app.on_demand_remote`` rather than bulk-synced into local SQLite.
    """
    from contextlib import closing
    from datetime import timezone
    from .db import connect

    if not backend.enabled():
        return {'status': 'SKIPPED', 'reason': 'BACKEND_DISABLED', 'securities': 0, 'daily_bars': 0, 'health_sources': 0}

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    sec_count = 0
    constraint_count = 0
    bar_count = 0
    quote_count = 0
    minute_count = 0
    health_count = 0

    try:
        from . import research_pool as rpool
        with closing(connect()) as conn, conn:
            conn.execute("UPDATE data_sources SET enabled=1, health_status='HEALTHY', last_success_at=COALESCE(last_success_at, ?) WHERE code='emquant'", (now_iso,))
            asset_rows = conn.execute("SELECT id, symbol, name, exchange_symbol FROM assets").fetchall()
            src_row = conn.execute("SELECT id FROM data_sources WHERE code='emquant'").fetchone() or conn.execute("SELECT id FROM data_sources ORDER BY priority ASC LIMIT 1").fetchone()
            source_id = int(src_row[0]) if src_row else 1
        try:
            pool_rows = rpool.items()
        except Exception:
            pool_rows = []
        sym_to_local = {}
        name_by_local = {}
        for r in pool_rows:
            sym_to_local[r['symbol']] = r['local_symbol']
            sym_to_local[r['local_symbol']] = r['local_symbol']
            name_by_local[r['local_symbol']] = r.get('name') or r['local_symbol']
            name_by_local[r['symbol']] = r.get('name') or r['symbol']
        for qsym, lsym in (
            ('SHSE.000001', '000001.SH'), ('SZSE.399001', '399001.SZ'),
            ('SZSE.399006', '399006.SZ'), ('SHSE.000688', '000688.SH'),
            ('BJSE.899050', 'BJSE.899050'), ('HKI.HSI', 'HKI.HSI'), ('HKI.HSTECH', 'HKI.HSTECH'),
            ('USI.DJI', 'USI.DJI'), ('^DJI', 'USI.DJI'),
            ('USI.GSPC', 'USI.GSPC'), ('^GSPC', 'USI.GSPC'),
            ('USI.IXIC', 'USI.IXIC'), ('^IXIC', 'USI.IXIC'),
        ):
            sym_to_local.setdefault(qsym, lsym)
        asset_id_by_local = {}
        for r in asset_rows:
            asset_id_by_local[r['symbol']] = int(r['id'])
            name_by_local.setdefault(r['symbol'], r['name'] or r['symbol'])
            if r['exchange_symbol']:
                ex_norm = r['exchange_symbol'].replace('SH.', 'SHSE.').replace('SZ.', 'SZSE.')
                sym_to_local.setdefault(ex_norm, r['symbol'])

        # 1. Pull only recent 12-day overview index reference bars (for daily change fallback on overview strip)
        overview_bar_syms = [
            'SHSE.000001', '000001.SH', 'SZSE.399001', '399001.SZ',
            'SZSE.399006', '399006.SZ', 'SHSE.000688', '000688.SH',
            'BJSE.899050', 'HKI.HSI', 'HKI.HSTECH',
            'USI.DJI', 'USI.GSPC', 'USI.IXIC', 'CRYPTO.BTCUSD', 'CRYPTO.ETHUSD',
        ]
        since_bar = (now_dt - timedelta(days=12)).date().isoformat()
        envelopes = []
        try:
            res = backend.request('/v1/records?' + urlencode({'type': 'daily_bar', 'symbol': ','.join(overview_bar_syms), 'since': since_bar, 'limit': 250}), timeout=12)
            envelopes.extend(res.get('items', []))
        except Exception:
            pass

        cn_index_qsyms = {'SHSE.000001', 'SZSE.399001', 'SZSE.399006', 'SHSE.000688'}
        bars_to_insert = []
        prices_to_insert = []
        for env in envelopes:
            p = env.get('payload') or {}
            raw_qsym = str(p.get('qualified_symbol') or '').strip()
            raw_asym = str(p.get('asset_symbol') or p.get('symbol') or '').strip()
            raw_sym = raw_qsym or raw_asym
            local_sym = sym_to_local.get(raw_sym) or sym_to_local.get(raw_asym) or (raw_sym.split('.', 1)[1] if raw_sym.startswith(('SHSE.', 'SZSE.')) else raw_sym)
            if not local_sym:
                continue
            trade_date = str(p.get('trade_date') or env.get('event_time') or '')[:10]
            if len(trade_date) != 10:
                continue
            adj = str(p.get('adjust_mode') or 'none')
            o, h, l, c = p.get('open'), p.get('high'), p.get('low'), p.get('close')
            if None in (o, h, l, c):
                continue
            vol = float(p.get('volume') or 0)
            amt = float(p.get('amount') or 0)
            cap = str(env.get('acquired_at') or now_iso)
            target_syms = {local_sym}
            if raw_asym and raw_qsym not in cn_index_qsyms and local_sym not in ('000001.SH', '399001.SZ', '399006.SZ', '000688.SH'):
                target_syms.add(raw_asym)
            if raw_qsym.startswith(('USI.', 'HKI.', 'BJSE.', 'CRYPTO.', 'THS.')):
                target_syms.add(raw_qsym)
            for t_sym in target_syms:
                bars_to_insert.append((t_sym, trade_date, adj, float(o), float(h), float(l), float(c), vol, amt, source_id, cap, 'data_backend:daily_bar'))
                if adj == 'none' and t_sym in asset_id_by_local:
                    prices_to_insert.append((asset_id_by_local[t_sym], trade_date, float(o), float(h), float(l), float(c), vol, amt, source_id, cap, 'data_backend:daily_bar', 0))
        if bars_to_insert:
            with closing(connect()) as conn, conn:
                conn.executemany(
                    """INSERT OR REPLACE INTO market_daily_bars(
                        asset_symbol, trade_date, adjust_mode, open, high, low, close, volume, amount, source_id, captured_at, raw_path
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    bars_to_insert,
                )
                if prices_to_insert:
                    conn.executemany(
                        """INSERT OR REPLACE INTO prices(
                            asset_id, trade_date, open, high, low, close, volume, amount, source_id, captured_at, raw_path, is_demo
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        prices_to_insert,
                    )
                    conn.executemany(
                        "UPDATE assets SET data_status='REALTIME' WHERE id=?",
                        [(row[0],) for row in prices_to_insert],
                    )
            bar_count = len(bars_to_insert)

        # 2. Pull recent macro (yields, sentiment, reference series) into research_series_observations
        macro_syms = [r['symbol'] for r in pool_rows if r['symbol'].startswith(('CNGB.', 'USGB.', 'CNN.', 'CSI.'))]
        for s in ('CNGB.3M', 'CNGB.1Y', 'CNGB.2Y', 'CNGB.5Y', 'CNGB.10Y', 'CNGB.30Y', 'USGB.3M', 'USGB.1Y', 'USGB.2Y', 'USGB.5Y', 'USGB.10Y', 'USGB.30Y', 'CNN.FGI'):
            if s not in macro_syms:
                macro_syms.append(s)
        since_macro = (now_dt - timedelta(days=45)).date().isoformat()
        if macro_syms:
            try:
                res = backend.request('/v1/records?' + urlencode({'type': 'macro', 'symbol': ','.join(macro_syms), 'since': since_macro, 'limit': 300}), timeout=12)
                macro_rows = []
                for env in res.get('items', []):
                    p = env.get('payload') or {}
                    sym = str(p.get('qualified_symbol') or p.get('asset_symbol') or '').strip()
                    t_date = str(p.get('data_date') or p.get('trade_date') or env.get('event_time') or '')[:10]
                    val = p.get('value')
                    unit = str(p.get('unit') or 'PERCENT_PER_ANNUM')
                    if sym and len(t_date) == 10 and val is not None:
                        macro_rows.append((sym, t_date, float(val), unit, source_id, str(env.get('acquired_at') or now_iso), 'data_backend:macro'))
                if macro_rows:
                    with closing(connect()) as conn, conn:
                        conn.executemany(
                            "INSERT OR REPLACE INTO research_series_observations VALUES (?,?,?,?,?,?,?)",
                            macro_rows,
                        )
            except Exception:
                pass

        # 3. Pull live quotes from /v1/market/live (all emquant + overview symbols)
        try:
            q_res = refresh_live_quotes(sym_to_local=sym_to_local, name_by_local=name_by_local)
            quote_count = int(q_res.get('quotes') or 0)
        except Exception:
            quote_count = 0
    except Exception:
        pass

    try:
        res, _ = backend.cached_read('/v1/records?' + urlencode({'type': 'data_source_health', 'limit': 200}))
        health_updates = []
        for env in res.get('items', []):
            p = env.get('payload') or {}
            code = str(p.get('code') or p.get('source') or (env.get('source') or {}).get('name') or '').strip()
            status = str(p.get('health_status') or p.get('status') or 'HEALTHY').upper()
            if code:
                health_updates.append((status, env.get('acquired_at') or now_iso, code))
        with closing(connect()) as conn, conn:
            if health_updates:
                conn.executemany(
                    "UPDATE data_sources SET health_status=?, last_success_at=? WHERE code=?",
                    health_updates,
                )
                health_count = len(health_updates)
            else:
                conn.execute(
                    "UPDATE data_sources SET health_status='HEALTHY', last_success_at=COALESCE(last_success_at, ?) WHERE enabled=1",
                    (now_iso,),
                )
                health_count = 1
    except Exception:
        pass

    return {
        'status': 'OK',
        'securities': sec_count,
        'constraints': constraint_count,
        'daily_bars': bar_count,
        'quotes': quote_count,
        'minute_bars': minute_count,
        'health_sources': health_count,
        'updated_at': now_iso,
    }

