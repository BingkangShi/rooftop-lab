"""Price/NAV-only workflow metadata constants (execution offloaded to Data Backend sandbox)."""

VERSION = 'cash-and-nav-research-2'
NAV_DEFAULTS = dict(
    subscription_rate=.005,
    redemption_rate=.001,
    short_redemption_rate=.015,
    short_holding_days=7,
    confirmation_days=1,
    redemption_payment_days=3,
    publication_lag_days=0,
)
WARNINGS = [
    '价格/净值研究模拟，不计分红与份额变动，不是真实总回报；不影响已有严格分红账本模式。',
    '场内品种按历史原价及交易规则模拟；仅511260在来源规则为T+0时允许日内卖出，其他标的仍为平台T+1。',
    '场外基金无分钟成交或盘口：信号按公布延迟假设，申请按下一开放日净值，确认和赎回到账另行等待。',
    '场外费用、净值公布延迟、确认/到账天数是可修改的研究假设，非基金公司历史业务状态认证；暂停申赎和大额限制未还原。',
    '日净值已含基金运营费用，不另扣管理/托管费；申购与按持有天数计算的赎回费另计。',
    '场外份额向下保留两位小数，舍入差额计入模拟成本；未还原渠道优惠、金额阶梯费率或历史申赎限制。',
]
