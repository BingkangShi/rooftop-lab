"""Pure causal factor research; no I/O, database, network, SDK or model calls.

The caller supplies an audited causal total-return index or an explicitly
identified causal adjusted technical-price index, not today's qfq prices or
an executable fill price. Feature and label bases are independently declared
and frozen; technical-price returns are never relabelled total returns.
Source references and vintage flags here
are checked structurally; this module cannot authenticate historical evidence.
Forward labels are calendar-aligned diagnostic close-to-close returns, never
a portfolio return, achievable trade or proof of the investment targets.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from itertools import combinations
import json
import math
from statistics import mean, median, stdev

VERSION = 'subjective-factors-v1'
TRAIN_START, TRAIN_END = '2024-09-01', '2026-02-28'
VALIDATION_START, VALIDATION_END = '2026-03-01', '2026-09-01'
SHANGHAI = timezone(timedelta(hours=8))
PRICE_FACTORS = ('momentum20', 'momentum60', 'vol20', 'drawdown60', 'liquidity20')
TOTAL_RETURN_BASIS = 'CAUSAL_TOTAL_RETURN'
TECHNICAL_PRICE_BASIS = 'CAUSAL_ADJUSTED_TECHNICAL_PRICE'
PRICE_BASIS_FIELDS = {TOTAL_RETURN_BASIS: 'total_return_index',
                      TECHNICAL_PRICE_BASIS: 'technical_price_index'}
LABEL_INTERPRETATIONS = {
    TOTAL_RETURN_BASIS: 'DIAGNOSTIC_TOTAL_RETURN_CLOSE_TO_CLOSE_NOT_EXECUTABLE_PNL',
    TECHNICAL_PRICE_BASIS: 'DIAGNOSTIC_TECHNICAL_PRICE_RETURN_NOT_TOTAL_RETURN_OR_ACCOUNT_NET_PNL',
}
STYLE_PRIORS = {
    'conservative': {'vol20': 3., 'drawdown60': 3., 'dividend_yield_ttm': 3., 'pb_mrq': 2., 'momentum60': 1.},
    'balanced': {'momentum60': 2., 'vol20': 2., 'drawdown60': 2., 'momentum20': 1.},
    'aggressive': {'momentum20': 3., 'momentum60': 3., 'news_sentiment': 2., 'liquidity20': 1.5},
}


def _hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode()).hexdigest()


def _sealed(value, field):
    value[field] = _hash(value)
    return value


def _verify(value, field):
    if not isinstance(value, dict) or value.get(field) != _hash({k: v for k, v in value.items() if k != field}):
        raise ValueError('ARTIFACT_HASH_MISMATCH')


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('ISO_DATE_REQUIRED')
    return value


def _stamp(value):
    if not isinstance(value, str):
        raise ValueError('TIMEZONE_AWARE_TIMESTAMP_REQUIRED')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('TIMEZONE_AWARE_TIMESTAMP_REQUIRED')
    return parsed.astimezone(SHANGHAI)


def _close(day):
    return datetime.combine(date.fromisoformat(day), time(15), SHANGHAI)


def _end(day):
    return datetime.combine(date.fromisoformat(day), time.max, SHANGHAI)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _refs(value):
    return isinstance(value, list) and bool(value) and all(isinstance(ref, str) and ref.strip() for ref in value)


def _calendar(value):
    if not isinstance(value, list) or not value:
        raise ValueError('NONEMPTY_EXPLICIT_CALENDAR_REQUIRED')
    result = [_day(day) for day in value]
    if result != sorted(set(result)):
        raise ValueError('CALENDAR_MUST_BE_SORTED_UNIQUE')
    return result


def _basis_field(basis):
    if not isinstance(basis, str) or basis not in PRICE_BASIS_FIELDS:
        raise ValueError('UNSUPPORTED_CAUSAL_PRICE_BASIS')
    return PRICE_BASIS_FIELDS[basis]


def _model_bases(model):
    # Existing v1 TRI-only artifacts remain readable, with their old hash.
    value = model.get('basis_contract', {'feature_basis': TOTAL_RETURN_BASIS,
        'feature_value_field': 'total_return_index', 'label_basis': TOTAL_RETURN_BASIS,
        'label_value_field': 'total_return_index'})
    if not isinstance(value, dict) or value != {
            'feature_basis': value.get('feature_basis'),
            'feature_value_field': _basis_field(value.get('feature_basis')),
            'label_basis': value.get('label_basis'),
            'label_value_field': _basis_field(value.get('label_basis'))}:
        raise ValueError('FROZEN_BASIS_CONTRACT_INVALID')
    return deepcopy(value)


def _input_basis(bundle, role):
    key, field_key = role + '_basis', role + '_value_field'
    rows_key = 'observations' if role == 'feature' else 'labels'
    rows = bundle.get(rows_key) if isinstance(bundle, dict) else bundle
    if not isinstance(rows, list):
        raise ValueError('BASIS_BOUND_INPUT_ROWS_REQUIRED')
    # Untagged old v1 inputs mean TRI only. They can never silently inherit a
    # technical model's basis or be relabelled by a wrapper around legacy rows.
    declared = bundle.get(key) if isinstance(bundle, dict) else None
    if role == 'label' and declared == LABEL_INTERPRETATIONS[TOTAL_RETURN_BASIS]:
        declared = TOTAL_RETURN_BASIS  # legacy label wrapper text
    row_bases = {row.get(key, TOTAL_RETURN_BASIS) for row in rows if isinstance(row, dict)}
    if any(not isinstance(row, dict) for row in rows) or len(row_bases) > 1:
        raise ValueError('MIXED_OR_INVALID_' + role.upper() + '_BASES')
    basis = declared if declared is not None else next(iter(row_bases), TOTAL_RETURN_BASIS)
    field = _basis_field(basis)
    if row_bases and row_bases != {basis}:
        raise ValueError('WRAPPER_ROW_' + role.upper() + '_BASIS_MISMATCH')
    if isinstance(bundle, dict):
        if bundle.get(field_key, field) != field:
            raise ValueError('BASIS_VALUE_FIELD_MISMATCH')
        if role == 'feature' and bundle.get('price_basis', 'CALLER_AUDITED_' + basis) != 'CALLER_AUDITED_' + basis:
            raise ValueError('FEATURE_PRICE_BASIS_MISMATCH')
        if role == 'label' and bundle.get('label_interpretation', LABEL_INTERPRETATIONS[basis]) != LABEL_INTERPRETATIONS[basis]:
            raise ValueError('LABEL_INTERPRETATION_MISMATCH')
    for row in rows:
        if row.get(field_key, field) != field:
            raise ValueError('BASIS_VALUE_FIELD_MISMATCH')
        if role == 'feature':
            for name, feature in row.get('factors', {}).items():
                if name in PRICE_FACTORS and name != 'liquidity20' and (
                        feature.get('feature_basis', basis) != basis or feature.get('input_field', field) != field):
                    raise ValueError('FACTOR_ROW_BASIS_MISMATCH')
        elif row.get('label_interpretation', LABEL_INTERPRETATIONS[basis]) != LABEL_INTERPRETATIONS[basis]:
            raise ValueError('LABEL_INTERPRETATION_MISMATCH')
    return {key: basis, field_key: field}


def validate_input_bases(observations, labels=None, *, frozen_model=None):
    """Bind semantic bases/fields, not source authenticity or account returns.

    Call before discarding a wrapper or executing validation. Legacy untagged
    rows retain the original TRI-only meaning; technical inputs require tags.
    """
    contract = _input_basis(observations, 'feature')
    if labels is not None:
        contract.update(_input_basis(labels, 'label'))
    if frozen_model is not None:
        expected = _model_bases(validate_factor_model(frozen_model))
        if any(value != expected[key] for key, value in contract.items()):
            raise ValueError('FROZEN_INPUT_BASIS_MISMATCH')
    return contract


def _prepare(series, calendar, price_evidence, basis=TOTAL_RETURN_BASIS):
    price_field = _basis_field(basis)
    calendar = _calendar(calendar)
    if not isinstance(series, dict) or not series or not isinstance(price_evidence, dict):
        raise ValueError('SERIES_AND_CAUSAL_PRICE_EVIDENCE_REQUIRED')
    prepared, calendar_set = {}, set(calendar)
    for symbol, rows in sorted(series.items()):
        evidence = price_evidence.get(symbol, {})
        if (not isinstance(symbol, str) or not symbol or not isinstance(rows, list)
                or evidence.get('basis') != basis
                or evidence.get('causal_audit_passed') is not True or not _refs(evidence.get('source_refs'))):
            raise ValueError('CAUSAL_PRICE_EVIDENCE_REQUIRED')
        by_date = {}
        for source in rows:
            row = deepcopy(source)
            day = _day(row['date'])
            if day not in calendar_set or day in by_date:
                raise ValueError('PRICE_DATE_DUPLICATE_OR_OUTSIDE_CALENDAR')
            available = _stamp(row['available_at'])
            if available < _close(day):
                raise ValueError('DAILY_CLOSE_AVAILABLE_BEFORE_CLOSE')
            for key in (price_field, 'amount'):
                value = row.get(key)
                if value is not None and (not _finite(value) or value < 0 or (key == price_field and value == 0)):
                    raise ValueError('INVALID_PRICE_OR_AMOUNT')
            if row.get('observed_at') is not None:
                _stamp(row['observed_at'])
            row['_available'] = available
            by_date[day] = row
        prepared[symbol] = by_date
    return calendar, prepared


def _synthetic(price_evidence):
    return any(item.get('synthetic') is True or any(ref.startswith('synthetic:') for ref in item['source_refs'])
               for item in price_evidence.values())


def _window(rows, days, signal, field, audit_refs):
    selected = [rows.get(day) for day in days]
    if any(row is None for row in selected):
        return None, 'MISSING_CALENDAR_OBSERVATION'
    if any(row['_available'] > signal for row in selected):
        return None, 'UNAVAILABLE_BY_SIGNAL'
    if any(not _refs(row.get('source_refs')) for row in selected):
        return None, 'MISSING_SOURCE_REFERENCES'
    if any(row.get(field) is None for row in selected):
        return None, 'MISSING_VALUE'
    return {'values': [row[field] for row in selected],
            'available_at': max(row['_available'] for row in selected).isoformat(),
            'source_refs': sorted(set(audit_refs).union(*(row['source_refs'] for row in selected)))}, 'AVAILABLE'


def _external_rows(exogenous):
    result = defaultdict(list)
    for source in exogenous:
        row = deepcopy(source)
        if (not isinstance(row.get('factor'), str) or not row['factor']
                or row['factor'] in PRICE_FACTORS or not isinstance(row.get('symbol'), str)):
            raise ValueError('EXOGENOUS_FACTOR_IDENTITY_INVALID')
        if row.get('value') is not None and not _finite(row['value']):
            raise ValueError('EXOGENOUS_VALUE_MUST_BE_FINITE_OR_NONE')
        row['_available'] = _stamp(row['available_at'])
        row['_observed'] = _stamp(row['observed_at'])
        row['_published'] = _stamp(row['published_at']) if row.get('published_at') else None
        row['event_date'] = _day(row['event_date'])
        if row['_published'] and row['_published'] > row['_available']:
            raise ValueError('PUBLICATION_AFTER_AVAILABILITY')
        result[(row['symbol'], row['factor'])].append(row)
    for rows in result.values():
        rows.sort(key=lambda row: (row['_available'], row['event_date'], row['_observed']))
        identities = [(row['_available'], row['event_date'], row['_observed']) for row in rows]
        if len(set(identities)) != len(identities):
            raise ValueError('AMBIGUOUS_EXOGENOUS_REVISION')
    return result


def compute_features(series, calendar, as_of, *, price_evidence, exogenous=(), include_prior_signal=False,
                     feature_basis=TOTAL_RETURN_BASIS):
    """Compute every signal-close observation in the fixed research windows.

    ``series`` maps symbol -> rows {date,index field,amount,available_at,
    source_refs}. The index field is total_return_index (default) or explicitly
    technical_price_index. price_evidence[symbol] needs the matching basis,
    causal_audit_passed=True and source_refs. Warmup rows may precede training.
    Exogenous rows additionally require symbol (or '*'), factor, value,
    event_date, observed_at and optional published_at / historical_vintage_verified.
    A value backdated before its actual observation needs a vintage attestation;
    publication time alone cannot authenticate the originally published value.
    include_prior_signal=True also emits the calendar's last pre-training close
    for the first training day's next-open fill; lifecycle still excludes it.
    """
    cutoff = _stamp(as_of)
    price_field = _basis_field(feature_basis)
    calendar, prepared = _prepare(series, calendar, price_evidence, feature_basis)
    if type(include_prior_signal) is not bool:
        raise ValueError('INCLUDE_PRIOR_SIGNAL_MUST_BE_BOOLEAN')
    prior_day = max((day for day in calendar if day < TRAIN_START), default=None)
    if include_prior_signal and prior_day is None:
        raise ValueError('PRIOR_TRAINING_SIGNAL_DATE_REQUIRED')
    external = _external_rows(exogenous)
    observations, reasons = [], Counter()
    for symbol, rows in prepared.items():
        audit = price_evidence[symbol]
        names = sorted({name for owner, name in external if owner in ('*', symbol)})
        for index, day in enumerate(calendar):
            signal = _close(day)
            if not (TRAIN_START <= day <= VALIDATION_END or (include_prior_signal and day == prior_day)) or signal > cutoff:
                continue
            factors = {}
            for name, count, field in (('momentum20', 21, price_field), ('momentum60', 61, price_field),
                                       ('vol20', 21, price_field), ('drawdown60', 61, price_field),
                                       ('liquidity20', 20, 'amount')):
                data, status = (None, 'INSUFFICIENT_WARMUP') if index + 1 < count else _window(
                    rows, calendar[index + 1 - count:index + 1], signal, field, audit['source_refs'])
                feature = {'value': None, 'status': status, 'source_refs': [], 'available_at': None,
                           'unit': 'CNY' if name == 'liquidity20' else 'fraction',
                           'historical_vintage_independently_verified': False,
                           'input_field': field,
                           'feature_basis': feature_basis if field == price_field else 'TRADED_AMOUNT'}
                if data is not None:
                    values = data.pop('values')
                    if name.startswith('momentum'):
                        value = values[-1] / values[0] - 1
                    elif name == 'vol20':
                        value = stdev([right / left - 1 for left, right in zip(values, values[1:])]) * math.sqrt(252)
                    elif name == 'drawdown60':
                        peak, value = values[0], 0.
                        for price in values:
                            peak = max(peak, price); value = min(value, price / peak - 1)
                    else:
                        value = median(values)
                    if not _finite(value):
                        raise ValueError('DERIVED_FACTOR_NOT_FINITE')
                    feature.update(data, value=value, causal_audit_attested=True)
                reasons[status] += 1
                factors[name] = feature
            for name in names:
                # Symbol-specific observations take precedence only if already
                # available; future revisions do not remove an earlier value.
                local = [row for row in external.get((symbol, name), []) if row['_available'] <= signal]
                broad = [row for row in external.get(('*', name), []) if row['_available'] <= signal]
                def time_supported(row):
                    return (row['_available'] >= row['_observed'] or row.get('historical_vintage_verified') is True)
                # An unverified revision retrieved in the future cannot erase a
                # previously usable historical value merely by backdating it.
                choices = [row for row in local if time_supported(row)] or [row for row in broad if time_supported(row)]
                feature = {'value': None, 'status': 'NO_AVAILABLE_OBSERVATION', 'source_refs': [], 'available_at': None,
                           'unit': None, 'historical_vintage_independently_verified': False}
                if choices:
                    row = choices[-1]
                    status = 'AVAILABLE'
                    if row['event_date'] > day:
                        status = 'FUTURE_EVENT_NOT_OBSERVED'
                    elif not _refs(row.get('source_refs')):
                        status = 'MISSING_SOURCE_REFERENCES'
                    elif row['_available'] < row['_observed'] and row.get('historical_vintage_verified') is not True:
                        status = 'UNVERIFIED_HISTORICAL_VINTAGE'
                    elif row.get('value') is None:
                        status = 'MISSING_VALUE'
                    elif name in ('pe_ttm', 'pb_mrq') and row['value'] <= 0:
                        status = 'NONPOSITIVE_VALUATION_NOT_VALUE_RANKABLE'
                    feature.update(status=status, available_at=row['available_at'], observed_at=row['observed_at'],
                                   published_at=row.get('published_at'), event_date=row['event_date'],
                                   source_refs=row.get('source_refs', []), unit=row.get('unit'),
                                   historical_vintage_attested=row.get('historical_vintage_verified') is True)
                    if status == 'AVAILABLE':
                        feature['value'] = row['value']
                elif local or broad:
                    feature['status'] = 'UNVERIFIED_HISTORICAL_VINTAGE'
                reasons[feature['status']] += 1
                factors[name] = feature
            observations.append({'symbol': symbol, 'signal_date': day, 'signal_at': signal.isoformat(),
                                 'factors': factors, 'synthetic': _synthetic({symbol: audit}),
                                 'feature_basis': feature_basis, 'feature_value_field': price_field})
    observations.sort(key=lambda row: (row['signal_date'], row['symbol']))
    return {'version': VERSION, 'kind': 'FACTOR_OBSERVATIONS', 'as_of': cutoff.isoformat(), 'observations': observations,
            'calendar': calendar, 'calendar_sha256': _hash(calendar), 'synthetic': _synthetic(price_evidence),
            'include_prior_signal': include_prior_signal, 'prior_signal_date': prior_day if include_prior_signal else None,
            'diagnostics': dict(reasons), 'price_basis': 'CALLER_AUDITED_' + feature_basis,
            'feature_basis': feature_basis, 'feature_value_field': price_field,
            'formulas': {'momentum20/60': 'index[t]/index[t-N]-1',
                         'vol20': 'sample standard deviation of 20 daily returns times sqrt(252)',
                         'drawdown60': 'most negative running-peak drawdown over 60 intervals (61 prices)',
                         'liquidity20': 'median CNY traded amount over 20 explicit calendar days'},
            'limitations': ['No missing-value forward fill; no qfq conversion or executable-price claim.',
                            'Audits, source references and vintage flags are caller attestations, not source authentication.']}


def build_forward_labels(series, calendar, as_of, *, price_evidence, horizon=5,
                         label_basis=TOTAL_RETURN_BASIS):
    """Independent diagnostic basis; exact calendar steps, never account PNL.

    Technical labels are opt-in, use technical_price_index and cannot stand in
    for cash-dividend/total-return labels. No missing interval is bridged.
    """
    if type(horizon) is not int or not 1 <= horizon <= 60:
        raise ValueError('LABEL_HORIZON_BOUNDARY')
    cutoff = _stamp(as_of)
    price_field = _basis_field(label_basis)
    calendar, prepared = _prepare(series, calendar, price_evidence, label_basis)
    labels = []
    for symbol, rows in prepared.items():
        for index, day in enumerate(calendar):
            if not TRAIN_START <= day <= VALIDATION_END or _close(day) > cutoff:
                continue
            target = calendar[index + horizon] if index + horizon < len(calendar) else None
            item = {'symbol': symbol, 'signal_date': day, 'signal_at': _close(day).isoformat(),
                    'target_date': target, 'horizon_days': horizon, 'forward_return': None,
                    'available_at': None, 'source_refs': [], 'status': 'PENDING_HORIZON',
                    'synthetic': _synthetic({symbol: price_evidence[symbol]}),
                    'label_basis': label_basis, 'label_value_field': price_field,
                    'label_interpretation': LABEL_INTERPRETATIONS[label_basis]}
            if target and _close(target) <= cutoff:
                data, status = _window(rows, calendar[index:index + horizon + 1], cutoff,
                                       price_field, price_evidence[symbol]['source_refs'])
                item['status'] = status
                if data:
                    values = data.pop('values'); left, right = values[0], values[-1]
                    value = right / left - 1
                    if not _finite(value):
                        raise ValueError('DERIVED_LABEL_NOT_FINITE')
                    item.update(data, forward_return=value, status='MATURED')
            labels.append(item)
    labels.sort(key=lambda row: (row['signal_date'], row['symbol']))
    return {'version': VERSION, 'kind': 'CALENDAR_FORWARD_LABELS', 'as_of': cutoff.isoformat(),
            'calendar': calendar, 'calendar_sha256': _hash(calendar), 'horizon_days': horizon,
            'labels': labels, 'synthetic': _synthetic(price_evidence),
            'label_basis': label_basis, 'label_value_field': price_field,
            'label_interpretation': LABEL_INTERPRETATIONS[label_basis]}


def average_ranks(values):
    """One-based ranks, exact ties get their average, no symbol tie-breaking."""
    if any(not _finite(value) for value in values):
        raise ValueError('FINITE_RANK_VALUES_REQUIRED')
    order = sorted(range(len(values)), key=values.__getitem__)
    result, start = [0.] * len(values), 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[stop]] == values[order[start]]:
            stop += 1
        for index in order[start:stop]:
            result[index] = (start + 1 + stop) / 2
        start = stop
    return result


def spearman(left, right, min_count=3):
    if len(left) != len(right):
        raise ValueError('CORRELATION_LENGTH_MISMATCH')
    if len(left) < min_count:
        return None
    x, y = average_ranks(left), average_ranks(right)
    xbar, ybar = mean(x), mean(y)
    dx, dy = [value - xbar for value in x], [value - ybar for value in y]
    denominator = math.sqrt(sum(value * value for value in dx) * sum(value * value for value in dy))
    return sum(a * b for a, b in zip(dx, dy)) / denominator if denominator else None


def _known_feature(feature, signal):
    if not isinstance(feature, dict) or feature.get('value') is None:
        return False
    if not _finite(feature['value']):
        raise ValueError('FACTOR_VALUE_MUST_BE_FINITE_OR_NONE')
    return (feature.get('status') == 'AVAILABLE' and _refs(feature.get('source_refs'))
            and feature.get('available_at') is not None and _stamp(feature['available_at']) <= signal)


def _summary(daily, expected, known, paired):
    values = [item['rank_ic'] for item in daily if item['rank_ic'] is not None]
    deviation = stdev(values) if len(values) > 1 else None
    return {'expected_observations': expected, 'known_factor_observations': known,
            'matured_label_pairs': paired, 'coverage': known / expected if expected else None,
            'matured_label_coverage_of_known': paired / known if known else None,
            'ic_days': len(values), 'mean_rank_ic': mean(values) if values else None,
            'rank_ic_std': deviation, 'rank_ic_ir_unscaled': mean(values) / deviation if deviation else None,
            'positive_ic_fraction': sum(value > 0 for value in values) / len(values) if values else None}


def evaluate_factor_lifecycle(observations, labels, as_of, *, window='training', frozen_model=None,
                              calendar=None, universe_by_date=None, horizon=5, min_cross_section=3):
    """Cross-sectional RankIC, coverage, redundancy and signal-month lifecycle.

    Training is capped at 2026-02-28 even if called later. Validation requires
    a frozen training model; labels must have matured by the evaluation cutoff.
    Coverage defaults to supplied observations, not the whole market. Supply
    universe_by_date={day:[symbols]} to expose wholly missing asset/date rows.
    """
    if window not in ('training', 'validation') or type(min_cross_section) is not int or min_cross_section < 3:
        raise ValueError('EVALUATION_WINDOW_OR_MINIMUM_INVALID')
    if type(horizon) is not int or not 1 <= horizon <= 60:
        raise ValueError('LABEL_HORIZON_BOUNDARY')
    cutoff = min(_stamp(as_of), _end(TRAIN_END if window == 'training' else VALIDATION_END))
    start, end = (TRAIN_START, TRAIN_END) if window == 'training' else (VALIDATION_START, VALIDATION_END)
    if window == 'validation':
        validate_factor_model(frozen_model)
        if frozen_model['label_horizon_days'] != horizon:
            raise ValueError('FROZEN_LABEL_HORIZON_MISMATCH')
    basis_contract = validate_input_bases(observations, labels,
        frozen_model=frozen_model if window == 'validation' else None)
    observed = observations['observations'] if isinstance(observations, dict) else observations
    label_rows = labels['labels'] if isinstance(labels, dict) else labels
    calendar = _calendar(calendar if calendar is not None else labels.get('calendar') if isinstance(labels, dict) else None)
    day_index = {day: index for index, day in enumerate(calendar)}
    if isinstance(labels, dict) and labels.get('calendar_sha256') != _hash(calendar):
        raise ValueError('LABEL_CALENDAR_HASH_MISMATCH')
    if isinstance(labels, dict) and labels.get('horizon_days', horizon) != horizon:
        raise ValueError('LABEL_BUNDLE_HORIZON_MISMATCH')
    if isinstance(observations, dict) and observations.get('calendar_sha256', _hash(calendar)) != _hash(calendar):
        raise ValueError('FEATURE_LABEL_CALENDAR_MISMATCH')
    by_date, factor_names, source_refs, seen = defaultdict(dict), set(), set(), set()
    synthetic = False
    for row in observed:
        day, symbol = _day(row['signal_date']), row['symbol']
        identity = (day, symbol)
        if identity in seen:
            raise ValueError('DUPLICATE_FACTOR_OBSERVATION')
        seen.add(identity)
        if not start <= day <= end or _close(day) > cutoff:
            continue
        if day not in day_index or _stamp(row['signal_at']) != _close(day):
            raise ValueError('FACTOR_SIGNAL_DATE_OR_TIME_INVALID')
        if universe_by_date is not None and symbol not in universe_by_date.get(day, []):
            continue
        by_date[day][symbol] = row
        factor_names.update(row['factors'])
        synthetic |= row.get('synthetic') is True
    expected = {day: set(rows) for day, rows in by_date.items()}
    if universe_by_date is not None:
        for day, symbols in universe_by_date.items():
            _day(day)
            if start <= day <= end and _close(day) <= cutoff:
                if day not in day_index or not isinstance(symbols, list) or len(set(symbols)) != len(symbols):
                    raise ValueError('UNIVERSE_DATE_OR_MEMBERSHIP_INVALID')
                expected[day] = set(symbols)
    matured, label_states, label_seen = {}, Counter(), set()
    for row in label_rows:
        if row.get('horizon_days') != horizon:
            continue
        day, symbol = _day(row['signal_date']), row['symbol']
        identity = (day, symbol)
        if identity in label_seen:
            raise ValueError('DUPLICATE_FORWARD_LABEL')
        label_seen.add(identity)
        if day not in expected or symbol not in expected[day]:
            continue
        target_index = day_index[day] + horizon
        target = calendar[target_index] if target_index < len(calendar) else None
        if row.get('target_date') != target:
            raise ValueError('LABEL_NOT_EXACT_CALENDAR_HORIZON')
        if target is None or _close(target) > cutoff or row.get('available_at') is None:
            label_states['NOT_MATURED_BY_CUTOFF'] += 1; continue
        available = _stamp(row['available_at'])
        if available < _close(target):
            raise ValueError('LABEL_AVAILABLE_BEFORE_TARGET_CLOSE')
        if available > cutoff:
            label_states['NOT_MATURED_BY_CUTOFF'] += 1; continue
        if row.get('forward_return') is None or row.get('status') != 'MATURED' or not _refs(row.get('source_refs')):
            label_states['MISSING_OR_UNVERIFIED_LABEL'] += 1; continue
        if not _finite(row['forward_return']) or row['forward_return'] < -1:
            raise ValueError('INVALID_FORWARD_RETURN')
        matured[identity] = row['forward_return']
        source_refs.update(row['source_refs']); synthetic |= row.get('synthetic') is True
        label_states['MATURED'] += 1
    known, factors, units = {}, {}, {}
    for name in sorted(factor_names):
        daily, totals = [], Counter()
        for day in sorted(expected):
            values = {}
            for symbol, row in by_date.get(day, {}).items():
                feature = row['factors'].get(name)
                if _known_feature(feature, _close(day)):
                    unit = feature.get('unit')
                    if name in units and units[name] != unit:
                        raise ValueError('FACTOR_UNITS_INCONSISTENT')
                    units[name] = unit
                    values[symbol] = feature['value']; source_refs.update(feature['source_refs'])
            known[(day, name)] = values
            paired = sorted(symbol for symbol in values if (day, symbol) in matured)
            ic = spearman([values[symbol] for symbol in paired], [matured[(day, symbol)] for symbol in paired], min_cross_section)
            daily.append({'signal_date': day, 'rank_ic': ic, 'expected': len(expected[day]),
                          'known': len(values), 'matured_pairs': len(paired)})
            totals.update(expected=len(expected[day]), known=len(values), paired=len(paired))
        monthly = []
        direction = frozen_model['directions'].get(name) if frozen_model is not None else None
        for month in sorted({item['signal_date'][:7] for item in daily}):
            items = [item for item in daily if item['signal_date'].startswith(month)]
            stats = _summary(items, sum(item['expected'] for item in items), sum(item['known'] for item in items),
                             sum(item['matured_pairs'] for item in items))
            signed = stats['mean_rank_ic'] * direction if stats['mean_rank_ic'] is not None and direction is not None else stats['mean_rank_ic']
            monthly.append({'month': month, **stats, 'direction_adjusted_mean_rank_ic': signed,
                            'status_basis': 'FROZEN_DIRECTION' if direction is not None else 'RAW_FACTOR',
                            'status': 'INSUFFICIENT_IC_DAYS' if stats['ic_days'] < 5 else
                            'POSITIVE' if signed > 0 else 'NEGATIVE' if signed < 0 else 'NEUTRAL'})
        factors[name] = {**_summary(daily, totals['expected'], totals['known'], totals['paired']),
                         'unit': units.get(name), 'model_direction': direction, 'daily': daily, 'monthly': monthly}
    redundancy = []
    for left, right in combinations(sorted(factors), 2):
        values = []
        for day in sorted(expected):
            x, y = known[(day, left)], known[(day, right)]
            symbols = sorted(set(x) & set(y))
            corr = spearman([x[symbol] for symbol in symbols], [y[symbol] for symbol in symbols], min_cross_section)
            if corr is not None:
                values.append(corr)
        redundancy.append({'left': left, 'right': right, 'days': len(values),
                           'mean_spearman': mean(values) if values else None,
                           'mean_abs_spearman': mean(abs(value) for value in values) if values else None})
    synthetic |= any(ref.startswith('synthetic:') for ref in source_refs)
    report = {'version': VERSION, 'kind': 'FACTOR_LIFECYCLE_RESULT', 'window': window,
              'window_start': start, 'window_end': end, 'effective_as_of': cutoff.isoformat(),
              'label_horizon_days': horizon, 'min_cross_section': min_cross_section,
              'basis_contract': basis_contract,
              'calendar_sha256': _hash(calendar), 'factors': factors, 'redundancy': redundancy,
              'label_diagnostics': dict(label_states), 'source_refs': sorted(source_refs), 'synthetic': synthetic,
              'coverage_basis': 'CALLER_ASOF_UNIVERSE' if universe_by_date is not None else 'SUPPLIED_OBSERVATIONS_NOT_FULL_MARKET',
              'frozen_model_sha256': frozen_model['model_sha256'] if frozen_model is not None else None,
              'limitations': ['Source/vintage attestations are not independently authenticated.',
                              'Overlapping forward labels are dependent; RankIC IR is unscaled and not a significance test.',
                              'Constant macro context has no cross-sectional IC; missing IC is not zero or proof of no value.',
                              'Factor association is not executable portfolio performance or target attainment.']}
    return _sealed(report, 'result_sha256')


def freeze_factor_model(training_result, style, *, weights=None, directions=None,
                        min_coverage=.5, min_ic_days=5, max_redundancy=.95, adaptation=None):
    """Fit/freeze only training statistics, style priors and declared rules.

    Automatic weights = style prior * abs(training mean RankIC), removing
    redundant factors deterministically. Directions default to training IC sign.
    A caller may supply explicit positive weights and +/-1 directions instead.
    Validation never re-fits these weights. Optional matured_ic_gate only turns
    frozen factors on/off according to an already frozen rolling-month rule.
    """
    _verify(training_result, 'result_sha256')
    if (training_result.get('kind') != 'FACTOR_LIFECYCLE_RESULT' or training_result.get('window') != 'training'
            or training_result.get('window_start') != TRAIN_START or training_result.get('window_end') != TRAIN_END
            or not _end(TRAIN_END).replace(microsecond=0) <= _stamp(training_result['effective_as_of']) <= _end(TRAIN_END)
            or style not in STYLE_PRIORS):
        raise ValueError('FIXED_COMPLETE_TRAINING_WINDOW_REQUIRED')
    if (not _finite(min_coverage) or not 0 <= min_coverage <= 1 or type(min_ic_days) is not int or min_ic_days < 1
            or not _finite(max_redundancy) or not 0 <= max_redundancy <= 1):
        raise ValueError('MODEL_SELECTION_THRESHOLDS_INVALID')
    eligible = {name: item for name, item in training_result['factors'].items()
                if item['coverage'] is not None and item['coverage'] >= min_coverage
                and item['ic_days'] >= min_ic_days and item['mean_rank_ic'] is not None and item['mean_rank_ic'] != 0}
    directions = {} if directions is None else directions
    if any(name not in eligible or type(sign) is not int or sign not in (-1, 1) for name, sign in directions.items()):
        raise ValueError('MODEL_DIRECTIONS_INVALID')
    if weights is None:
        proposed = {name: STYLE_PRIORS[style].get(name, 1.) * abs(item['mean_rank_ic']) for name, item in eligible.items()}
        picked = {}
        for name in sorted(proposed, key=lambda key: (-proposed[key], key)):
            if any(pair['mean_abs_spearman'] is not None and pair['mean_abs_spearman'] >= max_redundancy
                   and ((pair['left'] == name and pair['right'] in picked) or (pair['right'] == name and pair['left'] in picked))
                   for pair in training_result['redundancy']):
                continue
            picked[name] = proposed[name]
    else:
        if not isinstance(weights, dict) or any(name not in eligible or not _finite(value) or value <= 0 for name, value in weights.items()):
            raise ValueError('MODEL_WEIGHTS_INVALID_OR_FACTOR_INELIGIBLE')
        picked = dict(weights)
    if not picked:
        raise ValueError('NO_ELIGIBLE_TRAINING_FACTORS')
    rule = _adaptation_rule(adaptation)
    total = sum(picked.values())
    model = {'version': VERSION, 'kind': 'FROZEN_FACTOR_MODEL', 'style': style,
             'training_window': {'start': TRAIN_START, 'end': TRAIN_END},
             'training_result_sha256': training_result['result_sha256'],
             'label_horizon_days': training_result['label_horizon_days'],
             'basis_contract': _model_bases(training_result),
             'weights': {name: value / total for name, value in sorted(picked.items())},
             'directions': {name: directions.get(name, 1 if eligible[name]['mean_rank_ic'] > 0 else -1) for name in sorted(picked)},
             'units': {name: eligible[name]['unit'] for name in sorted(picked)},
             'adaptation': rule, 'selection': {'min_coverage': min_coverage, 'min_ic_days': min_ic_days,
                                             'max_redundancy': max_redundancy, 'explicit_weights': weights is not None},
             'score': 'weighted centered average-tie cross-sectional ranks; all active factors required',
             'source_refs': training_result['source_refs'], 'synthetic': training_result['synthetic'],
             'source_authentication': 'CALLER_ATTESTATIONS_ONLY', 'requires_execution_backtest': True,
             'validation_refits_weights': False}
    return _sealed(model, 'model_sha256')


def _adaptation_rule(adaptation):
    rule = deepcopy(adaptation) if adaptation is not None else {'mode': 'static'}
    if rule != {'mode': 'static'}:
        if (not isinstance(rule, dict) or set(rule) != {'mode', 'lookback_months', 'min_ic_days', 'min_signed_ic'}
                or rule['mode'] != 'matured_ic_gate'
                or type(rule['lookback_months']) is not int or not 1 <= rule['lookback_months'] <= 12
                or type(rule['min_ic_days']) is not int or rule['min_ic_days'] < 1
                or not _finite(rule['min_signed_ic']) or not -1 <= rule['min_signed_ic'] <= 1):
            raise ValueError('FROZEN_ADAPTATION_RULE_INVALID')
    return rule


def validate_factor_model(model):
    _verify(model, 'model_sha256')
    if (model.get('kind') != 'FROZEN_FACTOR_MODEL' or model.get('version') != VERSION
            or model.get('training_window') != {'start': TRAIN_START, 'end': TRAIN_END}
            or model.get('style') not in STYLE_PRIORS or not model.get('weights')
            or set(model['weights']) != set(model.get('directions', {}))
            or set(model['weights']) != set(model.get('units', {}))
            or any(not _finite(value) or value <= 0 for value in model['weights'].values())
            or not math.isclose(sum(model['weights'].values()), 1., abs_tol=1e-12)
            or any(type(value) is not int or value not in (-1, 1) for value in model['directions'].values())
            or type(model.get('label_horizon_days')) is not int or not 1 <= model['label_horizon_days'] <= 60
            or not _refs(model.get('source_refs')) or type(model.get('synthetic')) is not bool
            or model.get('validation_refits_weights') is not False or model.get('requires_execution_backtest') is not True
            or model.get('source_authentication') != 'CALLER_ATTESTATIONS_ONLY'):
        raise ValueError('FROZEN_MODEL_INVALID')
    if 'adaptation' not in model or _adaptation_rule(model['adaptation']) != model['adaptation']:
        raise ValueError('FROZEN_ADAPTATION_RULE_INVALID')
    _model_bases(model)
    return deepcopy(model)


def score_frozen_model(observations, frozen_model, as_of, *, matured_lifecycle=None):
    """Run frozen rank weights; optional gate consumes only prior matured IC.

    A gated score call covers one signal date. Supplying a lifecycle result
    calculated after that date is rejected rather than applied retrospectively.
    Missing active factors yield score=None (never zero/implicit imputation).
    """
    model = validate_factor_model(frozen_model)
    validate_input_bases(observations, frozen_model=model)
    cutoff = _stamp(as_of)
    rows = observations['observations'] if isinstance(observations, dict) else observations
    rows = [row for row in rows if _stamp(row['signal_at']) <= cutoff]
    active = set(model['weights'])
    if model['adaptation']['mode'] != 'static':
        _verify(matured_lifecycle, 'result_sha256')
        dates = {row['signal_date'] for row in rows}
        if (len(dates) != 1 or matured_lifecycle.get('window') != 'validation'
                or matured_lifecycle.get('frozen_model_sha256') != model['model_sha256']
                or _stamp(matured_lifecycle['effective_as_of']) > min(_close(day) for day in dates)):
            raise ValueError('ADAPTATION_REQUIRES_ASOF_MATCHING_MATURED_LABELS')
        rule = model['adaptation']; signal = _close(next(iter(dates)))
        month_number = signal.year * 12 + signal.month - rule['lookback_months'] + 1
        first_month = f'{(month_number - 1) // 12:04d}-{(month_number - 1) % 12 + 1:02d}'
        active = set()
        for name in model['weights']:
            daily = matured_lifecycle['factors'].get(name, {}).get('daily', [])
            values = [item['rank_ic'] * model['directions'][name] for item in daily
                      if item['signal_date'][:7] >= first_month and item['rank_ic'] is not None]
            if len(values) >= rule['min_ic_days'] and mean(values) >= rule['min_signed_ic']:
                active.add(name)
    by_day, scores = defaultdict(list), []
    seen = set()
    for row in rows:
        identity = (row['signal_date'], row['symbol'])
        if identity in seen:
            raise ValueError('DUPLICATE_FACTOR_OBSERVATION')
        seen.add(identity)
        if _stamp(row['signal_at']) != _close(_day(row['signal_date'])):
            raise ValueError('FACTOR_SIGNAL_DATE_OR_TIME_INVALID')
        by_day[row['signal_date']].append(row)
    for day, group in sorted(by_day.items()):
        ranks = {}
        for name in sorted(active):
            available = [(row['symbol'], row['factors'].get(name)) for row in group
                         if _known_feature(row['factors'].get(name), _close(day))]
            if any(feature.get('unit') != model['units'][name] for _, feature in available):
                raise ValueError('FROZEN_FACTOR_UNIT_MISMATCH')
            if len(available) < 2:
                ranks[name] = {}; continue
            raw_ranks = average_ranks([feature['value'] * model['directions'][name] for _, feature in available])
            ranks[name] = {symbol: 2 * (rank - 1) / (len(available) - 1) - 1 for (symbol, _), rank in zip(available, raw_ranks)}
        total = sum(model['weights'][name] for name in active)
        for row in sorted(group, key=lambda value: value['symbol']):
            missing = sorted(name for name in active if row['symbol'] not in ranks[name])
            value = sum(model['weights'][name] * ranks[name][row['symbol']] for name in active) / total if active and not missing else None
            scores.append({'symbol': row['symbol'], 'signal_date': day, 'score': value,
                           'sample': 'WARMUP_WITH_IN_SAMPLE_MODEL' if day < TRAIN_START else 'IN_SAMPLE' if day <= TRAIN_END
                                     else 'VALIDATION' if day <= VALIDATION_END else 'POST_VALIDATION',
                           'status': 'SCORED' if value is not None else 'NO_ACTIVE_FACTORS' if not active else 'MISSING_ACTIVE_FACTORS',
                           'missing_factors': missing})
    return {'kind': 'FROZEN_FACTOR_SCORES', 'model_sha256': model['model_sha256'], 'as_of': cutoff.isoformat(),
            'basis_contract': _model_bases(model),
            'active_factors': sorted(active), 'scores': scores, 'synthetic': model['synthetic'],
            'effective_weights': {name: model['weights'][name] / sum(model['weights'][item] for item in active) for name in sorted(active)},
            'weights_refitted': False, 'orders_enabled': False}


def score_cross_section(frozen_model, observations, as_of, *, matured_lifecycle=None):
    """Convenience adapter for a portfolio callback: only this Shanghai date.

    Earlier/later dates in a supplied panel are never mixed into today's ranks.
    Before today's 15:00 signal close this returns no scores, not yesterday's
    stale scores. A caller explicitly supplies the previous signal date when
    scheduling next-open fills. Training-date outputs are marked IN_SAMPLE.
    """
    cutoff = _stamp(as_of)
    bases = validate_input_bases(observations, frozen_model=frozen_model)
    rows = observations['observations'] if isinstance(observations, dict) else observations
    current = [row for row in rows if row['signal_date'] == cutoff.date().isoformat()
               and _stamp(row['signal_at']) <= cutoff]
    return score_frozen_model({'observations': current, **bases}, frozen_model, as_of,
                               matured_lifecycle=matured_lifecycle)


def synthetic_example():
    """Runnable integration fixture, explicitly unusable as real goal evidence."""
    calendar, day = [], date(2024, 6, 1)
    while day <= date(2026, 3, 31):
        if day.weekday() < 5:
            calendar.append(day.isoformat())
        day += timedelta(days=1)
    series, evidence = {}, {}
    for index in range(4):
        symbol, level = f'SYNTHETIC_{index}', 100.
        evidence[symbol] = {'basis': 'CAUSAL_TOTAL_RETURN', 'causal_audit_passed': True,
                            'source_refs': ['synthetic:deterministic-fixture'], 'synthetic': True}
        rows = []
        for step, day in enumerate(calendar):
            level *= 1 + .0002 + .00015 * index + .0001 * math.sin(step / (3 + index))
            rows.append({'date': day, 'total_return_index': level, 'amount': 1_000_000 * (index + 1),
                         'available_at': _close(day).isoformat(), 'source_refs': ['synthetic:deterministic-fixture']})
        series[symbol] = rows
    as_of = '2026-03-31T23:59:59+08:00'
    features = compute_features(series, calendar, as_of, price_evidence=evidence)
    labels = build_forward_labels(series, calendar, as_of, price_evidence=evidence)
    trained = evaluate_factor_lifecycle(features, labels, as_of)
    model = freeze_factor_model(trained, 'balanced')
    validation = evaluate_factor_lifecycle(features, labels, as_of, window='validation', frozen_model=model)
    scores = score_frozen_model(features, model, as_of)
    return {'synthetic': True, 'usable_as_real_goal_evidence': False, 'training': trained,
            'model': model, 'validation': validation, 'scores': scores}
