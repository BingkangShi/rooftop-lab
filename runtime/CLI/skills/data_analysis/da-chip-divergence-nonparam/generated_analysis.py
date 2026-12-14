import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """筹码振幅收敛与滚动量价秩背离非参数检验算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    c = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    lv = np.log1p(v_raw)
    lv_med = lv.rolling(w, min_periods=2).median().fillna(lv)
    lv_mad = (lv - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = lv.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    p_pct = (c - c.rolling(w, min_periods=3).min()) / ((c.rolling(w, min_periods=3).max() - c.rolling(w, min_periods=3).min()) + eps)
    v_pct = (lv_clean - lv_clean.rolling(w, min_periods=3).min()) / (
        (lv_clean.rolling(w, min_periods=3).max() - lv_clean.rolling(w, min_periods=3).min()) + eps
    )
    rank_div = (p_pct - v_pct).abs()
    atr = (h_raw - l_raw).abs().clip(upper=c * 0.25)
    atr_ratio = (atr.rolling(max(3, w // 3), min_periods=2).mean() / (atr.rolling(w, min_periods=3).median() + eps)).clip(0.3, 3.0)

    raw_sig = 0.55 * rank_div + 0.45 * (atr_ratio - 0.85)
    s_med = raw_sig.rolling(w * 2, min_periods=4).median().fillna(raw_sig)
    s_mad = (raw_sig - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((raw_sig - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0).fillna(0.0)
    upper = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.05, index=df_bars.index, dtype=float)
    detected = (score >= upper) & has_var
    return pd.DataFrame(
        {"score": score.astype(float), "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
