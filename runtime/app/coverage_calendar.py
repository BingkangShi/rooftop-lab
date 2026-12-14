"""Offline market-specific expected observation dates for coverage checks."""
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
from .backtest_inputs import trading_days

# HKEX cancelled the full session; the packaged calendar omits this ad-hoc closure.
# https://www.hkex.com.hk/News/Market-Communications/2024/2409062news?sc_lang=en
HKEX_EXTRA_CLOSURES={'2024-09-06'}


@lru_cache(maxsize=32)
def us_days(calendar,start,end):
    try:import pandas_market_calendars as mcal
    except ImportError:raise ValueError('缺少本地美股交易日历依赖；请安装 requirements-research.txt') from None
    return tuple(mcal.get_calendar(calendar).valid_days(start,end).strftime('%Y-%m-%d'))


def expected(db,item,start,end):
    provider=item.get('provider')
    if item.get('symbol')=='HKI.HSTECH':
        return [d for d in us_days('HKEX',start,end) if d not in HKEX_EXTRA_CLOSURES],'香港证券交易日历（HKEX，含2024-09-06台风全日休市）'
    if item.get('symbol')=='FX.DXY':
        a=date.fromisoformat(start);b=date.fromisoformat(end)
        days=[a+timedelta(days=i) for i in range((b-a).days+1)]
        return [str(d) for d in days if d.weekday()<5],'美元指数工作日日历；节假日停报需另核实，不套用美股休市'
    if item['asset_type']=='CRYPTO':
        a=date.fromisoformat(start);b=date.fromisoformat(end)
        return [str(a+timedelta(days=i)) for i in range((b-a).days+1)],'UTC全天日历'
    if provider in ('yahoo_chart','cnn'):
        return list(us_days('NYSE',start,end)),'美国证券交易日历（NYSE，含临时休市）'
    if provider=='treasury':
        return list(us_days('SIFMA_US',start,end)),'美国债券日历（SIFMA）；用于查找收益率发布缺日'
    return trading_days(db,start,end),('境内证券交易日历；净值/收益率按这些日期检查，申赎开放日另计' if provider in ('fund_nav','chinabond') else '境内证券交易日历')


def closed_end(item,end,instant):
    if instant is None:return end
    if item.get('symbol')=='HKI.HSTECH':
        local=instant.astimezone(ZoneInfo('Asia/Hong_Kong'))
        return min(end,str(local.date() if local.hour>=18 else local.date()-timedelta(days=1)))
    if item['asset_type']=='CRYPTO':return min(end,str(instant.astimezone(timezone.utc).date()-timedelta(days=1)))
    if item.get('provider') in ('yahoo_chart','cnn','treasury'):
        local=instant.astimezone(ZoneInfo('America/New_York'))
        return min(end,str(local.date() if local.hour>=18 else local.date()-timedelta(days=1)))
    return end


def ranges(days):
    result=[]
    for day in sorted(set(days)):
        if result and date.fromisoformat(day)==date.fromisoformat(result[-1]['end'])+timedelta(days=1):
            result[-1]['end']=day;result[-1]['days']+=1
        else:result.append(dict(start=day,end=day,days=1))
    return result
