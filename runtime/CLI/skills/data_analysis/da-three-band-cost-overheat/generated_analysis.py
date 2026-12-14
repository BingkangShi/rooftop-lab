import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """成本通道·三段式边际成本通道偏离与 >=1.25x 过热反噬诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    cost_win = max(24, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    vol_clean = np.expm1(log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))).clip(lower=1.0)

    # 1) 滚动成交量加权 + 低分位复合边际成本锚定线 (Marginal_Cost_Anchor)
    tp = (high + low + close) / 3.0
    vwap_anchor = (tp * vol_clean).rolling(cost_win, min_periods=5).sum() / (vol_clean.rolling(cost_win, min_periods=5).sum() + eps)
    q25_anchor = close.rolling(cost_win, min_periods=5).quantile(0.25)
    marginal_cost = 0.45 * vwap_anchor + 0.55 * q25_anchor

    # 2) 三段式成本比值 Cost_Band_Ratio 与波动扩张张力
    cost_band_ratio = close / (marginal_cost + eps)
    tr_pct = ((high - low) / (close + eps)).rolling(max(3, w // 4), min_periods=2).mean()
    tr_base = ((high - low) / (close + eps)).rolling(w, min_periods=4).median()
    vol_exp_z = (tr_pct / (tr_base + eps)).clip(0.4, 3.0)

    # 度量处于 >=1.25x 过热冲击带或极端破位区的均值回归张力
    overheat_tension = np.maximum(0.0, cost_band_ratio - 1.12) * 2.2 + np.maximum(0.0, 1.02 - cost_band_ratio) * 1.6
    channel_shock = (0.58 * overheat_tension + 0.42 * (vol_exp_z - 0.85)) * vol_exp_z

    s_med = channel_shock.rolling(w * 2, min_periods=4).median().fillna(channel_shock)
    s_mad = (channel_shock - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((channel_shock - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.35, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = ((score >= upper_thresh) | ((cost_band_ratio >= 1.25) & (score >= 1.05))) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
