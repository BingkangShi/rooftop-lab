"""Minute-bar workflow mode metadata constants (execution offloaded to Data Backend sandbox)."""

VERSION = 'workflow-minute-account-2'
WARNINGS = [
    '分钟模式使用日线策略/因子；日收盘信号从下一交易日第一根分钟线尝试成交，风控每根分钟线收盘检查。',
    '风控指令从下一根分钟线开盘尝试执行；不利用同一根线的最高/最低价猜测先后顺序。',
    '成交容量上限为该根分钟线实际成交量的5%；这是整根线成交容量近似，不代表开盘有这些挂单或能排队成交。',
    '支持境内普通股票/ETF的东财原生分钟线；仅511260按来源T+0规则允许日内卖出，其余平台T+1；不插值造分钟行情。',
    '分红及拆分按已核对条款逐日记账；期末未成交退出指令保留，未强制平仓。',
]
