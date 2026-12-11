import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """宏观跨资产宏观全天候 20/40/40 与 60日前高盈亏比门控 + MA60 底仓韧性组合权重算子 (严格因果 <= t)."""
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.40, max(0.15, p.get("single_sector_cap", 0.38))))
    stop_loss_pct = float(min(0.20, max(0.03, p.get("stop_loss_pct", 0.065))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_60 = high_df.rolling(60, min_periods=10).max()
    vol_20 = ret_1d.rolling(20, min_periods=5).std().clip(lower=0.004)

    # 1) D2 & CB-3: 距过去60日密集成交高点压力空间 Upside_Room_Pct
    upside_room = ((high_60 - close_df) / (close_df + eps)).clip(lower=0.0, upper=0.80)
    ret_20 = close_df.pct_change(20).fillna(0.0)

    # 2) M_R03: MA60 托底韧性与顺势强度
    ma60_hold = (close_df >= 0.985 * ma_60).astype(float)
    trend_score = (0.55 * (close_df / (ma_20 + eps) - 1.0) + 0.45 * (ma_20 / (ma_60 + eps) - 1.0)).clip(-0.25, 0.30)

    # 3) M_R05 半导体/高Beta风控三板斧: 距60日前高 <= 0.038 且近期涨幅过高时锁利减半
    reward_risk_gate = pd.DataFrame(
        np.where((upside_room <= 0.038) & (ret_20 > 0.05), 0.42, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 4) CB-1 滚动峰值硬止损门控: 从近20日滚动高点回撤超阈值且有效跌破 MA60 时收缩波段敞口仅留极小底仓
    roll_peak_20 = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_peak_20 - close_df) / (roll_peak_20 + eps)
    hard_stop_gate = pd.DataFrame(
        np.where((dd_20 >= stop_loss_pct) & (close_df < 0.985 * ma_60), 0.18, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 逆波动率风险平价底仓 + 顺势景气倾斜 (20/40/40 全天候理念)
    inv_vol = (1.0 / (vol_20 + 0.004)).fillna(0.0)
    alpha_tilt = (1.0 + 3.2 * trend_score + 0.35 * ma60_hold).clip(lower=0.12, upper=2.40)
    raw_w = (inv_vol * alpha_tilt * reward_risk_gate * hard_stop_gate).clip(lower=0.0)
    raw_w = raw_w.fillna(0.0)

    # 截面波动紧缩体制调节总仓位 (M_R01 / M_R02 流动性抽水防御留现)
    mkt_vol_fast = ret_1d.mean(axis=1).rolling(5, min_periods=2).std().fillna(0.01)
    mkt_vol_slow = ret_1d.mean(axis=1).rolling(30, min_periods=6).std().fillna(0.01)
    tightening_scale = (1.0 - 0.25 * ((mkt_vol_fast / (mkt_vol_slow + eps)) - 1.25).clip(0.0, 1.4)).clip(0.45, 1.0)
    target_gross = (tightening_scale * max_gross).clip(lower=0.25, upper=max_gross)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    # 二次守恒保护: 确保任意交易日 sum(weights) <= 1.0
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    weights = weights.mul(scale_down, axis=0).fillna(0.0)
    return weights.clip(lower=0.0, upper=1.0)
