import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """债基与固收净值票息平滑度失真 × 利率冲击下行半方差跃迁 × 杠杆/次级利差左尾预警算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_fast = max(3, w // 4)
    w_slow = max(20, w * 3 if w <= 25 else w * 2)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))

    ret = close.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    # 1) 利率/信用利差冲击下行半方差跃迁 (Downside Semi-Volatility Rate Shock Jump)
    down_sq = (ret_clean.clip(upper=0.0)) ** 2
    down_fast = np.sqrt(down_sq.rolling(w_fast, min_periods=2).mean() + eps)
    down_base = np.sqrt(down_sq.shift(1).fillna(0.0).rolling(w_slow, min_periods=4).mean() + eps)
    rate_shock_jump = (down_fast / (down_base + 1e-6)).clip(0.2, 4.2)

    # 2) 固收票息骑乘稳定性跌破 (Carry-to-Drawdown Stability Breakdown)
    roll_peak = high.rolling(w, min_periods=3).max()
    dd_curr = ((roll_peak - close) / (roll_peak + eps)).clip(0.0, 0.35)
    dd_med = dd_curr.shift(1).fillna(0.0).rolling(w_slow, min_periods=4).median()
    dd_excess = ((dd_curr - dd_med) / (dd_med + 1e-4)).clip(-1.0, 3.8)

    # 3) 短期连续回撤斜率与盘中下探脆性 (Credit / Subordinated Spread Widening Pressure)
    carry_base = ret_clean.shift(1).fillna(0.0).rolling(w_slow, min_periods=4).mean()
    carry_deficit = ((carry_base - ret_clean.rolling(w_fast, min_periods=2).mean()) / (down_base + 1e-5)).clip(-1.5, 3.5)
    intrabar_drop = ((close - low).abs() / (close.abs() + eps)).rolling(w_fast, min_periods=2).mean() / (down_base + 1e-5)

    hazard = (
        0.40 * rate_shock_jump
        + 0.30 * dd_excess
        + 0.20 * carry_deficit
        + 0.10 * intrabar_drop.clip(0.0, 3.0)
    )

    h_med = hazard.rolling(w * 2, min_periods=4).median().fillna(hazard)
    h_mad = (hazard - h_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((hazard - h_med) / (1.4826 * h_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.10, index=df_bars.index, dtype=float)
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
