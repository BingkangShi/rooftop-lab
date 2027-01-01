import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式6：财报基本面 · 估值透支上限剪枝与长期结构上升趋势缩量回踩低吸 + 反量化锯齿防追高v3 (newest 敏捷演进参数, 透支线=0.175, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.35))))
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
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    std_20 = close_df.rolling(20, min_periods=4).std().fillna(close_df * 0.02)
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()
    ret_long = close_df.pct_change(38).fillna(close_df.pct_change(20).fillna(0.0))
    rvol_30 = ret_1d.rolling(30, min_periods=5).std().clip(lower=0.0055).fillna(0.015)

    # 1) 长期结构基本面上升趋势健康门控：MA60 >= 0.995 * MA120、均线向上且中期趋势风险收益比为正
    ma_rising = ((ma_20 >= ma_20.shift(5).fillna(ma_20)) & (ma_60 >= ma_60.shift(10).fillna(ma_60)))
    struct_health = ((ma_60 >= 0.995 * ma_120) & (ret_long > 0.02) & ma_rising).astype(float)
    no_struct = (struct_health.sum(axis=1) < 0.5).astype(float)
    health_gate = struct_health + ((close_df >= ma_60).astype(float) * 0.30).mul(no_struct, axis=0)

    # 2) Bear Valuation Auditor: 当 (Close - MA60)/MA60 > 0.175 时判定估值透支提前止盈剪枝
    stretch_60 = (close_df - ma_60) / (ma_60 + eps)
    overdraft_veto = pd.DataFrame(
        np.where(stretch_60 > 0.175, 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) Bull Value Buyer: 上升趋势龙头缩量回踩 MA20/MA60 甜蜜区 z_20 in [-0.45, 1.30] (剔除深破均线飞刀)
    z_20 = ((close_df - ma_20) / (std_20 + eps)).clip(lower=-3.0, upper=3.0)
    in_sweet_band = ((z_20 >= -0.45) & (z_20 <= 1.30) & (close_df >= 0.99 * ma_60)).astype(float)
    pullback_bell = np.exp(-((z_20 - (0.22)) ** 2) / (2.0 * (0.68 ** 2)))

    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    shrink_vol_ok = np.where(vol_5 <= 1.05 * vol_20, 1.32, 0.76)

    close_pos_in_bar = ((close_df - low_df).clip(lower=0.0) / ((high_df - low_df).clip(lower=close_df * 1e-4 + eps)))
    stabilize_confirm = (0.72 + 0.56 * close_pos_in_bar.rolling(2, min_periods=1).mean()).clip(0.72, 1.28)

    trend_quality = ((ret_long.clip(lower=0.0) / (rvol_30 + 0.004)) ** 1.35)
    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_20 >= stop_loss_pct) | (close_df < 0.98 * ma_60), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    value_score = health_gate * in_sweet_band * pullback_bell * shrink_vol_ok * stabilize_confirm * trend_quality * overdraft_veto * stop_gate * _aq_factor
    empty_row = (value_score.sum(axis=1) < 1e-8).astype(float)
    safe_fallback = ((close_df >= ma_60) & (stretch_60 <= 0.175)).astype(float) * (1.0 / (rvol_30 + 0.004)) * _aq_micro_mult * 0.25
    eff_score = value_score + safe_fallback.mul(empty_row, axis=0)

    raw_w = (eff_score ** 1.55).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)
    opp_density = (value_score > 1e-6).mean(axis=1).fillna(0.3)
    target_gross = (0.55 + 0.45 * (opp_density * 3.0).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
