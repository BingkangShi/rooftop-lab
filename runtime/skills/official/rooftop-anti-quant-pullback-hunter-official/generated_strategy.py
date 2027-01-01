import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """反量化旗舰策略2：强趋势缩量反砸低吸 (利用T0量化洗盘回踩进场 + 60/120日主升通道过滤 + 缩量承接下影确认 + 严禁追高, 反量化锯齿防追高v3, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.35))))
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
        np.where((_aq_r1 > 0.0320) | (_aq_r1 > 2.2 * _aq_rvol) | (_aq_r3 > 0.0680), 0.25, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )
    _aq_vol_20 = vol_df.rolling(20, min_periods=4).mean()
    _aq_hot_vol_pen = np.exp(-0.35 * ((vol_df / (_aq_vol_20 + eps)) > 2.60).astype(float).rolling(10, min_periods=2).sum().fillna(0.0))
    _aq_factor = (_aq_micro_mult * _aq_chase_damper * _aq_hot_vol_pen).clip(lower=0.12, upper=1.0)
    _aq_ema_span = 5

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ret_5d = close_df.pct_change(5).fillna(0.0)
    ret_60d = close_df.pct_change(60).fillna(close_df.pct_change(20).fillna(0.0))
    ma_20 = close_df.rolling(20, min_periods=5).mean()
    std_20 = close_df.rolling(20, min_periods=5).std().fillna(close_df * 0.02)
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()
    down_std = np.sqrt(((ret_1d.clip(upper=0.0)) ** 2).rolling(45, min_periods=8).mean() + 1e-6).clip(lower=0.004)

    # 1) 强结构主升通道门控：绝不接下降通道飞刀，仅在 MA20>=MA60>=0.985*MA120 且 60日收益为正的机构主升池选股
    uptrend_ok = ((ma_20 >= 0.99 * ma_60) & (ma_60 >= 0.985 * ma_120) & (ret_60d > 0.03) & (close_df >= 0.985 * ma_60)).astype(float)
    no_up = (uptrend_ok.sum(axis=1) < 0.5).astype(float)
    trend_pool = uptrend_ok + ((close_df >= ma_60) & (ret_60d > 0.0)).astype(float).mul(no_up * 0.35, axis=0)

    # 2) 反量化洗盘低吸甜蜜区：优选近5日回踩 [-5.5%, +1.5%] 且位于布林带中下轨 [-1.0, +0.85] 的缩量承接点
    z_20 = ((close_df - ma_20) / (std_20 + eps)).clip(-3.0, 3.0)
    pullback_pref = np.exp(-((z_20 - (-0.05)) ** 2) / (2.0 * (0.85 ** 2))) * np.exp(-((ret_5d - (-0.012)) ** 2) / (2.0 * (0.038 ** 2)))

    # 缩量洗盘确认 (Vol5 <= 1.05*Vol20) + 收盘企稳承接 (Close位于日内振幅上半部)
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    shrink_ok = np.where(vol_5 <= 1.05 * _aq_vol_20, 1.30, 0.72)
    close_loc = ((close_df - low_df).clip(lower=0.0) / _aq_rng).rolling(3, min_periods=1).mean()
    support_ok = (0.70 + 0.60 * close_loc).clip(0.70, 1.30)

    # 严禁追高硬门控：单日暴涨 > 3.2% 或 3日暴涨 > 6.8% 时权重归零，彻底拒绝接盘量化拉高派发
    no_chase_hard = pd.DataFrame(
        np.where((_aq_r1 > 0.032) | (_aq_r3 > 0.068), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    trend_snr = (ret_60d.clip(lower=0.0) / (down_std * np.sqrt(60.0) + eps)).clip(0.0, 4.0)
    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_20 >= stop_loss_pct) | (close_df < 0.975 * ma_60), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_sig = trend_pool * pullback_pref * shrink_ok * support_ok * (trend_snr + 0.12) * _aq_micro_mult * _aq_hot_vol_pen * no_chase_hard * stop_gate
    off_raw = (raw_sig ** 1.45).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)
    off_norm = off_raw.div(off_raw.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 3) 熊市/左尾动态避险袖套：广度走弱或市场压力期自动切入低波抗跌资产（国债/黄金/红利低波），绝不在熊市硬接飞刀
    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.002).fillna(0.015)
    ret_20 = close_df.pct_change(20).fillna(0.0)
    vol_rank = rvol_30.rank(axis=1, pct=True)
    haven_ok = ((vol_rank <= 0.30) & (ret_20 >= -0.012)).astype(float)
    no_h = (haven_ok.sum(axis=1) < 0.5).astype(float)
    haven_mask = haven_ok + (vol_rank <= 0.35).astype(float).mul(no_h, axis=0)
    haven_raw = haven_mask * ((1.0 / (rvol_30 + 0.0018)) ** 1.45) * (1.0 + ret_20.clip(-0.02, 0.12))
    haven_norm = haven_raw.div(haven_raw.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.5)
    mkt_1d = ret_1d.mean(axis=1)
    mkt_5d = mkt_1d.rolling(5, min_periods=2).sum().fillna(0.0)
    mkt_vf = mkt_1d.rolling(5, min_periods=2).std().fillna(0.01)
    mkt_vs = mkt_1d.rolling(30, min_periods=6).std().fillna(0.01)
    stress = ((mkt_5d < -0.018) | ((mkt_vf / (mkt_vs + eps)) > 1.25)).astype(float)
    breadth_def = ((0.52 - breadth) / 0.30).clip(0.0, 1.0)
    def_share = (0.20 + 0.68 * np.maximum(breadth_def, stress)).clip(0.20, 0.90)
    has_off = (off_norm.sum(axis=1) > 1e-6).astype(float)
    eff_off_share = (1.0 - def_share) * has_off

    blended = off_norm.mul(eff_off_share, axis=0) + haven_norm.mul(1.0 - eff_off_share, axis=0)
    target_gross = pd.Series(np.where(stress > 0.5, 0.76 * max_gross, (0.70 + 0.30 * breadth.clip(0.0, 1.0)) * max_gross), index=close_df.index)

    row_sum = blended.sum(axis=1)
    norm_w = blended.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
