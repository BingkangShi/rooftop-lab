"""Offline exchange sessions shared by the scheduler, workers and overview."""
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import re
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo('Asia/Shanghai')
CALENDARS = {'CN': 'SSE', 'HK': 'HKEX', 'US': 'NYSE', 'US_BOND': 'SIFMA_US'}
NAMES = {'CN': 'A股', 'HK': '港股', 'US': '美股', 'CN_BOND': '中国国债',
         'US_BOND': '美国国债', 'CRYPTO': '数字资产'}
# Official annual schedules supplement omissions in the installed calendar package.
# 2026 SSE: https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml
# 2027 SSE/SZSE/BJSE: State Council General Office 2027 Statutory Holiday Schedule
# NYSE: https://www.nyse.com/trade/hours-calendars
# HKEX: Official 2026 & 2027 HKEX Trading & Half-Day Calendars
CN_STATUTORY_HOLIDAYS = {
    2027: {
        # 元旦 (2027-01-01 Fri ~ 01-03 Sun; opens Mon 01-04)
        '2027-01-01',
        # 春节 (2027-02-05 Fri 除夕 ~ 02-13 Sat; 01-31/02-14 Sun weekend closed; opens Mon 02-15)
        '2027-02-05', '2027-02-08', '2027-02-09', '2027-02-10', '2027-02-11', '2027-02-12',
        # 清明 (2027-04-03 Sat ~ 04-05 Mon; opens Tue 04-06)
        '2027-04-05',
        # 劳动节 (2027-05-01 Sat ~ 05-05 Wed; 05-08 Sat weekend closed; opens Thu 05-06)
        '2027-05-03', '2027-05-04', '2027-05-05',
        # 端午 (2027-06-09 Wed; opens Thu 06-10)
        '2027-06-09',
        # 中秋 (2027-09-15 Wed; opens Thu 09-16)
        '2027-09-15',
        # 国庆 (2027-10-01 Fri ~ 10-07 Thu; 09-26/10-09 weekend closed; opens Fri 10-08)
        '2027-10-01', '2027-10-04', '2027-10-05', '2027-10-06', '2027-10-07',
    },
}
HK_STATUTORY_HOLIDAYS = {
    2027: {
        '2027-01-01', '2027-02-08', '2027-02-09', '2027-03-26', '2027-03-29',
        '2027-04-05', '2027-05-13', '2027-06-09', '2027-07-01', '2027-09-16',
        '2027-10-01', '2027-10-08', '2027-12-27',
    },
}
US_STATUTORY_HOLIDAYS = {
    2027: {
        '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31',
        '2027-06-18', '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24',
    },
}
HK_HALF_DAYS = {
    '2026-02-16', '2026-12-24', '2026-12-31',
    '2027-02-05', '2027-12-24', '2027-12-31',
}
US_HALF_DAYS = {
    '2026-11-27', '2026-12-24',
    '2027-11-26',
}
# CFETS: Interbank bonds follow adjusted working days, unlike the stock exchanges.
CN_BOND_EXTRA_BY_YEAR = {
    2026: {'2026-01-04', '2026-02-14', '2026-02-28', '2026-05-09', '2026-09-20', '2026-10-10'},
    2027: {'2027-01-31', '2027-02-14', '2027-05-08', '2027-09-26', '2027-10-09'},
}
CN_BOND_EXTRA = CN_BOND_EXTRA_BY_YEAR[2026] | CN_BOND_EXTRA_BY_YEAR[2027]
MAX_CONFIGURED_YEAR = 2027


def now():
    return datetime.now(timezone.utc)


def market_for(symbol, asset_type=None):
    symbol = str(symbol).upper()
    if symbol.startswith('CRYPTO.') or asset_type == 'CRYPTO': return 'CRYPTO'
    if symbol.startswith('CNGB.'): return 'CN_BOND'
    if symbol.startswith('USGB.'): return 'US_BOND'
    if symbol.startswith(('HKI.', 'HK.', 'HKEX.')) or symbol.endswith('.HK'): return 'HK'
    if symbol.startswith(('USI.', 'US.', 'NYSE.', 'NASDAQ.')) or symbol.endswith('.US'): return 'US'
    if asset_type in ('FUND', 'FUTURE', 'SENTIMENT'): return None
    if symbol.startswith(('SHSE.', 'SZSE.', 'BJSE.', 'THS.')) or re.fullmatch(r'\d{6}(?:\.(?:SH|SZ))?', symbol):
        return 'CN'
    return None


def _build_static_year_sessions(market, year):
    """Build deterministic exchange sessions from official statutory holiday tables."""
    if market in ('CN', 'CN_BOND') and year not in CN_STATUTORY_HOLIDAYS:
        raise ValueError('中国交易所尚未提供该年度休市表')
    if market == 'HK' and year not in HK_STATUTORY_HOLIDAYS:
        raise ValueError('缺少该年度港股休市与半日市表')
    if market in ('US', 'US_BOND') and year not in US_STATUTORY_HOLIDAYS:
        raise ValueError('缺少该年度美股休市表')

    holidays = (
        CN_STATUTORY_HOLIDAYS[year] if market in ('CN', 'CN_BOND')
        else HK_STATUTORY_HOLIDAYS[year] if market == 'HK'
        else US_STATUTORY_HOLIDAYS[year]
    )
    zone = ZoneInfo('America/New_York') if market in ('US', 'US_BOND') else SHANGHAI
    result = {}
    cur = date(year, 1, 1)
    end = date(year, 12, 31)
    extra_bond = CN_BOND_EXTRA_BY_YEAR.get(year, set()) if market == 'CN_BOND' else set()

    while cur <= end:
        day = cur.isoformat()
        is_open = (cur.weekday() < 5 and day not in holidays) or (day in extra_bond)
        if is_open:
            if market == 'CN':
                result[day] = (
                    (datetime.combine(cur, time(9, 30), zone), datetime.combine(cur, time(11, 30), zone)),
                    (datetime.combine(cur, time(13, 0), zone), datetime.combine(cur, time(15, 0), zone)),
                )
            elif market == 'CN_BOND':
                result[day] = (
                    (datetime.combine(cur, time(9, 0), zone), datetime.combine(cur, time(12, 0), zone)),
                    (datetime.combine(cur, time(13, 30), zone), datetime.combine(cur, time(20, 0), zone)),
                )
            elif market == 'HK':
                if day in HK_HALF_DAYS:
                    result[day] = (
                        (datetime.combine(cur, time(9, 30), zone), datetime.combine(cur, time(12, 0), zone)),
                    )
                else:
                    result[day] = (
                        (datetime.combine(cur, time(9, 30), zone), datetime.combine(cur, time(12, 0), zone)),
                        (datetime.combine(cur, time(13, 0), zone), datetime.combine(cur, time(16, 0), zone)),
                    )
            else:  # US / US_BOND
                close_hour = 13 if day in US_HALF_DAYS else 16
                result[day] = (
                    (datetime.combine(cur, time(9, 30), zone), datetime.combine(cur, time(close_hour, 0), zone)),
                )
        cur += timedelta(days=1)
    return result


@lru_cache(maxsize=64)
def sessions(market, year):
    """One offline calendar expansion per market/year, never one HTTP per tick."""
    if year in CN_STATUTORY_HOLIDAYS and market in ('CN', 'CN_BOND'):
        return _build_static_year_sessions(market, year)
    if year in HK_STATUTORY_HOLIDAYS and market == 'HK':
        return _build_static_year_sessions(market, year)
    if year in US_STATUTORY_HOLIDAYS and market in ('US', 'US_BOND'):
        return _build_static_year_sessions(market, year)

    import pandas_market_calendars as mcal
    import pandas as pd
    calendar = mcal.get_calendar('SSE' if market == 'CN_BOND' else CALENDARS[market])
    if market in ('CN', 'CN_BOND') and year > max(d.year for d in calendar.adhoc_holidays):
        raise ValueError('中国交易所尚未提供该年度休市表')
    if market == 'CN_BOND' and year not in CN_BOND_EXTRA_BY_YEAR:
        raise ValueError('缺少该年度银行间债券调休表')
    if market == 'HK' and year > MAX_CONFIGURED_YEAR:
        raise ValueError('缺少该年度港股半日市表')
    schedule = calendar.schedule(f'{year}-01-01', f'{year}-12-31')
    result = {}
    for index, row in schedule.iterrows():
        day = str(index.date())
        if market == 'CN_BOND':
            continue
        opening, closing = row.market_open.to_pydatetime(), row.market_close.to_pydatetime()
        if market == 'HK' and day in HK_HALF_DAYS:
            result[day] = ((opening, datetime.combine(index.date(), time(12), SHANGHAI)),)
        elif 'break_start' in row and not pd.isna(row.break_start):
            result[day] = ((opening, row.break_start.to_pydatetime()),
                           (row.break_end.to_pydatetime(), closing))
        else:
            result[day] = ((opening, closing),)
    if market == 'CN_BOND':
        for day in set(str(i.date()) for i in schedule.index) | CN_BOND_EXTRA_BY_YEAR.get(year, set()):
            d = date.fromisoformat(day)
            result[day] = tuple((datetime.combine(d, time(*a), SHANGHAI),
                                 datetime.combine(d, time(*b), SHANGHAI))
                                for a, b in [((9, 0), (12, 0)), ((13, 30), (20, 0))])
    return result


def is_trading_day(market, local_date) -> tuple[bool, str]:
    """Fail-closed trading day check: returns `(is_open_day, reason)`."""
    if market == 'CRYPTO':
        return True, 'CRYPTO_24X7'
    if isinstance(local_date, datetime):
        d = local_date.date()
    elif isinstance(local_date, str):
        d = date.fromisoformat(local_date[:10])
    else:
        d = local_date
    if d.weekday() >= 5 and market != 'CN_BOND':
        return False, 'WEEKEND'
    day_iso = d.isoformat()
    try:
        annual = sessions(market, d.year)
        if day_iso in annual:
            return True, 'TRADING_DAY'
        return False, 'STATUTORY_HOLIDAY'
    except Exception:
        # Fail-closed when annual holiday calendar is unavailable (prevents false holiday alerts)
        return False, 'CALENDAR_UNAVAILABLE'


def market_state(market, instant=None, kind='quotes'):
    instant = instant or now()
    if instant.tzinfo is None: raise ValueError('Session time requires a timezone')
    base = {'market': market, 'name': NAMES.get(market, '未配置交易时段'), 'poll': False,
            'status': 'CLOSED', 'label': '休市', 'next_open': None}
    if market == 'CRYPTO':
        return dict(base, poll=True, status='OPEN', label='24小时交易')
    if market not in NAMES:
        return dict(base, status='UNSUPPORTED', label='无实时交易时段')
    zone = ZoneInfo('America/New_York') if market in ('US', 'US_BOND') else SHANGHAI
    local = instant.astimezone(zone)
    try:
        annual = sessions(market, local.year)
    except Exception:
        return dict(base, status='CALENDAR_UNAVAILABLE', label='交易日历需更新')
    intervals = list(annual.get(str(local.date()), ()))
    # Include exchange auctions for snapshots, never manufacture auction minute bars.
    if intervals and kind == 'quotes':
        if market == 'CN':
            intervals.insert(0, (datetime.combine(local.date(), time(9, 15), zone),
                                 datetime.combine(local.date(), time(9, 25), zone)))
        if market == 'HK':
            intervals[0] = (datetime.combine(local.date(), time(9), zone), intervals[0][1])
            intervals[-1] = (intervals[-1][0], intervals[-1][1] + timedelta(minutes=10))
    for opening, closing in intervals:
        if opening <= instant < closing:
            auction = market == 'CN' and local.time() < time(9, 30) or market == 'HK' and (
                local.time() < time(9, 30) or instant >= closing - timedelta(minutes=10) and closing == intervals[-1][1])
            return dict(base, poll=True, status='OPEN', label='集合竞价' if auction and kind == 'quotes' else '交易中',
                        closes_at=closing.astimezone(SHANGHAI).isoformat())
    upcoming = [a for a, _ in intervals if a > instant]
    if upcoming:
        base.update(status='BREAK' if instant > intervals[0][0] else 'CLOSED',
                    label='午休' if instant >= datetime.combine(local.date(), time(11, 30), zone) else '未开盘')
        base['next_open'] = min(upcoming).astimezone(SHANGHAI).isoformat()
    else:
        for day, spans in sorted(annual.items()):
            if day > str(local.date()):
                opening = spans[0][0]
                if kind == 'quotes' and market in ('CN', 'HK'):
                    opening = datetime.combine(date.fromisoformat(day), time(9, 15) if market == 'CN' else time(9), zone)
                base['next_open'] = opening.astimezone(SHANGHAI).isoformat()
                break
    return base


def state_for(symbol, asset_type=None, instant=None, kind='quotes'):
    return market_state(market_for(symbol, asset_type), instant, kind)


def quote_state(symbol, observed_at, asset_type=None, instant=None):
    instant = instant or now()
    result = state_for(symbol, asset_type, instant)
    if result['poll']:
        try:
            stamp = datetime.fromisoformat(str(observed_at).replace('Z', '+00:00'))
            if stamp.tzinfo is None: stamp = stamp.replace(tzinfo=SHANGHAI)
            age = max(0, int((instant - stamp).total_seconds()))
            result['quote_age_seconds'] = age
            # Treasury indicative OTC yields hold steady between dealer quote revisions (up to 8h intra-session).
            if age > (28800 if result['market'] in ('CN_BOND', 'US_BOND') else 120):
                result['label'] += ' · 行情未更新'
        except (ValueError, TypeError):
            result['label'] += ' · 待行情'
    return result
