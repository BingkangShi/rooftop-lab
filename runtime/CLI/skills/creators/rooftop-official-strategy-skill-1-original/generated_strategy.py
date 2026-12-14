import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式1：宏观跨资产 · 多周期风险调整动量 + 量能突破确认 + 120日截面离散度情景记忆调权 (original 稳健基线参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.90))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.33))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    rvol_m = ret_1d.rolling(20, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    rvol_s = ret_1d.rolling(60, min_periods=8).std().clip(lower=0.004).fillna(0.015)

    # 1) 多周期夏普式趋势动量评分 (10d / 20d / 60d)
    s_fast = close_df.pct_change(10).fillna(0.0) / (rvol_m * np.sqrt(10.0) + eps)
    s_mid = close_df.pct_change(20).fillna(0.0) / (rvol_m * np.sqrt(20.0) + eps)
    s_slow = close_df.pct_change(60).fillna(0.0) / (rvol_s * np.sqrt(60.0) + eps)
    accel_term = (s_fast - s_mid).clip(lower=0.0, upper=1.8) * 0.00
    trend_sharpe = (0.34 * s_fast + 0.41 * s_mid + 0.25 * s_slow + accel_term).clip(lower=-2.0, upper=3.5)

    # 2) 量能突破确认与抛物线过热锁利门控
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_25 = vol_df.rolling(25, min_periods=5).mean()
    vol_confirm = (0.75 + 0.35 * (vol_5 / (vol_25 + eps)).clip(0.4, 2.2)).clip(0.75, 1.50)

    ma_slow = close_df.rolling(60, min_periods=8).mean()
    stretch = (close_df - ma_slow) / (ma_slow + eps)
    parabolic_trim = pd.DataFrame(
        np.where(stretch > 0.240, 0.48, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_local = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_local >= stop_loss_pct) & (close_df < 0.985 * ma_slow), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) 120日情景记忆：当截面20日收益离散度高于120日滚动中位数时高幂次集中龙头，低离散震荡期降仓平铺
    ret_20 = close_df.pct_change(20).fillna(0.0)
    cs_disp = ret_20.std(axis=1).fillna(0.0)
    disp_med_120 = cs_disp.rolling(120, min_periods=15).median().fillna(cs_disp)
    high_disp_flag = (cs_disp >= disp_med_120).astype(float)

    cs_med = trend_sharpe.median(axis=1)
    pos_edge = trend_sharpe.sub(cs_med * 0.35, axis=0).clip(lower=0.0) + 0.02 * (close_df >= ma_slow).astype(float)
    hi_conv = (pos_edge ** 1.80) / (rvol_m + 0.004)
    lo_conv = (pos_edge ** 1.10) / (rvol_s + 0.005)
    episodic_w = hi_conv.mul(high_disp_flag, axis=0) + lo_conv.mul(1.0 - high_disp_flag, axis=0)
    raw_w = (episodic_w * vol_confirm * parabolic_trim * stop_gate).clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_slow).mean(axis=1).fillna(0.5)
    regime_gross = np.where(high_disp_flag > 0.5, 0.86 + 0.14 * breadth, 0.64 + 0.20 * breadth)
    target_gross = pd.Series(regime_gross, index=close_df.index).clip(0.35, 1.0) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
