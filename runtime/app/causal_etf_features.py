"""Forward-only gross total-return features from reviewed raw ETF closes.

This is a technical signal index, not spendable cash, account performance or
proof of original publication vintages. No future split/dividend changes an
earlier index value. Evidence authentication remains the caller's bundle gate.
"""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from datetime import date
import math

from .etf_corporate_ledger import validate_actions, CorporateActionError

VERSION = 'causal-etf-gross-index-1'
BASIS = 'CAUSAL_GROSS_TOTAL_RETURN_INDEX'
NOTE = ('技术特征为按除权日向前累计的税前总回报指数；分红按除息日收盘再投资作指数约定，'
        '不表示账户已到账、可买入现金或实际收益。未来行动不重写过去特征；'
        '历史价格与公告现时核验仍不等于逐日原始发布vintage。')


def _positive(value):
    try:
        number = Decimal(str(value)) if not isinstance(value, bool) else Decimal('NaN')
        if not number.is_finite() or number <= 0:
            raise ValueError
        return Fraction(number)
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        raise CorporateActionError('causal feature needs a finite positive raw close') from None


def forward_features(symbol, calendar, raw_rows, reviewed_events):
    """I[t]=I[t-1]*(C[t]*R[t]+D[t])/C[t-1], one action per ex-day.

    D is cash per pre-event share; R is shares after/before. The existing action
    schema rejects simultaneous actions whose unit/order conventions would be
    ambiguous. Ex-date at the first sample is the baseline, not a return across
    an unobserved previous session. Payment timing stays in the separate ledger.
    """
    try:
        if not calendar or list(calendar) != sorted(set(calendar)):
            raise ValueError
        if any(date.fromisoformat(day).isoformat() != day for day in calendar):
            raise ValueError
    except (TypeError, ValueError):
        raise CorporateActionError('causal feature calendar must contain sorted, unique, nonempty ISO dates') from None
    actions = validate_actions(reviewed_events)
    days, events = set(calendar), {}
    for event in actions:
        if event['symbol'] != symbol or not calendar[0] <= event['ex_date'] <= calendar[-1]:
            continue
        if event['ex_date'] not in days:
            raise CorporateActionError('action ex-date missing from causal feature calendar; do not fill or skip it')
        events[event['ex_date']] = event
    result, applied, previous, index = {}, [], None, None
    for day in calendar:
        if day not in raw_rows:
            raise CorporateActionError('raw close missing from causal feature calendar; do not forward-fill')
        if not isinstance(raw_rows[day], dict):
            raise CorporateActionError('causal feature raw row must be an object')
        current = _positive(raw_rows[day].get('close'))
        event = events.get(day)
        if previous is None:
            index = current
        else:
            numerator = current
            if event:
                if event['kind'] == 'SPLIT':
                    numerator *= Fraction(event['ratio_numerator'], event['ratio_denominator'])
                else:
                    cash = _positive(event['cash_per_share_gross'])
                    if cash >= previous:
                        raise CorporateActionError('cash dividend is not below prior raw close; require further review')
                    numerator += cash
                applied.append({'event_id': event['id'], 'ex_date': day, 'kind': event['kind']})
            index *= numerator / previous
        try:
            numeric = float(index)
        except OverflowError:
            raise CorporateActionError('causal feature index overflow') from None
        if not math.isfinite(numeric) or numeric <= 0:
            raise CorporateActionError('causal feature index overflow or underflow')
        result[day] = {'close': numeric}
        previous = current
    return result, {'version': VERSION, 'basis': BASIS, 'symbol': symbol,
                    'start': calendar[0], 'end': calendar[-1], 'rows': len(calendar),
                    'anchor': 'FIRST_OBSERVED_RAW_CLOSE', 'applied_actions': applied,
                    'boundary_action': events.get(calendar[0], {}).get('id'),
                    'future_action_restatement': False, 'point_in_time_vintage_verified': False,
                    'note': NOTE}
