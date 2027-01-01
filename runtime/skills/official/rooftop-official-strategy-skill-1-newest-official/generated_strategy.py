import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式1：宏观跨资产 · 多周期风险调整动量 + 机构温和量能确认 + 120日截面离散度情景记忆调权 + 反量化锯齿防追高v3 (newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.94))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.36))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    # [反量化锯齿防追高v3] 严格因果微观结构反收割核心 (<= t): 影线锯齿惩罚 × 负自相关T0扫损惩罚 × 上影派发惩罚 × 追高脉冲阻尼
    _aq_prev_c = close_df.shift(1).fillna(close_df)
    _aq_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    _aq_body = (close_df - _aq_prev_c).abs()
    _aq_wick_20 = (1.0 - (_aq_body / _aq_rng).clip(0.0, 1.0)).rolling(20, min_periods=5).mean().fillna(0.0)
    _aq_upfade_20 = ((high_df - np.maximum(close_df, _aq_prev_c)).clip(lower=0.0) / _aq_rng).rolling(20, min_periods=5).mean().fillna(0.0)
    _aq_r1 = close_df.pct_change(1).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    _aq_r3 = close_df.pct_change(3).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    _aq_rp = _aq_r1.shift(1).fillna(0.0)
    _aq_mx = _aq_r1.rolling(20, min_periods=6).mean()
    _aq_my = _aq_rp.rolling(20, min_periods=6).mean()
    _aq_cov = (_aq_r1 * _aq_rp).rolling(20, min_periods=6).mean() - _aq_mx * _aq_my
    _aq_vx = (_aq_r1 * _aq_r1).rolling(20, min_periods=6).mean() - _aq_mx * _aq_mx
    _aq_vy = (_aq_rp * _aq_rp).rolling(20, min_periods=6).mean() - _aq_my * _aq_my
    _aq_den = np.sqrt(_aq_vx.clip(lower=0.0) * _aq_vy.clip(lower=0.0))
    _aq_ac1 = (_aq_cov / (_aq_den + 1e-10)).where(_aq_den > 1e-10, 0.0).clip(-1.0, 1.0).fillna(0.0)
    _aq_micro_mult = (
        np.exp(-2.0 * (_aq_wick_20 - 0.52).clip(lower=0.0))
        * np.exp(-2.2 * (-0.05 - _aq_ac1).clip(lower=0.0))
        * np.exp(-1.6 * (_aq_upfade_20 - 0.45).clip(lower=0.0))
    ).clip(lower=0.22, upper=1.0)
    _aq_rvol = _aq_r1.rolling(20, min_periods=5).std().clip(lower=0.008).fillna(0.015)
    _aq_chase_damper = pd.DataFrame(
        np.where((_aq_r1 > 0.0350) | (_aq_r1 > 2.2 * _aq_rvol) | (_aq_r3 > 0.0750), 0.25, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )
    _aq_vol_20 = vol_df.rolling(20, min_periods=4).mean()
    _aq_hot_vol_pen = np.exp(-0.35 * ((vol_df / (_aq_vol_20 + eps)) > 2.60).astype(float).rolling(10, min_periods=2).sum().fillna(0.0))
    _aq_factor = (_aq_micro_mult * _aq_chase_damper * _aq_hot_vol_pen).clip(lower=0.12, upper=1.0)
    _aq_ema_span = 5

    ret_1d = close_df.pct_change(1).fillna(0.0)
    rvol_m = ret_1d.rolling(14, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    rvol_s = ret_1d.rolling(43, min_periods=8).std().clip(lower=0.004).fillna(0.015)

    # 1) 多周期夏普式趋势动量评分 (7d / 14d / 43d)
    s_fast = close_df.pct_change(7).fillna(0.0) / (rvol_m * np.sqrt(7.0) + eps)
    s_mid = close_df.pct_change(14).fillna(0.0) / (rvol_m * np.sqrt(14.0) + eps)
    s_slow = close_df.pct_change(43).fillna(0.0) / (rvol_s * np.sqrt(43.0) + eps)
    accel_term = (s_fast - s_mid).clip(lower=0.0, upper=1.2) * 0.12
    trend_sharpe = (0.28 * s_fast + 0.42 * s_mid + 0.30 * s_slow + accel_term).clip(lower=-2.0, upper=3.5)

    # 2) 机构温和吸筹量能确认 (拒绝追逐 >1.8x 暴量游资脉冲) + 抛物线过热锁利门控
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_25 = vol_df.rolling(25, min_periods=5).mean()
    v_ratio = (vol_5 / (vol_25 + eps)).clip(0.3, 3.5)
    vol_confirm = (1.10 - 0.30 * (v_ratio - 1.55).clip(lower=0.0, upper=1.6)).clip(0.55, 1.10)

    ma_slow = close_df.rolling(43, min_periods=8).mean()
    stretch = (close_df - ma_slow) / (ma_slow + eps)
    parabolic_trim = pd.DataFrame(
        np.where(stretch > 0.200, 0.48, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling(14, min_periods=3).max()
    dd_local = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_local >= stop_loss_pct) & (close_df < 0.985 * ma_slow), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) 120日情景记忆 + 反量化微观乘子 + 5日慢速惯性平滑
    ret_20 = close_df.pct_change(20).fillna(0.0)
    cs_disp = ret_20.std(axis=1).fillna(0.0)
    disp_med_120 = cs_disp.rolling(120, min_periods=15).median().fillna(cs_disp)
    high_disp_flag = (cs_disp >= disp_med_120).astype(float)

    cs_med = trend_sharpe.median(axis=1)
    pos_edge = trend_sharpe.sub(cs_med * 0.35, axis=0).clip(lower=0.0) + 0.02 * (close_df >= ma_slow).astype(float)
    hi_conv = (pos_edge ** 1.65) / (rvol_m + 0.004)
    lo_conv = (pos_edge ** 1.15) / (rvol_s + 0.005)
    episodic_w = hi_conv.mul(high_disp_flag, axis=0) + lo_conv.mul(1.0 - high_disp_flag, axis=0)
    raw_w = (episodic_w * vol_confirm * parabolic_trim * stop_gate * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_slow).mean(axis=1).fillna(0.5)
    regime_gross = np.where(high_disp_flag > 0.5, 0.86 + 0.14 * breadth, 0.64 + 0.20 * breadth)
    target_gross = pd.Series(regime_gross, index=close_df.index).clip(0.35, 1.0) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
