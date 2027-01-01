import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式3：宏观跨资产 · 确定性三级分层决策树 (L1广度闸门 -> L2平滑突破过滤 -> L3低噪龙头集中与硬止损 + 反量化锯齿防追高v3, newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.97))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.38))))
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
    ma_mid = close_df.rolling(14, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_ref = high_df.rolling(32, min_periods=6).max()

    # Layer 1: 宏观市场广度体制闸门 -> 决定目标总敞口档位 (0.40 / 0.72 / 0.98)
    breadth = (ma_mid >= ma_60).mean(axis=1).fillna(0.5)
    l1_tier = np.where(breadth >= 0.56, 0.98, np.where(breadth >= 0.34, 0.72, 0.40))
    target_gross = pd.Series(l1_tier * (max_gross / 0.98), index=close_df.index).clip(0.25, max_gross)

    # Layer 2: 确定性突破与ATR扩张硬过滤
    tr_pct = ((high_df - low_df).clip(lower=0.0) / (close_df + eps))
    atr_fast = tr_pct.rolling(5, min_periods=2).mean()
    atr_slow = tr_pct.rolling(25, min_periods=5).mean()
    atr_expand = (atr_fast >= 0.88 * atr_slow).astype(float) * 0.45 + 0.55

    l2_pass = (
        (close_df >= ma_mid)
        & (ma_mid >= 0.995 * ma_60)
        & (close_df >= 0.942 * high_ref)
    ).astype(float)

    # 极端熊市兜底：若当日无标的满足硬突破，仅保留相对60日均线最强且未破位的防御种子
    rel_60 = (close_df / (ma_60 + eps)).rank(axis=1, pct=True)
    fallback_seed = ((rel_60 >= 0.80) & (close_df >= 0.975 * ma_60)).astype(float) * 0.25
    no_pass = (l2_pass.sum(axis=1) < 0.5).astype(float)
    effective_gate = l2_pass + fallback_seed.mul(no_pass, axis=0)

    # Layer 3: 低噪龙头集中 (score^1.75) + 反量化防追高 + 15日峰值回撤硬剪枝
    ret_mid = close_df.pct_change(14).fillna(0.0)
    ret_fast = close_df.pct_change(15).fillna(0.0)
    rvol = ret_1d.rolling(14, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    breakout_strength = (
        (ret_mid / (rvol + 0.003)).clip(lower=0.0)
        + 0.15 * (ret_fast / (rvol + 0.003)).clip(lower=0.0)
        + 0.35 * (close_df / (high_ref + eps)).clip(0.0, 1.05)
    ).clip(lower=0.0)

    roll_pk_15 = close_df.rolling(15, min_periods=2).max()
    dd_15 = (roll_pk_15 - close_df) / (roll_pk_15 + eps)
    hard_prune = pd.DataFrame(
        np.where((close_df < 0.963 * roll_pk_15) | (dd_15 >= stop_loss_pct), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = ((breakout_strength ** 1.75) * effective_gate * atr_expand * hard_prune * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
