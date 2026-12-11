import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """流动性结构·存量流动性抽水与高Beta拥挤踩踏尾部预警算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_fast = max(3, w // 4)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)
    amt_col = df_bars["amount"] if "amount" in df_bars.columns else (c_raw * v_raw)
    a_raw = pd.to_numeric(amt_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw * v_raw).clip(lower=1.0)

    ret = c_raw.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    log_a = np.log1p(a_raw)
    la_med = log_a.rolling(w, min_periods=2).median().fillna(log_a)
    la_mad = (log_a - la_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    la_clean = log_a.clip(la_med - 3.5 * (1.4826 * la_mad + 1e-4), la_med + 3.5 * (1.4826 * la_mad + 1e-4))

    # 1) 存量资金抽水斜率与高位放量滞涨背离
    la_fast = la_clean.rolling(w_fast, min_periods=2).mean()
    la_slow = la_clean.rolling(w, min_periods=4).mean()
    liq_drain = (la_slow - la_fast).clip(lower=-1.0, upper=1.8)
    stall_pressure = (-ret_clean.rolling(w_fast, min_periods=2).sum()).clip(lower=-0.04, upper=0.20) * 6.0

    # 2) 下行半方差跃迁 (Downside Semi-Variance Jump)
    down_sq = (ret_clean.clip(upper=0.0)) ** 2
    d_fast = np.sqrt(down_sq.rolling(w_fast, min_periods=2).mean() + eps)
    d_slow = np.sqrt(down_sq.rolling(w * 2, min_periods=4).mean() + eps)
    semivar_jump = (d_fast / (d_slow + eps)).clip(0.2, 4.0)

    hl_frag = (((h_raw - c_raw).clip(lower=0.0)) / ((h_raw - l_raw).clip(lower=c_raw * 1e-4 + eps))).rolling(w_fast, min_periods=2).mean()
    hazard = 0.45 * semivar_jump + 0.30 * (0.5 * liq_drain + 0.5 * stall_pressure) + 0.25 * hl_frag

    h_med = hazard.rolling(w * 2, min_periods=4).median().fillna(hazard)
    h_mad = (hazard - h_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((hazard - h_med) / (1.4826 * h_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.15, index=df_bars.index, dtype=float)
    detected = (score >= upper_thresh) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
