import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Page-CUSUM 方差结构变点与波动率制度跃迁检测算子 (严格因果 <= t)."""
    w = max(5, int(window or 20))
    c = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c)
    l = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c)

    ret = c.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    med_r = ret.rolling(w, min_periods=2).median().fillna(0.0)
    mad_r = (ret - med_r).abs().rolling(w, min_periods=2).median().fillna(0.0)
    scale_r = 1.4826 * mad_r + 1e-6
    ret_clean = ret.clip(med_r - 3.5 * scale_r, med_r + 3.5 * scale_r)

    hl_range = ((h - l).abs() / (c.abs() + 1e-8)).replace([np.inf, -np.inf], 0.0).fillna(0.0).clip(0.0, 0.25)
    inst_vol = 0.65 * ret_clean.abs() + 0.35 * hl_range
    short_w = max(3, w // 3)
    fast_vol = inst_vol.rolling(short_w, min_periods=2).mean().fillna(0.0)
    base_med = inst_vol.shift(1).rolling(w * 2, min_periods=3).median().fillna(fast_vol)
    base_mad = (inst_vol.shift(1) - base_med).abs().rolling(w * 2, min_periods=3).median().fillna(0.0)
    innov_z = ((fast_vol - base_med) / (1.4826 * base_mad + 1e-6)).clip(-4.0, 4.0).fillna(0.0)

    cusum_vals = np.zeros(len(df_bars), dtype=float)
    vals = innov_z.to_numpy(dtype=float)
    for i in range(1, len(vals)):
        cusum_vals[i] = min(6.0, max(0.0, cusum_vals[i - 1] + vals[i] - 0.35))

    has_var = c.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8
    raw = pd.Series(0.55 * cusum_vals + 0.45 * vals, index=df_bars.index)
    score = raw.where(has_var, 0.0).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper = pd.Series(1.40, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.00, index=df_bars.index, dtype=float)
    detected = (score >= upper) & (fast_vol > base_med * 1.08) & has_var
    return pd.DataFrame(
        {"score": score, "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
