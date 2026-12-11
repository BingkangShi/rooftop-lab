"""Historical research candidates, not approved instruments or PIT attestations.

Pure selection plus a SELECT-only loader. No app DB imports, network, account
access, current-survivor filters, future-return ranking, or database writes.
"""
from collections import Counter, defaultdict
from datetime import date
import json
import math
import re
from statistics import median

VERSION = 'subjective-universe-v1'
LOOKBACK = 60
ETF_CATEGORIES = {10200101: 'EQUITY_ETF', 10200102: 'BOND_ETF',
                  10200103: 'COMMODITY_ETF', 10200104: 'CROSS_BORDER_ETF', 10200105: 'MONEY_MARKET_ETF'}
CONSERVATIVE_ETFS = {'BOND_ETF', 'COMMODITY_ETF', 'MONEY_MARKET_ETF'}
TECHNOLOGY = {'39', '63', '64', '65'}
NONFERROUS = {'09', '32'}
STYLES = {'conservative', 'balanced', 'aggressive'}


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('ISO_DATE_REQUIRED')
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError('ISO_DATE_REQUIRED')
    return value


def _valid_day(value):
    try:
        return _day(value)
    except (ValueError, TypeError):
        return None


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _code(value):
    return value.split('.')[-1] if isinstance(value, str) else ''


def _details(row):
    value = row.get('details_json', {})
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = {}
    return value if isinstance(value, dict) else {}


def _known_evidence(value, as_of):
    """Caller-supplied dated evidence, not authentication performed here."""
    return (isinstance(value, dict) and value.get('verified') is True
            and bool(_valid_day(value.get('available_date')))
            and value['available_date'] <= as_of
            and bool(value.get('source_ref'))
            and (value.get('valid_from') is None or (_valid_day(value['valid_from']) and value['valid_from'] <= as_of))
            and (value.get('valid_to') is None or (_valid_day(value['valid_to']) and as_of <= value['valid_to'])))


def _snapshot_fingerprint(row):
    # Capture IDs/times do not resolve conflicting historical metadata.
    fields = ('asset_class', 'exchange', 'name', 'board', 'listed_date', 'delisted_date',
              'is_st', 'is_suspended', 'trade_n', 'price_tick')
    return json.dumps({k: row.get(k) for k in fields}, sort_keys=True, ensure_ascii=False)


def select_candidates(*, as_of, style, calendar, snapshots, classifications, daily_bars,
                      top_n_per_industry=5, top_n_per_etf_category=5):
    """Select coarse research candidates using only dates strictly before as_of.

    calendar is sorted unique ISO stored open dates. Snapshots follow the shared
    market_security_snapshots schema. Classifications follow CAPCO snapshots.
    Bars require asset_symbol, trade_date, amount, adjust_mode='none', and
    source_code='emquant'. The exact previous 60 stored sessions are required;
    missing/invalid amounts and IPOs with less history are never filled in.

    Optional snapshot fields (or details_json): underlying evidence with key;
    bank_evidence with is_bank; execution_rules. Each needs verified=True,
    available_date<=as_of and source_ref (optional valid_from/valid_to bounds).
    Unknown ETF underlyings remain distinct pending research candidates.
    Pending evidence is separate from selection exclusions: selected != approved.
    """
    _day(as_of)
    if style not in STYLES:
        raise ValueError('UNKNOWN_STYLE')
    if any(type(n) is not int or n < 1 for n in (top_n_per_industry, top_n_per_etf_category)):
        raise ValueError('POSITIVE_INTEGER_TOP_N_REQUIRED')
    days = [_day(d) for d in calendar]
    if days != sorted(set(days)):
        raise ValueError('CALENDAR_MUST_BE_SORTED_UNIQUE')
    window = [d for d in days if d < as_of][-LOOKBACK:]
    window_set = set(window)

    past = defaultdict(list)
    class_dates = {}
    for raw in snapshots:
        row = dict(raw)
        day = _day(row['trade_date'])
        kind = row.get('asset_class')
        if day > as_of or kind not in ('A_SHARE', 'ETF'):
            continue
        symbol = row.get('symbol')
        if not isinstance(symbol, str) or not re.fullmatch(r'(SHSE|SZSE)\.[0-9]{6}', symbol):
            raise ValueError('QUALIFIED_HISTORICAL_SYMBOL_REQUIRED')
        past[(kind, symbol)].append(row)
        class_dates[kind] = max(day, class_dates.get(kind, day))

    industry = defaultdict(list)
    for raw in classifications:
        row = dict(raw)
        published = _valid_day(row.get('announcement_published_date'))
        candidate_day = row.get('candidate_next_stored_open_date')
        if (not published or published > as_of
                or (candidate_day is not None and (not _valid_day(candidate_day) or candidate_day > as_of))):
            continue
        industry[_code(row.get('symbol'))].append(row)

    bars = defaultdict(lambda: defaultdict(list))
    for raw in daily_bars:
        row = dict(raw)
        if (row.get('trade_date') not in window_set or row.get('source_code') != 'emquant'
                or row.get('adjust_mode') != 'none'):
            continue
        bars[_code(row.get('asset_symbol'))][row['trade_date']].append(row.get('amount'))

    audit = []
    for (kind, symbol), history in sorted(past.items()):
        own_date = max(r['trade_date'] for r in history)
        current = [r for r in history if r['trade_date'] == own_date]
        current.sort(key=lambda r: (_snapshot_fingerprint(r), str(r.get('source_document_id', ''))))
        row = current[0]; details = _details(row)
        reasons, pending = [], ['HISTORICAL_VINTAGE_UNVERIFIED']
        item = {'symbol': symbol, 'code': _code(symbol), 'name': row.get('name'), 'asset_class': kind,
                'snapshot_date': own_date, 'snapshot_lag_days': (date.fromisoformat(as_of)-date.fromisoformat(own_date)).days,
                'latest_class_snapshot_date': class_dates[kind],
                'snapshot_document_ids': sorted({r.get('source_document_id') for r in current if r.get('source_document_id') is not None}),
                'snapshot_observed_at': row.get('observed_at'), 'snapshot_captured_at': row.get('captured_at'),
                'coarse_candidate': False, 'liquidity_evaluated': False, 'median_amount': None,
                'liquidity_rank_in_group': None, 'selection_group': None, 'selected': False,
                'historical_reconstruction': True, 'vintage_unverified': True, 'approved': False,
                'trade_eligible': False, 'exclusion_reasons': reasons, 'pending_checks': pending}
        if own_date != class_dates[kind]:
            reasons.append('NOT_IN_LATEST_CLASS_SNAPSHOT')
        if len({_snapshot_fingerprint(r) for r in current}) != 1:
            reasons.append('CONFLICTING_SNAPSHOT_ROWS')
        if item['snapshot_lag_days']:
            pending.append('SNAPSHOT_FLAGS_NOT_DAILY_VERIFIED')
        for field, true_reason, unknown_reason in (
                ('is_st', 'ST_AT_SNAPSHOT', 'ST_STATUS_UNKNOWN'),
                ('is_suspended', 'SUSPENDED_AT_SNAPSHOT', 'SUSPENSION_STATUS_UNKNOWN')):
            value = row.get(field)
            if type(value) not in (int, bool) or value not in (0, 1):
                reasons.append(unknown_reason)
            elif value:
                reasons.append(true_reason)
        listed = _valid_day(row.get('listed_date'))
        delisted = row.get('delisted_date')
        if not listed:
            reasons.append('LISTING_DATE_UNKNOWN')
        elif listed > as_of:
            reasons.append('NOT_YET_LISTED')
        if delisted is not None:
            if not _valid_day(delisted):
                reasons.append('DELISTING_DATE_INVALID')
            elif delisted <= as_of:
                reasons.append('DELISTED_AS_OF')
        rules = row.get('execution_rules', details.get('execution_rules'))
        if not _known_evidence(rules, as_of):
            pending.append('EXECUTION_RULES_UNVERIFIED_ASOF')

        if kind == 'A_SHARE':
            options = industry.get(item['code'], [])
            if not options:
                reasons.append('INDUSTRY_CLASSIFICATION_MISSING_ASOF')
                pending.append('CLASSIFICATION_OR_SECURITY_CODE_CHANGE_MAPPING_UNVERIFIED')
            else:
                published = max(r['announcement_published_date'] for r in options)
                latest = [r for r in options if r['announcement_published_date'] == published]
                divisions = {r.get('division_code') for r in latest}
                if len(divisions) != 1 or not re.fullmatch(r'[0-9]{2}', str(next(iter(divisions)))):
                    reasons.append('INDUSTRY_CLASSIFICATION_CONFLICT')
                else:
                    division = next(iter(divisions))
                    item.update(division_code=division, classification_published_date=published,
                                classification_document_ids=sorted({r['source_document_id'] for r in latest if r.get('source_document_id') is not None}),
                                classification_observed_at=sorted({r['observed_at'] for r in latest if r.get('observed_at')}),
                                selection_group='A_SHARE:' + division)
                    item['coarse_candidate'] = (style == 'balanced' or
                        (style == 'conservative' and division in {'66', '68'}) or
                        (style == 'aggressive' and division in TECHNOLOGY | NONFERROUS))
                    if division == '66':
                        bank = row.get('bank_evidence', details.get('bank_evidence'))
                        item['industry_scope_label'] = '货币金融服务（66），不等同于银行'
                        item['is_bank_with_dated_evidence'] = bank.get('is_bank') if _known_evidence(bank, as_of) and type(bank.get('is_bank')) is bool else None
                        if item['is_bank_with_dated_evidence'] is None:
                            pending.append('NARROW_BANK_CLASSIFICATION_REQUIRES_FINANCIAL_EVIDENCE')
                    if division in TECHNOLOGY:
                        item['subjective_scope_label'] = 'TECHNOLOGY_39_63_64_65_NOT_OFFICIAL_TECH_SECTOR'
                    elif division in NONFERROUS:
                        item['subjective_scope_label'] = 'NONFERROUS_MINING_09_AND_SMELTING_32'
        else:
            category = ETF_CATEGORIES.get(row.get('board'), 'UNCLASSIFIED_ETF')
            item.update(etf_category=category, selection_group='ETF:' + category, underlying_key=None)
            item['coarse_candidate'] = style != 'conservative' or category in CONSERVATIVE_ETFS
            underlying = row.get('underlying', details.get('underlying'))
            if _known_evidence(underlying, as_of) and isinstance(underlying.get('key'), str) and underlying['key'].strip():
                item['underlying_key'] = underlying['key']
            else:
                pending.append('ETF_UNDERLYING_UNKNOWN_ASOF_NO_GUESSED_DEDUPLICATION')
            pending.append('ETF_CATEGORY_IS_COARSE_EXPOSURE_RULES_REQUIRE_REVIEW')
        if not item['coarse_candidate']:
            reasons.append('OUTSIDE_STYLE_COARSE_SCOPE')

        if item['coarse_candidate'] and not reasons:
            if len(window) != LOOKBACK:
                reasons.append('INSUFFICIENT_STORED_CALENDAR_HISTORY')
            elif listed > window[0]:
                reasons.append('INSUFFICIENT_LISTED_HISTORY_FOR_60_SESSIONS')
            else:
                item['liquidity_evaluated'] = True
                missing, invalid, conflicting, amounts = [], [], [], []
                for day in window:
                    values = bars[item['code']].get(day, [])
                    if not values:
                        missing.append(day)
                    elif any(not _finite(v) or v < 0 for v in values):
                        invalid.append(day)
                    elif len(set(values)) != 1:
                        conflicting.append(day)
                    else:
                        amounts.append(values[0])
                item.update(missing_amount_dates=missing, invalid_amount_dates=invalid,
                            conflicting_amount_dates=conflicting, valid_amount_sessions=len(amounts))
                if missing: reasons.append('MISSING_LOOKBACK_BARS')
                if invalid: reasons.append('INVALID_LOOKBACK_AMOUNT')
                if conflicting: reasons.append('CONFLICTING_LOOKBACK_AMOUNT')
                if not reasons:
                    item['median_amount'] = float(median(amounts))
                    if item['median_amount'] <= 0:
                        reasons.append('NONPOSITIVE_MEDIAN_AMOUNT')
        audit.append(item)

    ranked = sorted((r for r in audit if not r['exclusion_reasons']), key=lambda r: (-r['median_amount'], r['symbol']))
    underlying_winner, group_count = {}, Counter()
    for item in ranked:
        key = item.get('underlying_key')
        if item['asset_class'] == 'ETF' and key:
            if key in underlying_winner:
                item['exclusion_reasons'].append('ETF_SAME_UNDERLYING_LOWER_LIQUIDITY')
                item['deduplicated_against'] = underlying_winner[key]
                continue
            underlying_winner[key] = item['symbol']
        group_count[item['selection_group']] += 1
        item['liquidity_rank_in_group'] = group_count[item['selection_group']]
        limit = top_n_per_industry if item['asset_class'] == 'A_SHARE' else top_n_per_etf_category
        if item['liquidity_rank_in_group'] > limit:
            item['exclusion_reasons'].append('BELOW_GROUP_LIQUIDITY_TOP_N')
        else:
            item['selected'] = True
    selected = [r for r in ranked if r['selected']]
    return {'version': VERSION, 'as_of': as_of, 'style': style,
            'historical_reconstruction': True, 'vintage_unverified': True, 'approved': False,
            'latest_snapshot_dates': class_dates,
            'snapshot_lag_days': {k: (date.fromisoformat(as_of)-date.fromisoformat(v)).days for k, v in class_dates.items()},
            'liquidity_window': {'basis': 'PREVIOUS_60_STORED_OPEN_DAYS_STRICTLY_BEFORE_ASOF', 'dates': window,
                                 'amount_source': 'emquant', 'adjust_mode': 'none', 'ranking': 'MEDIAN_AMOUNT_DESC_SYMBOL_ASC_TIEBREAK',
                                 'calendar_independently_verified': False},
            'top_n_per_industry': top_n_per_industry, 'top_n_per_etf_category': top_n_per_etf_category,
            'selected': selected, 'selected_symbols': [r['symbol'] for r in selected], 'audit': audit,
            'exclusion_counts': dict(Counter(reason for r in audit for reason in r['exclusion_reasons'])),
            'limitations': ['Monthly membership and flags do not prove daily tradability or historical vintages.',
                           'Exact security codes only: name similarity and listing dates never merge old/new security codes.',
                           '66 is monetary financial services, not an independently verified pure-bank universe.',
                           'Technology 39/63/64/65 and nonferrous 09/32 are explicit subjective candidate scopes.',
                           'Selected research candidates still require dated execution, underlying and corporate-action review.']}


def load_candidate_inputs(conn_ro, as_of):
    """Read public research tables only; caller must provide query_only connection.

    Return keyword arguments for select_candidates(style=..., **inputs).
    The caller should begin a read transaction to keep all input queries in one
    snapshot when collection is running concurrently; this function never
    changes the caller's transaction or query_only setting.
    Capture timestamps are preserved, never rewritten into historical dates.
    Each symbol's latest past row is loaded, including omitted old members so
    selection can exclude them against the latest whole asset-class snapshot.
    """
    _day(as_of)
    if conn_ro.execute('PRAGMA query_only').fetchone()[0] != 1:
        raise ValueError('READ_ONLY_QUERY_ONLY_CONNECTION_REQUIRED')
    def records(sql, params=()):
        cursor = conn_ro.execute(sql, params)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    calendar = [r['trade_date'] for r in records(
        "SELECT trade_date FROM trading_calendar WHERE market='CN' AND is_open=1 AND trade_date<? ORDER BY trade_date DESC LIMIT 60", (as_of,))][::-1]
    snapshots = records('''WITH latest AS (
        SELECT asset_class,symbol,MAX(trade_date) trade_date FROM market_security_snapshots
        WHERE trade_date<=? AND asset_class IN ('A_SHARE','ETF') GROUP BY asset_class,symbol)
        SELECT s.*,d.observed_at,d.captured_at FROM market_security_snapshots s
        JOIN latest l ON s.asset_class=l.asset_class AND s.symbol=l.symbol AND s.trade_date=l.trade_date
        JOIN source_documents d ON d.id=s.source_document_id
        ORDER BY s.asset_class,s.symbol,s.source_document_id''', (as_of,))
    classifications = records('''SELECT * FROM industry_classification_snapshots
        WHERE announcement_published_date<=? ORDER BY symbol,announcement_published_date,source_document_id''', (as_of,))
    daily_bars = []
    if calendar:
        daily_bars = records('''SELECT b.asset_symbol,b.trade_date,b.amount,b.adjust_mode,
            s.code source_code,b.captured_at,b.raw_path FROM market_daily_bars b
            JOIN data_sources s ON s.id=b.source_id
            WHERE s.code='emquant' AND b.adjust_mode='none' AND b.trade_date IN ('''
            + ','.join('?' for _ in calendar) + ') ORDER BY b.asset_symbol,b.trade_date', calendar)
    return {'as_of': as_of, 'calendar': calendar, 'snapshots': snapshots,
            'classifications': classifications, 'daily_bars': daily_bars}
