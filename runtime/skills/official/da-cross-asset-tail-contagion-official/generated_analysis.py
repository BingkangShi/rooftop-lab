import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """下行半方差残差与左尾极端风险传染检测算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    ret = c_raw.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    down_sq = (ret_clean.clip(upper=0.0)) ** 2
    d_fast = np.sqrt(down_sq.rolling(max(3, w // 3), min_periods=2).mean() + eps)
    d_slow = np.sqrt(down_sq.rolling(w * 2, min_periods=4).mean() + eps)
    intrabar_drop = ((c_raw - l_raw).clip(lower=0.0) / (c_raw.abs() + eps)).clip(0.0, 0.20).rolling(max(3, w // 4), min_periods=2).mean()

    lv = np.log1p(v_raw)
    lv_z = ((lv - lv.rolling(w, min_periods=3).median()) / (1.4826 * (lv - lv.rolling(w, min_periods=3).median()).abs().rolling(w, min_periods=3).median() + 1e-3)).clip(-2.0, 2.5).fillna(0.0)
    tail_raw = 0.55 * (d_fast / (d_slow + eps)).clip(0.2, 4.0) + 0.30 * (intrabar_drop * 25.0) + 0.15 * lv_z

    t_med = tail_raw.rolling(w * 2, min_periods=4).median().fillna(tail_raw)
    t_mad = (tail_raw - t_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((tail_raw - t_med) / (1.4826 * t_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0).fillna(0.0)
    upper = pd.Series(1.35, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = (score >= upper) & has_var
    return pd.DataFrame(
        {"score": score.astype(float), "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
