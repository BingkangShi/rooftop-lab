import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式5：财报基本面 · 高信噪比复利成长 (29日考夫曼效率 × 43日正收益胜率一致性 × 机构稳态吸筹 × 反量化锯齿防追高v3, newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.95))))
    single_cap = float(min(0.44, max(0.15, p.get("single_sector_cap", 0.36))))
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
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 1) 29日有向考夫曼路径效率系数 KER = max(0, Close - Close_W) / sum(|diff_1|, W)
    pos_disp = (close_df - close_df.shift(29)).clip(lower=0.0).fillna(0.0)
    path_len = close_df.diff(1).abs().rolling(29, min_periods=6).sum()
    ker = (pos_disp / (path_len + eps)).clip(lower=0.0, upper=1.0)

    # 2) 43日日度正收益胜率一致性 (高ROE/现金流白马平稳复利轨迹特征)
    win_consistency = (ret_1d > 0.0).astype(float).rolling(43, min_periods=10).mean().fillna(0.45)

    # 3) 机构稳态吸筹确认：惩罚单日 > 2.65x 均量的题材游资爆炒脉冲
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    spec_spikes = ((vol_df / (vol_20 + eps)) > 2.65).astype(float).rolling(15, min_periods=2).sum().fillna(0.0)
    steady_accum = np.exp(-0.42 * spec_spikes)

    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.004).fillna(0.015)
    ret_ker = close_df.pct_change(29).fillna(0.0).clip(lower=0.0)
    ret_fast = close_df.pct_change(10).fillna(0.0).clip(lower=0.0)
    compounder_quality = (
        (ker + 0.04 * (close_df >= ma_60).astype(float))
        * (win_consistency ** 1.45)
        * steady_accum
        * ((ret_ker + 0.10 * ret_fast + 0.015) / (rvol_30 + 0.004))
    )

    roll_pk = close_df.rolling(25, min_periods=3).max()
    dd_25 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_25 >= stop_loss_pct) & (close_df < 0.98 * ma_60), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    cs_med = compounder_quality.median(axis=1)
    alpha_edge = compounder_quality.sub(cs_med * 0.50, axis=0).clip(lower=0.0)
    raw_w = ((alpha_edge ** 1.65) * stop_gate * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)

    healthy_frac = (close_df >= 0.99 * ma_60).mean(axis=1).fillna(0.5)
    target_gross = (0.68 + 0.32 * healthy_frac.clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
