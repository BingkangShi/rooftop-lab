import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """A股ETF赛道多周期相对动量 × 夏普效率 × 换手流动性 × 回撤控制七维因果诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_fast = max(3, w // 4)
    w_mid = max(15, w * 3 if w <= 25 else w * 2)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_col = df_bars["volume"] if "volume" in df_bars.columns else pd.Series(1.0, index=df_bars.index)
    v_raw = pd.to_numeric(v_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)
    amt_col = df_bars["amount"] if "amount" in df_bars.columns else (c_raw * v_raw)
    a_raw = pd.to_numeric(amt_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw * v_raw).clip(lower=1.0)

    # 因果滚动 3.5×MAD 抗噪清洗
    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))

    ret = close.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    log_a = np.log1p(a_raw)
    la_med = log_a.rolling(w, min_periods=2).median().fillna(log_a)
    la_mad = (log_a - la_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    la_clean = log_a.clip(la_med - 3.5 * (1.4826 * la_mad + 1e-4), la_med + 3.5 * (1.4826 * la_mad + 1e-4))

    # 1) 多周期动量梯度与轮动加速度 (5D / 20D / 60D)
    ret_fast = ret_clean.rolling(w_fast, min_periods=2).sum()
    ret_20 = ret_clean.rolling(w, min_periods=3).sum()
    ret_60 = ret_clean.rolling(w_mid, min_periods=5).sum()
    rotation_accel = (ret_fast - (ret_20 * (float(w_fast) / float(w)))).clip(-0.15, 0.18)

    # 2) 滚动夏普收益风险效率 (Rolling Sharpe Efficiency)
    vol_w = ret_clean.rolling(w, min_periods=3).std(ddof=0).fillna(0.0) + 1e-4
    sharpe_eff = (ret_20 / (vol_w * np.sqrt(float(w)) + eps)).clip(-3.0, 3.5)

    # 3) 5D/20D 成交额扩张比与流动性确认 (Liquidity Flow Confirmation)
    amt_exp = (la_clean.rolling(w_fast, min_periods=2).mean() - la_clean.rolling(w, min_periods=3).mean()).clip(-1.0, 1.8)

    # 4) MA20 / MA60 均线趋势结构与最小回撤控制 (Trend Structure & Drawdown Control)
    ma20 = close.rolling(w, min_periods=3).mean()
    ma60 = close.rolling(w_mid, min_periods=5).mean()
    trend_align = ((close >= ma20).astype(float) * 0.55 + (close >= ma60).astype(float) * 0.45)

    roll_peak = high.rolling(w_mid, min_periods=4).max()
    mdd_ratio = ((roll_peak - close) / (roll_peak + eps)).clip(0.0, 0.45)
    dd_control = (1.0 - 2.0 * mdd_ratio).clip(0.0, 1.0)

    etf_composite = (
        0.30 * ((sharpe_eff + 1.5) / 4.5)
        + 0.25 * (0.60 * ret_20.clip(-0.20, 0.30) * 3.0 + 0.40 * ret_60.clip(-0.30, 0.45) * 1.8 + 0.5 * rotation_accel * 3.0)
        + 0.20 * trend_align
        + 0.15 * dd_control
        + 0.10 * amt_exp.clip(-0.5, 1.5)
    )

    e_med = etf_composite.rolling(w * 2, min_periods=4).median().fillna(etf_composite)
    e_mad = (etf_composite - e_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((etf_composite - e_med) / (1.4826 * e_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.26, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.12, index=df_bars.index, dtype=float)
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
