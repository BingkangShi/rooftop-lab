import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式2：宏观跨资产 · 看多/看空多角色辩论共识 + 全天候下行半波动风险平价配权 + 反量化锯齿防追高v3 (newest 敏捷演进参数, 严格因果 <= t)."""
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
    ma_mid = close_df.rolling(14, min_periods=4).mean()
    ma_slow = close_df.rolling(43, min_periods=8).mean()
    ret_mid = close_df.pct_change(14).fillna(0.0)
    ret_slow = close_df.pct_change(43).fillna(ret_mid)

    # 1) Bull Agent: 中期均线多头排列 + 趋势动量确认 + OBV能量潮资金净流入斜率
    ma_align = (
        0.38 * (close_df > ma_mid).astype(float)
        + 0.32 * (ma_mid > ma_slow).astype(float)
        + ((0.60 * ret_mid + 0.40 * ret_slow) * 3.8).clip(lower=-0.25, upper=0.95)
    )
    signed_vol = np.sign(ret_1d) * vol_df
    obv_slope = (
        signed_vol.rolling(14, min_periods=4).sum()
        / (vol_df.rolling(14, min_periods=4).sum() + eps)
    ).clip(lower=-0.5, upper=0.8)
    bull_score = ((ma_align + 0.42 * obv_slope) * (ret_slow > -0.01).astype(float)).clip(lower=0.0, upper=2.2)

    # 2) Bear Agent Veto: 10日RSI过热 + 40日前高长上影受阻 + 连续放量下跌一票否决
    gain = ret_1d.clip(lower=0.0).rolling(10, min_periods=3).mean()
    loss = (-ret_1d.clip(upper=0.0)).rolling(10, min_periods=3).mean()
    rsi = 100.0 - (100.0 / (1.0 + gain / (loss + eps)))
    rsi_overheat = ((rsi - 73.0) / 18.0).clip(lower=0.0, upper=1.2)

    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    upper_wick = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    high_40 = high_df.rolling(40, min_periods=6).max()
    wick_reject = np.where((close_df >= 0.965 * high_40) & (upper_wick > 0.50), 0.50, 0.0)

    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    vol_drop = ((ret_1d < -0.009) & (vol_df > 1.25 * vol_20)).astype(float).rolling(4, min_periods=1).sum()
    drop_veto = np.where(vol_drop >= 2.0, 0.75, 0.0)

    bear_veto = rsi_overheat + pd.DataFrame(wick_reject + drop_veto, index=close_df.index, columns=close_df.columns)

    # 3) 多空辩论净确信度 + 全天候30日下行半波动率风险平价 (1 / DownsideVol_30^1.25)
    net_debate = (bull_score - 1.18 * bear_veto).clip(lower=0.0)
    cs_q60 = net_debate.quantile(0.55, axis=1)
    consensus = pd.DataFrame(
        np.where((net_debate >= 0.22) & net_debate.ge(cs_q60, axis=0), net_debate, 0.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_vol_30 = np.sqrt(down_sq.rolling(30, min_periods=5).mean() + 1e-6).clip(lower=0.0065)
    inv_down_parity = 1.0 / (down_vol_30 ** 1.25 + 1e-4)

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (inv_down_parity * (consensus ** 1.75) * stop_gate * _aq_factor).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)
    pass_ratio = (consensus > 0.0).mean(axis=1).fillna(0.3)
    target_gross = (0.58 + 0.42 * (pass_ratio * 1.8).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
