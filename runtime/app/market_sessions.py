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
# SSE: https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml
# NYSE: https://www.nyse.com/trade/hours-calendars
# HKEX: https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf
HK_HALF_DAYS = {'2026-02-16', '2026-12-24', '2026-12-31'}
# CFETS: https://www.shclearing.cn/xwgg/tzgg/202512/t20251219_1695735.html
# Interbank bonds follow adjusted working days, unlike the stock exchanges.
CN_BOND_EXTRA = {'2026-01-04', '2026-02-14', '2026-02-28', '2026-05-09',
                 '2026-09-20', '2026-10-10'}


def now():
    return datetime.now(timezone.utc)


def market_for(symbol, asset_type=None):
    symbol = str(symbol).upper()
    if symbol.startswith('CRYPTO.') or asset_type == 'CRYPTO': return 'CRYPTO'
    if symbol.startswith('CNGB.'): return 'CN_BOND'
    if symbol.startswith('USGB.'): return 'US_BOND'
    if symbol.startswith(('HKI.', 'HK.', 'HKEX.')): return 'HK'
    if symbol.startswith(('USI.', 'US.', 'NYSE.', 'NASDAQ.')): return 'US'
    if asset_type in ('FUND', 'FUTURE', 'SENTIMENT'): return None
    if symbol.startswith(('SHSE.', 'SZSE.', 'BJSE.', 'THS.')) or re.fullmatch(r'\d{6}(?:\.(?:SH|SZ))?', symbol):
        return 'CN'
    return None


@lru_cache(maxsize=64)
def sessions(market, year):
    """One offline calendar expansion per market/year, never one HTTP per tick."""
    import pandas_market_calendars as mcal
    import pandas as pd
    calendar = mcal.get_calendar('SSE' if market == 'CN_BOND' else CALENDARS[market])
    if market in ('CN', 'CN_BOND') and year > max(d.year for d in calendar.adhoc_holidays):
        raise ValueError('中国交易所尚未提供该年度休市表')
    if market == 'CN_BOND' and year != 2026:
        raise ValueError('缺少该年度银行间债券调休表')
    if market == 'HK' and year > 2026:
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
        for day in set(str(i.date()) for i in schedule.index) | CN_BOND_EXTRA:
            d = date.fromisoformat(day)
            result[day] = tuple((datetime.combine(d, time(*a), SHANGHAI),
                                 datetime.combine(d, time(*b), SHANGHAI))
                                for a, b in [((9, 0), (12, 0)), ((13, 30), (20, 0))])
    return result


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
