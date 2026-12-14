"""Metadata descriptor for the AKQuant 5/20-day dual moving average strategy option.

Execution is delegated to the Data Backend remote backtest sandbox (`/v1/backtest/sandbox/run`).
"""

METHOD = 'akquant_ma_5_20'
SOURCE = {
    'name': 'AKQuant A股5/20日双均线示例（远端沙箱适配）',
    'commit': 'e4da08fdaae822eb8c652726f1baa7779fa3d31a',
    'url': 'https://github.com/akfamily/akquant/blob/e4da08fdaae822eb8c652726f1baa7779fa3d31a/examples/strategies/01_stock_dual_moving_average.py',
    'license': 'MIT',
    'short_window': 5,
    'long_window': 20,
    'upstream_target_weight': .95,
    'changes': [
        '仅保留元数据描述，核心撮合与信号计算已迁移至数据后端远端回测沙箱',
        '原价下一交易日成交、平台专属风控及日期适用费用',
        '目标仓位不超过95%，同时受本次风控上限约束；持有中不每日重调数量',
        '不计分红拆分；未复现上游前复权、2022—2023区间及旧税率收益',
    ],
}
