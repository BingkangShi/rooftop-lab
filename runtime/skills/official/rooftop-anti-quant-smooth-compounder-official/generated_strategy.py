import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """反量化旗舰策略1：机构慢牛平滑复利 (60日路径平滑度KER × 正自相关微观纯度 × 温和放量机构吸筹 × 8日慢速惯性平滑, 反量化锯齿防追高v3, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.94))))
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
    _aq_ema_span = 8

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=5).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()

    # 1) 60日与35日有向考夫曼路径平滑效率 (KER): 专选低噪声、机构慢推上升通道，天然排除锯齿横盘股
    disp_60 = (close_df - close_df.shift(60)).clip(lower=0.0).fillna(0.0)
    path_60 = close_df.diff(1).abs().rolling(60, min_periods=12).sum()
    ker_60 = (disp_60 / (path_60 + eps)).clip(0.0, 1.0)

    disp_35 = (close_df - close_df.shift(35)).clip(lower=0.0).fillna(0.0)
    path_35 = close_df.diff(1).abs().rolling(35, min_periods=8).sum()
    ker_35 = (disp_35 / (path_35 + eps)).clip(0.0, 1.0)
    smooth_ker = 0.62 * ker_60 + 0.38 * ker_35

    # 2) 中长期下行风控夏普 (60日索提诺) + 机构均线多头结构
    down_std_60 = np.sqrt(((ret_1d.clip(upper=0.0)) ** 2).rolling(60, min_periods=10).mean() + 1e-6).clip(lower=0.004)
    ret_60 = close_df.pct_change(60).fillna(close_df.pct_change(20).fillna(0.0))
    sortino_60 = (ret_60.clip(lower=0.0) / (down_std_60 * np.sqrt(60.0) + eps)).clip(0.0, 4.0)
    struct_ok = ((close_df >= 0.99 * ma_60) & (ma_20 >= 0.985 * ma_60) & (ma_60 >= 0.975 * ma_120)).astype(float)
    fallback_ok = (close_df >= ma_60).astype(float) * 0.25
    no_struct = (struct_ok.sum(axis=1) < 0.5).astype(float)
    trend_gate = struct_ok + fallback_ok.mul(no_struct, axis=0)

    # 3) 机构温和吸筹质量：偏爱 0.80x~1.50x 均量的温和资金流入，严惩 >2.2x 爆量游资脉冲与负自相关锯齿标的
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_ratio = (vol_5 / (_aq_vol_20 + eps)).clip(0.3, 4.0)
    calm_vol_score = np.exp(-((vol_ratio - 1.05).clip(lower=0.0) ** 2) / 0.85).clip(0.30, 1.0)
    pos_ac_bonus = (1.0 + 0.85 * _aq_ac1.clip(-0.25, 0.35)).clip(0.60, 1.30)

    roll_pk = close_df.rolling(25, min_periods=4).max()
    dd_25 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_25 >= stop_loss_pct) & (close_df < 0.985 * ma_60), 0.05, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    score = trend_gate * (smooth_ker ** 1.35) * (sortino_60 + 0.08) * calm_vol_score * pos_ac_bonus * _aq_factor * stop_gate
    cs_med = score.median(axis=1)
    edge = score.sub(cs_med * 0.45, axis=0).clip(lower=0.0)
    off_raw = (edge ** 1.50).ewm(span=_aq_ema_span, adjust=False).mean().clip(lower=0.0).fillna(0.0)
    off_norm = off_raw.div(off_raw.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 4) 严格因果左尾避险袖套（无硬编码代码，纯按30日波动率前30%分位+20日抗跌正漂移自动锁定国债/黄金/红利低波）
    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.002).fillna(0.015)
    ret_20 = close_df.pct_change(20).fillna(0.0)
    vol_rank = rvol_30.rank(axis=1, pct=True)
    haven_ok = ((vol_rank <= 0.30) & (ret_20 >= -0.012)).astype(float)
    no_h = (haven_ok.sum(axis=1) < 0.5).astype(float)
    haven_mask = haven_ok + (vol_rank <= 0.35).astype(float).mul(no_h, axis=0)
    haven_raw = haven_mask * ((1.0 / (rvol_30 + 0.0018)) ** 1.45) * (1.0 + ret_20.clip(-0.02, 0.12))
    haven_norm = haven_raw.div(haven_raw.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 市场广度跌破45%或5日左尾波动急升时自动提高避险袖套至 75%~88%，熊市压降回撤至 <10%
    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.5)
    mkt_1d = ret_1d.mean(axis=1)
    mkt_5d = mkt_1d.rolling(5, min_periods=2).sum().fillna(0.0)
    mkt_vf = mkt_1d.rolling(5, min_periods=2).std().fillna(0.01)
    mkt_vs = mkt_1d.rolling(30, min_periods=6).std().fillna(0.01)
    stress = ((mkt_5d < -0.018) | ((mkt_vf / (mkt_vs + eps)) > 1.25)).astype(float)
    breadth_def = ((0.50 - breadth) / 0.30).clip(0.0, 1.0)
    def_share = (0.18 + 0.65 * np.maximum(breadth_def, stress)).clip(0.18, 0.88)
    has_off = (off_norm.sum(axis=1) > 1e-6).astype(float)
    eff_off_share = (1.0 - def_share) * has_off

    blended = off_norm.mul(eff_off_share, axis=0) + haven_norm.mul(1.0 - eff_off_share, axis=0)
    target_gross = pd.Series(np.where(stress > 0.5, 0.78 * max_gross, (0.72 + 0.28 * breadth.clip(0.0, 1.0)) * max_gross), index=close_df.index)

    row_sum = blended.sum(axis=1)
    norm_w = blended.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
