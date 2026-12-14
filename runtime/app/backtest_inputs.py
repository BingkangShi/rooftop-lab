"""Offline input contracts shared by the configurable simulation modes."""
import math


def select_series(groups, *, start=None, end=None, warmup=0, calendar=None):
    """Use one whole provider, preferring complete windows then the primary feed.

    Longer unrelated history must not outrank a complete EMQuant window. Never
    splice providers with different adjustment anchors or volume units.
    """
    def rank(item):
        source, rows = item
        dates = sorted(r.get('date', r.get('trade_date')) for r in rows)
        before = [d for d in dates if start and d < start]
        evaluation = [d for d in dates if (not start or d >= start) and (not end or d <= end)]
        if start:
            complete = len(before) >= warmup and len(evaluation) >= 2
            if calendar is not None and complete:
                actual = before[-warmup:] + evaluation
                expected = [d for d in calendar if actual[0] <= d <= end]
                complete = actual == expected
        else:
            complete = True
        return complete, max(dates), source == 'emquant', len(dates), source
    return max(groups.items(), key=rank)


def trading_days(db, start, end):
    """Require a known local calendar; absence is not evidence of a holiday."""
    try:
        bounds = db.execute("SELECT MIN(trade_date),MAX(trade_date) FROM trading_calendar WHERE market='CN'").fetchone()
        if not bounds or not bounds[0] or bounds[0] > start or bounds[1] < end:
            raise ValueError('本地交易日历未覆盖所选区间；请在管理页更新交易日历')
        days = [r[0] for r in db.execute("SELECT trade_date FROM trading_calendar WHERE market='CN' AND is_open=1 AND trade_date BETWEEN ? AND ? ORDER BY trade_date", (start, end))]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('缺少本地交易日历；不能将所有标的共同缺失日当成休市') from exc
    if not days:
        raise ValueError('所选区间没有已登记的交易日')
    return days


def check_calendar(db, calendar, end):
    expected = trading_days(db, calendar[0], end)
    if calendar != expected:
        missing = sorted(set(expected) - set(calendar))
        extra = sorted(set(calendar) - set(expected))
        detail = ('缺少交易日 ' + ', '.join(missing[:8])) if missing else ('多出非交易日 ' + ', '.join(extra[:8]))
        raise ValueError('行情与本地交易日历不一致：' + detail + '；请更新日线或缩短区间，不会自动缩短回测')


def validate_rows(symbol, rows, *, allow_missing_amount=False):
    """Reject bad warmup as well as bad evaluation bars before calculating factors."""
    for r in rows:
        try:
            prices = [float(r[k]) for k in ('open','high','low','close')]
            volume = float(r['volume'])
            amount = r.get('amount')
            quantities = [volume] + ([] if amount is None and allow_missing_amount else [float(amount)])
            valid = (all(math.isfinite(v) for v in prices + quantities)
                     and min(prices) > 0 and min(quantities) >= 0
                     and prices[2] <= min(prices[0], prices[3]) <= max(prices[0], prices[3]) <= prices[1])
        except (TypeError, ValueError, KeyError):
            valid = False
        if not valid:
            raise ValueError(f"{symbol} {r.get('date', r.get('trade_date'))} 行情值非法或缺失；预热及评价区间都不能使用无效OHLC/量额")
