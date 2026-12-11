"""Narrow, user-approved settlement override; never enables market-wide T+0."""

T0_SYMBOL = '511260'


def simulation_days(symbol, rule):
    return 0 if (symbol == T0_SYMBOL and rule.get('market') == 'CN'
                 and rule.get('asset_type') == 'ETF'
                 and rule.get('exchange_trade_n') == 0) else 1


def lot_sellable(symbol, rule, lot, day):
    bought = lot['date']
    return (bought < day or (bought == day and simulation_days(symbol, rule) == 0)) and lot.get('available_date', day) <= day


DESCRIPTION = '仅511260在当日来源规则为T+0时允许日内卖出；其他标的保持平台T+1，场外另等确认'
