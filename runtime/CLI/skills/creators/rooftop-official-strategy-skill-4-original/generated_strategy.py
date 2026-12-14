import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式4：宏观跨资产 · 反事实诱多陷阱削减 + 左尾压力体制主动避险资产轮动 (original 稳健基线参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.89))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.33))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_60 = high_df.rolling(60, min_periods=10).max()
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.0025).fillna(0.015)

    # 1) 历史错题反事实诱多拦截：逼近60日高点3%以内 + 缩量(<0.78*Vol20) + 收盘位于日内振幅下40% -> 0.15x重度削减
    close_loc = (close_df - low_df).clip(lower=0.0) / ((high_df - low_df).clip(lower=close_df * 1e-4 + eps))
    bull_trap = (
        (close_df >= 0.97 * high_60)
        & (vol_5 < 0.78 * vol_20)
        & (close_loc < 0.40)
    )
    trap_haircut = pd.DataFrame(
        np.where(bull_trap, 0.15, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 2) 平静/多头期稳健动量袖套
    ret_m = close_df.pct_change(20).fillna(0.0)
    calm_mom = ((ret_m / (rvol_30 + 0.004)).clip(lower=0.0) * (close_df >= 0.985 * ma_60).astype(float))
    calm_sleeve = (calm_mom ** 1.65) * trap_haircut * stop_gate
    calm_norm = calm_sleeve.div(calm_sleeve.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 3) 左尾压力检测与主动避险袖套 (低波前30%分位 + 近20日抗跌 ret_20 >= -0.012，天然锁定黄金/国债/低波防御龙头)
    ret_20 = close_df.pct_change(20).fillna(0.0)
    vol_pct_rank = rvol_30.rank(axis=1, pct=True)
    haven_eligible = ((vol_pct_rank <= 0.34) & (ret_20 >= -0.015)).astype(float)
    no_haven = (haven_eligible.sum(axis=1) < 0.5).astype(float)
    haven_mask = haven_eligible + ((vol_pct_rank <= 0.40).astype(float)).mul(no_haven, axis=0)
    haven_score = haven_mask * ((1.0 / (rvol_30 + 0.002)) ** 1.35) * (1.0 + ret_20.clip(-0.02, 0.15))
    haven_norm = haven_score.div(haven_score.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    mkt_1d = ret_1d.mean(axis=1)
    mkt_5d = mkt_1d.rolling(5, min_periods=2).sum().fillna(0.0)
    mkt_vf = mkt_1d.rolling(5, min_periods=2).std().fillna(0.01)
    mkt_vs = mkt_1d.rolling(30, min_periods=6).std().fillna(0.01)
    tail_stress = ((mkt_5d < -0.022) | ((mkt_vf / (mkt_vs + eps)) > 1.30)).astype(float)
    stress_weight = (0.18 + (0.74 - 0.18) * tail_stress).clip(0.15, 0.90)

    blended = calm_norm.mul(1.0 - stress_weight, axis=0) + haven_norm.mul(stress_weight, axis=0)
    target_gross = pd.Series(np.where(tail_stress > 0.5, 0.78 * max_gross, max_gross), index=close_df.index)

    row_sum = blended.sum(axis=1)
    norm_w = blended.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
