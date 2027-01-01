import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式7：财报基本面 · 三级排雷淘汰树 (S1剔除后40%最大回撤脆弱标的 -> S2剔除前25%投机振幅拥挤标的 -> S3按32日索提诺比率配权 + 反量化锯齿防追高v3, newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.93))))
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

    # Stage 1: 资产负债脆弱性红线 — 剔除截面60日最大回撤与下行半标准差最差的后40%标的
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    cur_dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    max_dd_60 = cur_dd_60.rolling(60, min_periods=8).max().fillna(cur_dd_60)
    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_std = np.sqrt(down_sq.rolling(32, min_periods=6).mean() + 1e-6)
    safety_score = -(0.60 * max_dd_60.rank(axis=1, pct=True) + 0.40 * down_std.rank(axis=1, pct=True))
    stage1_survive = (safety_score.rank(axis=1, pct=True) > 0.42).astype(float)

    # Stage 2: 投机拥挤淘汰门 — 剔除20日振幅扩张与长上影投机度最高的前25%标的
    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    amp_20 = (bar_rng / (close_df + eps)).rolling(20, min_periods=4).mean()
    wick_20 = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(15, min_periods=3).mean()
    spec_crowd = 0.65 * amp_20.rank(axis=1, pct=True) + 0.35 * wick_20.rank(axis=1, pct=True)
    stage2_survive = (spec_crowd.rank(axis=1, pct=True) <= 0.73).astype(float)

    survivors = stage1_survive * stage2_survive
    no_surv = (survivors.sum(axis=1) < 0.5).astype(float)
    eff_survivors = survivors + stage1_survive.mul(no_surv, axis=0)

    # Stage 3: 幸存优质标的按 32 日索提诺比率 (Sortino Ratio) 纪律配权
    mean_ret = ret_1d.rolling(32, min_periods=6).mean().fillna(0.0)
    sortino = (mean_ret / (down_std + 0.0025)).clip(lower=-1.0, upper=3.5)
    pos_sortino = (sortino.clip(lower=0.0) + 0.05 * (mean_ret > -0.0005).astype(float))

    roll_pk_20 = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk_20 - close_df) / (roll_pk_20 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (eff_survivors * (pos_sortino ** 1.65) * stop_gate * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)
    pos_ratio = ((eff_survivors > 0.5) & (sortino > 0.0)).mean(axis=1).fillna(0.4)
    target_gross = (0.62 + 0.38 * (pos_ratio * 2.0).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
