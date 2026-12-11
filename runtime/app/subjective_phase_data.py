"""Read-only shared-lake bridge for phase-bounded subjective research.

Bulk reads and cached dated catalogues feed the existing universe selector.
This prepares observed raw execution prices; it does not manufacture causal
total-return indices, original vintages, corporate actions or trading rules.
Monthly screens are explicit research reconstructions, never PIT approval.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
from copy import deepcopy
from datetime import date, datetime, timezone, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3

from . import subjective_factors as factors
from . import subjective_universe as universe

VERSION = 'subjective-phase-data-v1'
PHASES = {'training': ('2024-09-01', '2026-02-28'), 'validation': ('2026-03-01', '2026-09-01')}
QUALIFIED = re.compile(r'(SHSE|SZSE)\.[0-9]{6}')
DAILY_DOCUMENT_TYPES = ('stock_daily_sdk_response', 'market_daily_panel_sdk_response')
SHANGHAI = timezone(timedelta(hours=8))


def _hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _records(conn, sql, params=()):
    cursor = conn.execute(sql, params)
    names = [column[0] for column in cursor.description]
    for row in cursor:
        yield dict(zip(names, row))


def _json(value):
    try:
        result = json.loads(value)
        return result if isinstance(result, dict) else {}
    except (TypeError, ValueError):
        return {}


def _refs(document_id, version_id=None):
    return ([f'trad://source-document-versions/{version_id}'] if version_id is not None else []) + [f'trad://source-documents/{document_id}']


def _stamp(value):
    if not isinstance(value, str):
        raise ValueError('AWARE_AVAILABILITY_TIMESTAMP_REQUIRED')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('AWARE_AVAILABILITY_TIMESTAMP_REQUIRED')
    return parsed.astimezone(SHANGHAI)


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('CANONICAL_DATE_REQUIRED')
    return value


def _limited(rows, limit, label):
    for count, row in enumerate(rows, 1):
        if count > limit:
            raise ValueError(label + '_ROW_BOUNDARY_NO_SILENT_TRUNCATION')
        yield row


def _source_catalogue(conn, first, end):
    """Only public SDK metadata; never read document bodies or credentials."""
    result = {}
    sql = '''SELECT d.id,d.document_type,d.raw_path,d.observed_at,d.captured_at,d.source_url,d.metadata_json,
        (SELECT MAX(v.id) FROM source_document_versions v WHERE v.document_id=d.id AND v.raw_path=d.raw_path) version_id
        FROM source_documents d WHERE d.document_type IN (?,?)
        AND substr(json_extract(d.metadata_json,'$.request.start_time'),1,10)<=?
        AND substr(json_extract(d.metadata_json,'$.request.end_time'),1,10)>=?'''
    for row in _records(conn, sql, (*DAILY_DOCUMENT_TYPES, end, first)):
        meta = _json(row['metadata_json']); request = meta.get('request', {})
        symbols = request.get('symbol', '').split(',') if isinstance(request.get('symbol'), str) else []
        if (meta.get('status') != 'DAILY_NONE_STORED_REVIEW_PENDING' or request.get('adjust') != 'ADJUST_NONE'
                or request.get('frequency') != '1d' or not symbols or any(not QUALIFIED.fullmatch(s) for s in symbols)):
            continue
        source = {'document_id': row['id'], 'version_id': row['version_id'], 'source_refs': _refs(row['id'], row['version_id']),
                  'raw_path': row['raw_path'], 'raw_sha256': meta.get('raw_sha256'),
                  'source_url': row['source_url'], 'observed_at': row['observed_at'], 'captured_at': row['captured_at'],
                  'raw_hash_verified_by_loader': False, 'historical_vintage_verified': False,
                  'requested_symbols': tuple(symbols), 'request_start': request['start_time'][:10], 'request_end': request['end_time'][:10]}
        result.setdefault(row['raw_path'], []).append(source)
    return result


def _identity_index(price_sources, historical_symbols):
    """Resolve each response once rather than search 100 symbols per price row."""
    index = {}
    for path, sources in price_sources.items():
        raw_ids = defaultdict(lambda: defaultdict(list))
        for source in sources:
            for symbol in source['requested_symbols']:
                if symbol in historical_symbols:
                    for raw_id in (symbol, symbol.split('.')[1]):
                        raw_ids[raw_id][symbol].append(source)
        index[path] = {raw_id: next(iter(matches.items())) for raw_id, matches in raw_ids.items() if len(matches) == 1}
    return index


def _identity(row, index):
    result = index.get(row['raw_path'], {}).get(row['asset_symbol'])
    if result is None:
        return None, ()
    symbol, sources = result
    matching = [source for source in sources if source['request_start'] <= row['trade_date'] <= source['request_end']]
    return (symbol, matching) if matching else (None, ())


def _screen_dates(relevant, schedule, explicit):
    if explicit is not None:
        if not isinstance(explicit, (list, tuple)) or not explicit:
            raise ValueError('EXPLICIT_SCREEN_DATES_REQUIRED')
        days = [_day(day) for day in explicit]
        if days != sorted(set(days)) or days[0] != relevant[0] or not set(days) <= set(relevant):
            raise ValueError('SCREEN_DATES_MUST_INCLUDE_PRIOR_SIGNAL_AND_STAY_IN_PHASE')
        return days, 'EXPLICIT_FROZEN_SCREEN_SCHEDULE'
    if schedule == 'daily':
        return list(relevant), 'DAILY_PREVIOUS_60_SESSION_LIQUIDITY'
    if schedule != 'monthly':
        raise ValueError('SCREEN_SCHEDULE_MUST_BE_MONTHLY_OR_DAILY')
    days = [relevant[0]]
    for day in relevant[1:]:
        if day[:7] != days[-1][:7]:
            days.append(day)
    return days, 'MONTHLY_FIRST_AVAILABLE_SIGNAL_PLUS_PRIOR_SIGNAL'


def _current_history(rows, screen_dates, date_key, identity_key):
    """Monotone cache: newest dated rows plus conflicts, never today's survivors."""
    ordered = sorted(rows, key=lambda row: row[date_key])
    cursor, latest = 0, {}
    for day in screen_dates:
        while cursor < len(ordered) and ordered[cursor][date_key] <= day:
            row = ordered[cursor]; identity = identity_key(row)
            old = latest.get(identity)
            if old is None or old[0][date_key] < row[date_key]:
                latest[identity] = [row]
            else:
                latest[identity].append(row)
            cursor += 1
        yield day, [row for group in latest.values() for row in group]


def load_phase_bundle(lake, phase, style, *, warmup_sessions=60, selection_schedule='monthly',
                      selection_dates=None, top_n_per_industry=5, top_n_per_etf_category=5,
                      max_amount_rows=5_000_000, max_execution_rows=1_000_000, max_valuation_rows=500_000):
    """Prepare a real local phase without network, writes or implicit approvals.

    Every economic-date SQL predicate is capped at the phase end. Later capture
    times remain visible as later capture times, not rewritten to historical
    availability. Selected ticker IDs are qualified from dated SDK catalogues
    and each price response's request, never inferred from ticker prefixes.
    Screens use exactly the previous 60 stored sessions. A monthly screen is
    explicitly held until the next screen; it is not falsely called daily PIT.
    """
    if phase not in PHASES or style not in universe.STYLES:
        raise ValueError('FIXED_PHASE_AND_STYLE_REQUIRED')
    if type(warmup_sessions) is not int or warmup_sessions < 60:
        raise ValueError('AT_LEAST_60_EXPLICIT_WARMUP_SESSIONS_REQUIRED')
    if any(type(value) is not int or value < 1 for value in (max_amount_rows, max_execution_rows, max_valuation_rows)):
        raise ValueError('POSITIVE_READ_ROW_BOUNDS_REQUIRED')
    lake = Path(lake).resolve(); path = lake / 'db/market_intelligence.db'
    if not path.is_file():
        raise ValueError('EXISTING_SHARED_DATABASE_REQUIRED')
    start, end = PHASES[phase]
    gaps, counts = set(), Counter()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
        conn.execute('PRAGMA query_only=ON'); conn.execute('BEGIN')
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {'trading_calendar', 'source_documents', 'source_document_versions', 'market_security_snapshots',
                    'market_daily_bars', 'data_sources'}
        if not required <= tables:
            raise ValueError('SHARED_RESEARCH_TABLES_MISSING')
        cal_rows = list(_records(conn, '''SELECT trade_date,source,updated_at FROM trading_calendar
            WHERE market='CN' AND is_open=1 AND trade_date<=? AND (trade_date>=? OR trade_date IN
            (SELECT trade_date FROM trading_calendar WHERE market='CN' AND is_open=1 AND trade_date<?
             ORDER BY trade_date DESC LIMIT ?)) ORDER BY trade_date''', (end, start, start, warmup_sessions + 1)))
        calendar = [_day(row['trade_date']) for row in cal_rows]
        calendar_set = set(calendar)
        if calendar != sorted(set(calendar)):
            raise ValueError('CALENDAR_NOT_SORTED_UNIQUE')
        phase_days = [day for day in calendar if day >= start]
        if not phase_days or calendar.index(phase_days[0]) < warmup_sessions + 1:
            raise ValueError('PHASE_OR_REQUIRED_PRIOR_WARMUP_CALENDAR_MISSING')
        first_signal = calendar[calendar.index(phase_days[0]) - 1]
        relevant = calendar[calendar.index(first_signal):]
        screens, schedule_name = _screen_dates(relevant, selection_schedule, selection_dates)
        snapshots, catalogue_metadata = [], {}
        for row in _records(conn, '''SELECT s.*,d.document_type,d.observed_at,d.captured_at,d.metadata_json
            FROM market_security_snapshots s JOIN source_documents d ON d.id=s.source_document_id
            WHERE s.trade_date<=? AND s.asset_class IN ('A_SHARE','ETF') ORDER BY s.trade_date,s.symbol,s.source_document_id''', (end,)):
            counts['snapshot_rows_read'] += 1
            raw_meta = row.pop('metadata_json')
            document_id = row['source_document_id']
            if document_id not in catalogue_metadata:
                catalogue_metadata[document_id] = _json(raw_meta)
            meta = catalogue_metadata[document_id]
            if (row.pop('document_type') != 'historical_security_catalogue'
                    or meta.get('request', {}).get('trade_date') != row['trade_date']
                    or meta.get('status') != 'HISTORICAL_SNAPSHOT_PARSED_REVIEW_PENDING'
                    or not isinstance(row.get('symbol'), str) or not QUALIFIED.fullmatch(row['symbol'])):
                counts['unusable_catalogue_rows'] += 1; continue
            row['source_refs'] = _refs(row['source_document_id'])
            snapshots.append(row)
        historical_symbols = {row['symbol'] for row in snapshots}
        if not historical_symbols:
            gaps.add('NO_USABLE_DATED_STOCK_ETF_CATALOGUE')
        classifications = list(_records(conn, '''SELECT * FROM industry_classification_snapshots
            WHERE announcement_published_date<=? ORDER BY announcement_published_date,symbol,source_document_id''', (end,))) if 'industry_classification_snapshots' in tables else []
        if not classifications:
            gaps.add('HISTORICAL_INDUSTRY_CLASSIFICATION_MISSING')
        price_sources = _source_catalogue(conn, calendar[0], end)
        identity_index = _identity_index(price_sources, historical_symbols)
        amounts = defaultdict(dict)
        amount_sql = '''SELECT b.asset_symbol,b.trade_date,b.amount,b.raw_path FROM market_daily_bars b
            JOIN data_sources s ON s.id=b.source_id WHERE s.code='emquant' AND b.adjust_mode='none'
            AND b.trade_date BETWEEN ? AND ?'''
        # A single amount pass, not one full-table query per signal date.
        for row in _limited(_records(conn, amount_sql, (calendar[0], end)), max_amount_rows, 'AMOUNT'):
            counts['amount_rows_read'] += 1
            symbol, _ = _identity(row, identity_index)
            if symbol is None:
                counts['amount_rows_without_qualified_source_identity'] += 1; continue
            day = row['trade_date']
            if day not in calendar_set:
                counts['amount_rows_outside_stored_calendar'] += 1; continue
            if symbol in amounts[day] and amounts[day][symbol] != row['amount']:
                # Mark the date invalid, never choose one conflicting source.
                amounts[day][symbol] = None; counts['conflicting_amount_rows'] += 1
            else:
                amounts[day][symbol] = row['amount']
        selections = {}
        histories = _current_history(snapshots, screens, 'trade_date', lambda row: (row['asset_class'], row['symbol']))
        industries = _current_history(classifications, screens, 'announcement_published_date', lambda row: row['symbol'])
        for (day, members), (_, classes) in zip(histories, industries):
            lookback = [value for value in calendar if value < day][-60:]
            bars = ({'asset_symbol': symbol, 'trade_date': value, 'amount': amount,
                     'source_code': 'emquant', 'adjust_mode': 'none'}
                    for value in lookback for symbol, amount in amounts.get(value, {}).items())
            selected = universe.select_candidates(as_of=day, style=style, calendar=calendar, snapshots=members,
                classifications=classes, daily_bars=bars, top_n_per_industry=top_n_per_industry,
                top_n_per_etf_category=top_n_per_etf_category)
            selections[day] = {key: selected[key] for key in ('as_of', 'style', 'latest_snapshot_dates', 'snapshot_lag_days',
                'liquidity_window', 'selected', 'selected_symbols', 'exclusion_counts', 'limitations')}
            selections[day]['screened_symbol_count'] = len(selected['audit'])
        candidates, effective_screen, current = {}, {}, screens[0]
        for day in relevant:
            if day in selections:
                current = day
            candidates[day] = list(selections[current]['selected_symbols']); effective_screen[day] = current
        selected_symbols = sorted({symbol for symbols in candidates.values() for symbol in symbols})
        selected_set = set(selected_symbols)
        if not selected_symbols:
            gaps.add('NO_SELECTED_CANDIDATES_WITH_COMPLETE_60_SESSION_AMOUNTS')
        series = {symbol: {} for symbol in selected_symbols}
        used_sources, invalid_bars = {}, []
        asset_keys = sorted({key for symbol in selected_symbols for key in (symbol, symbol.split('.')[1])})
        for offset in range(0, len(asset_keys), 400):
            keys = asset_keys[offset:offset + 400]
            sql = '''SELECT b.* FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
                WHERE s.code='emquant' AND b.adjust_mode='none' AND b.trade_date BETWEEN ? AND ?
                AND b.asset_symbol IN (''' + ','.join('?' for _ in keys) + ') ORDER BY b.asset_symbol,b.trade_date'
            for row in _records(conn, sql, (calendar[0], end, *keys)):
                counts['execution_rows_read'] += 1
                if counts['execution_rows_read'] > max_execution_rows:
                    raise ValueError('EXECUTION_ROW_BOUNDARY_NO_SILENT_TRUNCATION')
                symbol, sources = _identity(row, identity_index)
                if symbol not in selected_set or row['trade_date'] not in calendar_set:
                    counts['execution_rows_without_phase_source_identity'] += 1; continue
                bar = {key: row[key] for key in ('open', 'high', 'low', 'close', 'volume', 'amount', 'adjust_mode', 'captured_at', 'raw_path')}
                bar['source_refs'] = sorted({ref for source in sources for ref in source['source_refs']})
                bar['source_code'] = 'emquant'
                numbers = [bar[key] for key in ('open', 'high', 'low', 'close', 'volume', 'amount')]
                valid = (all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in numbers)
                         and min(numbers[:4]) > 0 and bar['low'] <= min(bar['open'], bar['close']) <= max(bar['open'], bar['close']) <= bar['high'])
                if not valid:
                    invalid_bars.append({'symbol': symbol, 'date': row['trade_date'], 'reason': 'INVALID_UNADJUSTED_OHLCV'})
                if row['trade_date'] in series[symbol] and series[symbol][row['trade_date']] != bar:
                    raise ValueError('CONFLICTING_EXECUTION_BAR_IDENTITY')
                series[symbol][row['trade_date']] = bar
                for source in sources:
                    used_sources[source['document_id']] = {key: value for key, value in source.items() if key != 'requested_symbols'}
        valuations, external_by_key, valuation_sources = [], {}, {}
        if 'daily_fundamental_observations' in tables:
            for offset in range(0, len(selected_symbols), 400):
                symbols = selected_symbols[offset:offset + 400]
                sql = '''SELECT f.*,d.document_type,d.source_url,d.captured_at AS source_captured_at,
                    (SELECT MAX(v.id) FROM source_document_versions v WHERE v.document_id=d.id AND v.raw_path=f.raw_path) version_id
                    FROM daily_fundamental_observations f JOIN source_documents d ON d.id=f.source_document_id
                    WHERE f.trade_date BETWEEN ? AND ? AND f.symbol IN (''' + ','.join('?' for _ in symbols) + ') ORDER BY f.symbol,f.trade_date,f.source_document_id'
                for row in _records(conn, sql, (calendar[0], end, *symbols)):
                    counts['valuation_rows_read'] += 1
                    if counts['valuation_rows_read'] > max_valuation_rows:
                        raise ValueError('VALUATION_ROW_BOUNDARY_NO_SILENT_TRUNCATION')
                    if row['document_type'] != 'historical_daily_valuation':
                        counts['nonhistorical_valuation_rows_rejected'] += 1; continue
                    row['source_refs'] = _refs(row['source_document_id'], row['version_id'])
                    row.pop('details_json', None)
                    valuations.append(row)
                    valuation_sources[row['source_document_id']] = {'source_refs': row['source_refs'], 'raw_path': row['raw_path'],
                        'observed_at': row['observed_at'], 'captured_at': row['source_captured_at'], 'source_url': row['source_url'],
                        'source_authenticated_by_loader': False}
                    for column, name, unit, scale in (('pe_ttm', 'pe_ttm', 'multiple', 1), ('pb_mrq', 'pb_mrq', 'multiple', 1),
                            ('dividend_yield_ttm_percent', 'dividend_yield_ttm', 'fraction', .01)):
                        value = row[column]
                        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                            value = None; counts['invalid_valuation_numbers'] += 1
                        external_row = {'symbol': row['symbol'], 'factor': name, 'value': value * scale if value is not None else None,
                            'unit': unit, 'event_date': row['trade_date'], 'published_at': None,
                            'available_at': row['available_at'], 'observed_at': row['observed_at'], 'source_refs': row['source_refs'],
                            'historical_vintage_verified': row['historical_vintage_verified'] == 1,
                            'verification_basis': 'STORED_FLAG_NOT_AUTHENTICATED_BY_LOADER'}
                        key = (row['symbol'], name, row['trade_date'], row['available_at'])
                        old = external_by_key.get(key)
                        if old is not None:
                            external_row['source_refs'] = sorted(set(old['source_refs'] + external_row['source_refs']))
                            external_row['observed_at'] = max(old['observed_at'], external_row['observed_at'], key=_stamp)
                            external_row['historical_vintage_verified'] &= old['historical_vintage_verified']
                            if old['value'] != external_row['value'] or old.get('conflicting_observations'):
                                external_row['value'] = None
                                external_row['conflicting_observations'] = True
                                counts['conflicting_valuation_observations'] += 1
                                gaps.add('CONFLICTING_VALUATION_OBSERVATIONS_NOT_IMPUTED')
                            else:
                                counts['duplicate_valuation_observations_merged'] += 1
                        external_by_key[key] = external_row
        conn.rollback()
    # All downstream outputs derive from this single consistent read snapshot.
    missing = {symbol: [day for day in calendar if day not in rows] for symbol, rows in series.items()}
    expected_candidate_pairs = sum(len(symbols) for symbols in candidates.values())
    missing_candidate_pairs = [{'date': day, 'symbol': symbol} for day, symbols in candidates.items()
                               for symbol in symbols if day not in series[symbol]]
    if missing_candidate_pairs: gaps.add('MISSING_CANDIDATE_DATE_EXECUTION_PRICES')
    if invalid_bars: gaps.add('INVALID_EXECUTION_PRICE_ROWS')
    gaps.update({'CAUSAL_TOTAL_RETURN_INDEX_NOT_SUPPLIED', 'COMPANY_ACTIONS_AND_CASHFLOWS_UNREVIEWED',
                 'DATED_EXECUTION_RULES_NOT_SUPPLIED', 'HISTORICAL_MEMBERSHIP_AND_SOURCE_VINTAGES_UNVERIFIED',
                 'OFFICIAL_CALENDAR_NOT_INDEPENDENTLY_REVIEWED', 'ETF_UNDERLYING_AND_STYLE_SUITABILITY_UNREVIEWED',
                 'HISTORICAL_MARKET_CAP_NOT_AVAILABLE', 'DIVIDEND_PAYOUT_RATIO_NOT_AVAILABLE',
                 'NEWS_REPORTS_MACRO_DERIVATIVE_FACTORS_NOT_LOADED', 'DIRECT_BOND_EXECUTION_NOT_SUPPORTED_BY_CURRENT_ADAPTER'})
    cutoff = _stamp(end + 'T23:59:59.999999+08:00')
    available_valuation_rows = sum(_stamp(row['available_at']) <= cutoff and
                                  (row['historical_vintage_verified'] == 1 or _stamp(row['observed_at']) <= _stamp(row['available_at']))
                                  for row in valuations)
    if len(valuations) != available_valuation_rows:
        gaps.add('VALUATIONS_CAPTURED_AFTER_PHASE_OR_VINTAGE_UNVERIFIED')
    dataset = {'calendar': calendar, 'symbols': selected_symbols, 'series': series,
               'metadata': {'execution_adjust_mode': 'none', 'fixture_only': False, 'phase': phase,
                            'phase_start': start, 'phase_end': end, 'loader': VERSION,
                            'source_code': 'emquant', 'source_verified_by_loader': False, 'corporate_actions_applied': False}}
    policy = {'style': style, 'schedule': schedule_name, 'screen_dates': screens, 'top_n_per_industry': top_n_per_industry,
              'top_n_per_etf_category': top_n_per_etf_category, 'lookback_sessions': 60,
              'ranking': 'HISTORICAL_INDUSTRY_OR_ETF_CATEGORY_THEN_MEDIAN_CNY_AMOUNT_DESC', 'market_cap_ranking': False}
    return {'version': VERSION, 'kind': 'READ_ONLY_PHASE_PREPARATION', 'phase': phase, 'style': style,
            'phase_start': start, 'phase_end': end, 'prior_signal_date': first_signal, 'warmup_sessions': warmup_sessions,
            'dataset': dataset, 'candidates_by_date': candidates, 'selection_policy': policy,
            'selection_policy_sha256': _hash(policy), 'screen_for_date': effective_screen, 'screens': selections,
            'valuation_rows': valuations, 'external_factors': list(external_by_key.values()), 'source_documents': used_sources,
            'valuation_sources': valuation_sources, 'calendar_evidence': {'status': 'UNREVIEWED', 'complete': False,
                'sources': sorted({row['source'] for row in cal_rows}), 'sessions': phase_days,
                'sessions_sha256': _hash(phase_days), 'independently_reviewed': False},
            'coverage': {**counts, 'calendar_sessions': len(calendar), 'phase_sessions': len(phase_days),
                'historical_catalogue_symbols': len(historical_symbols), 'screen_count': len(screens),
                'selected_unique_symbols': len(selected_symbols), 'execution_rows_loaded': sum(len(rows) for rows in series.values()),
                'expected_candidate_date_pairs': expected_candidate_pairs, 'missing_candidate_date_pairs': missing_candidate_pairs,
                'missing_dates_by_symbol': missing, 'invalid_execution_bars': invalid_bars,
                'valuation_symbols': len({row['symbol'] for row in valuations}), 'valuation_rows_available_by_phase_end': available_valuation_rows,
                'valuation_nonnull': {field: sum(row[field] is not None for row in valuations)
                    for field in ('pe_ttm', 'pb_mrq', 'dividend_yield_ttm_percent')}},
            'readiness': {'engine_inputs_ready': False, 'missing_reviews_or_inputs': sorted(gaps),
                          'goal_evidence_complete': False, 'historical_reconstruction_only': True},
            'network_requests': 0, 'database_writes': 0, 'orders_enabled': False,
            'limitations': ['Economic dates are phase-bounded; later actual captures stay later captures.',
                            'Monthly screens are carried explicitly, not called daily membership verification.',
                            'Source/version references are traceability, not raw-byte verification or source authentication.',
                            'Raw close is never relabelled a total-return index; no guessed trading rules, dividends or market caps.']}


def attach_reviewed_inputs(bundle, *, rules_by_date, evidence, causal_series=None, price_evidence=None,
                           feature_series=None, feature_price_evidence=None,
                           feature_basis=factors.TOTAL_RETURN_BASIS,
                           label_series=None, label_price_evidence=None,
                           label_basis=factors.TOTAL_RETURN_BASIS,
                           additional_external=(), label_horizon=5, matured_lifecycle_by_date=None):
    """Convert preparation into the existing engine callback shape explicitly.

    Reviewed inputs are caller-supplied, not generated by this loader. They do
    not erase the preparation's audit gaps or certify targets. Missing dated
    rules, inconsistent IDs, future phase rows and missing signal observations
    are rejected before the engine can silently turn them into cash decisions.

    New calls provide separate feature_series/feature_price_evidence and
    label_series/label_price_evidence, even when their explicitly selected
    bases coincide. Technical features use technical_price_index and never
    supply default TRI labels implicitly. The legacy causal_series plus
    price_evidence pair remains a TRI-only shorthand for both roles; it cannot
    be mixed with the new fields. Execution prices stay unadjusted and separate.
    """
    if not isinstance(bundle, dict) or bundle.get('kind') != 'READ_ONLY_PHASE_PREPARATION':
        raise ValueError('READ_ONLY_PHASE_BUNDLE_REQUIRED')
    dataset, phase = bundle['dataset'], bundle['phase']
    symbols = set(dataset['symbols']); calendar = dataset['calendar']
    if not symbols:
        raise ValueError('NO_RESEARCH_CANDIDATES')
    legacy = causal_series is not None or price_evidence is not None
    if legacy:
        if (any(value is not None for value in (feature_series, feature_price_evidence, label_series, label_price_evidence))
                or feature_basis != factors.TOTAL_RETURN_BASIS or label_basis != factors.TOTAL_RETURN_BASIS):
            raise ValueError('LEGACY_TRI_INPUTS_CANNOT_MIX_WITH_EXPLICIT_BASES_OR_SERIES')
        feature_series = label_series = causal_series
        feature_price_evidence = label_price_evidence = price_evidence
    for role, series, review in (('FEATURE', feature_series, feature_price_evidence),
                                ('LABEL', label_series, label_price_evidence)):
        if not isinstance(series, dict) or not isinstance(review, dict):
            raise ValueError('EXPLICIT_' + role + '_SERIES_AND_EVIDENCE_REQUIRED')
        if set(series) != symbols or set(review) != symbols:
            raise ValueError('REVIEWED_CAUSAL_SYMBOLS_MUST_MATCH_QUALIFIED_EXECUTION_IDS')
    if not isinstance(rules_by_date, dict) or not isinstance(evidence, dict):
        raise ValueError('EXPLICIT_REVIEWED_RULES_AND_EVIDENCE_REQUIRED')
    if any(_day(day) not in calendar for day in rules_by_date):
        raise ValueError('RULES_OUTSIDE_PHASE_CALENDAR')
    from .subjective_execution import ExecutionAdapter
    adapter = ExecutionAdapter(rules_by_date, warmup_sessions=bundle['warmup_sessions'])
    # Held positions may outlive candidate membership: require rules for every
    # selected symbol on every relevant date, including the prior signal day.
    for day in bundle['candidates_by_date']:
        for symbol in symbols:
            rule = adapter.rule(symbol, day)
            if not isinstance(rule.get('source_refs'), list) or not rule['source_refs']:
                raise ValueError('DATED_RULE_SOURCE_REFERENCES_REQUIRED')
    cutoff = bundle['phase_end'] + 'T23:59:59.999999+08:00'
    observations = factors.compute_features(feature_series, calendar, cutoff, price_evidence=feature_price_evidence,
        feature_basis=feature_basis, exogenous=[*bundle['external_factors'], *additional_external],
        include_prior_signal=phase == 'training')
    labels = factors.build_forward_labels(label_series, calendar, cutoff, price_evidence=label_price_evidence,
                                          label_basis=label_basis, horizon=label_horizon)
    basis_contract = factors.validate_input_bases(observations, labels)
    return {'dataset': deepcopy(dataset), 'observations': observations, 'labels': labels,
            'candidates_by_date': deepcopy(bundle['candidates_by_date']), 'rules_by_date': deepcopy(rules_by_date),
            'evidence': deepcopy(evidence), 'matured_lifecycle_by_date': deepcopy(matured_lifecycle_by_date),
            'preparation': {'version': VERSION, 'phase': phase, 'selection_policy_sha256': bundle['selection_policy_sha256'],
                            'basis_contract': basis_contract, 'legacy_shared_tri_inputs': legacy,
                            'readiness': deepcopy(bundle['readiness'])}}
