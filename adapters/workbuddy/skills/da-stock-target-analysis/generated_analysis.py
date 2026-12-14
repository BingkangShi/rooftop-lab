import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """A股个股五步质量-动量-低波-回撤护垫-量能确认复合因果时序诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_slow = max(20, w * 3 if w <= 25 else w * 2)
    w_fast = max(3, w // 4)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    o_col = df_bars["open"] if "open" in df_bars.columns else c_raw
    o_raw = pd.to_numeric(o_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_col = df_bars["volume"] if "volume" in df_bars.columns else pd.Series(1.0, index=df_bars.index)
    v_raw = pd.to_numeric(v_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    # 因果滚动 3.5×MAD 抗尖峰清洗 (防止孤立脏数据尖峰污染分位数与标准差)
    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.2 * (1.4826 * c_mad + eps), c_med + 4.2 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.2 * (1.4826 * c_mad + eps), c_med + 4.2 * (1.4826 * c_mad + eps))))
    open_p = o_raw.clip(lower=low, upper=high)

    ret = close.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    # 1) 稳健复利路径效率 (Quality Compounder Efficiency Proxy)
    net_move = (close - close.shift(w).fillna(close)).abs()
    path_sum = close.diff(1).abs().fillna(0.0).rolling(w, min_periods=3).sum()
    ker_quality = (net_move / (path_sum + eps)).clip(0.0, 1.0)

    # 2) 风险调整收益与下行半波动控制 (Sortino / Return-Risk Efficiency)
    mom_w = ret_clean.rolling(w, min_periods=3).sum()
    down_semi = np.sqrt((ret_clean.clip(upper=0.0) ** 2).rolling(w, min_periods=3).mean() + 1e-6)
    sortino_like = (mom_w / (down_semi * np.sqrt(float(w)) + 1e-4)).clip(-3.0, 3.5)

    # 3) 估值通道安全边际代理 (相对慢速均线偏离不过度透支且守住中期支撑)
    ma_fast = close.rolling(w, min_periods=3).mean()
    ma_slow = close.rolling(w_slow, min_periods=5).mean()
    stretch = (close - ma_slow) / (ma_slow + eps)
    valuation_band = np.exp(-((stretch - 0.035) ** 2) / (2.0 * (0.11 ** 2)))
    trend_struct = ((close >= 0.99 * ma_fast).astype(float) * 0.5 + (ma_fast >= 0.99 * ma_slow).astype(float) * 0.5)

    # 4) 滚动回撤安全护垫 (Balance-Sheet / Drawdown Safety Cushion)
    roll_peak = high.rolling(w_slow, min_periods=4).max()
    dd_ratio = ((roll_peak - close) / (roll_peak + eps)).clip(0.0, 0.50)
    safety_cushion = (1.0 - 2.2 * dd_ratio).clip(0.0, 1.0)

    # 5) 机构量能温和共振与高位长上影诱多排雷
    vol_expansion = (lv_clean.rolling(w_fast, min_periods=2).mean() - lv_med).clip(-1.2, 1.8)
    bar_rng = (high - low).clip(lower=close * 1e-4 + eps)
    upper_wick = ((high - np.maximum(open_p, close)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()

    composite = (
        0.25 * ker_quality
        + 0.20 * safety_cushion
        + 0.20 * valuation_band
        + 0.35 * (0.45 * ((sortino_like + 1.5) / 4.5) + 0.35 * trend_struct + 0.20 * vol_expansion.clip(0.0, 1.2))
        - 0.18 * upper_wick
    )

    s_med = composite.rolling(w * 2, min_periods=4).median().fillna(composite)
    s_mad = (composite - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((composite - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.25, index=df_bars.index, dtype=float)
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
