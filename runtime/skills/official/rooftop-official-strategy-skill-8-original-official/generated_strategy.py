import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """财报基本面·主业现金流稳健质量代理 + 估值透支上限剪枝 + 支撑回踩纪律权重算子 (严格因果 <= t)."""
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.38, max(0.15, p.get("single_sector_cap", 0.34))))
    stop_loss_pct = float(min(0.20, max(0.04, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 1) 稳健复利趋势质量代理: 考夫曼路径效率 × 低回撤稳定性 (剔除纯题材暴涨暴跌噪声)
    net_move_30 = (close_df - close_df.shift(30)).abs()
    path_30 = close_df.diff(1).abs().rolling(30, min_periods=6).sum()
    steadiness = (net_move_30 / (path_30 + eps)).clip(0.05, 1.0).fillna(0.35)
    realized_vol = ret_1d.rolling(25, min_periods=5).std().clip(lower=0.004).fillna(0.015)

    # 2) 隐含透支年限剪枝: 当短期偏离60日均线 > 18% 且成交额拥挤过热时主动兑现降权
    stretch_60 = (close_df - ma_60) / (ma_60 + eps)
    vol_crowd = (vol_df.rolling(5, min_periods=2).mean() / (vol_df.rolling(25, min_periods=5).mean() + eps)).clip(0.3, 4.0)
    overdraft_trim = pd.DataFrame(
        np.where((stretch_60 > 0.18) & (vol_crowd > 1.45), 0.38, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) 中期均线多头排列与支撑回踩加分 + 逻辑证伪硬止损
    value_pullback = np.exp(-((stretch_60 - 0.03) ** 2) / (2.0 * (0.09 ** 2)))
    trend_health = ((ma_20 >= 0.99 * ma_60).astype(float) * 0.55 + 0.45)

    roll_peak = close_df.rolling(25, min_periods=3).max()
    dd = (roll_peak - close_df) / (roll_peak + eps)
    stop_gate = pd.DataFrame(
        np.where((dd >= stop_loss_pct) & (close_df < 0.98 * ma_60), 0.15, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = ((steadiness / (realized_vol + 0.005)) * value_pullback * trend_health * overdraft_trim * stop_gate).clip(lower=0.0)
    raw_w = raw_w.fillna(0.0)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(max_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
