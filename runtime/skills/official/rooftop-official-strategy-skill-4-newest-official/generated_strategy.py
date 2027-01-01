import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式4：宏观跨资产 · 反事实诱多陷阱削减 + 左尾压力体制主动避险资产轮动 + 反量化锯齿防追高v3 (newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.075))))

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
    ret_m = close_df.pct_change(14).fillna(0.0)
    calm_mom = ((ret_m / (rvol_30 + 0.004)).clip(lower=0.0) * (close_df >= 0.985 * ma_60).astype(float))
    calm_sleeve = ((calm_mom ** 1.45) * trap_haircut * stop_gate * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0)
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
    tail_stress = ((mkt_5d < -0.017) | ((mkt_vf / (mkt_vs + eps)) > 1.23)).astype(float)
    stress_weight = (0.18 + (0.82 - 0.18) * tail_stress).clip(0.15, 0.90)

    blended = calm_norm.mul(1.0 - stress_weight, axis=0) + haven_norm.mul(stress_weight, axis=0)
    target_gross = pd.Series(np.where(tail_stress > 0.5, 0.78 * max_gross, max_gross), index=close_df.index)

    row_sum = blended.sum(axis=1)
    norm_w = blended.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
