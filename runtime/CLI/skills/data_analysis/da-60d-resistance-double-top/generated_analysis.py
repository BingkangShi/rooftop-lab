import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """量价结构·60日密集成交压力区与双头量价背离诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_res = max(20, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    o_raw = pd.to_numeric(df_bars["open"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    # 因果滚动 3.5×MAD 抗尖峰清洗 (防脏数据孤立尖峰扭曲压力区与分位数)
    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    spread_med = (h_raw - c_raw).clip(lower=0.0).rolling(w, min_periods=1).median().fillna(0.0)
    high = np.maximum(close, h_raw.clip(upper=c_med + 4.2 * (1.4826 * c_mad + eps) + spread_med))
    low = l_raw.clip(upper=close, lower=np.maximum(eps, c_med - 4.2 * (1.4826 * c_mad + eps)))
    open_p = o_raw.clip(lower=low, upper=high)
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    log_v_clean = log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    # 1) 距滚动密集成交压力区百分比空间 Upside_Room_Pct = (High_W - Close) / Close
    prev_high_w = high.rolling(w_res, min_periods=5).max()
    upside_room_pct = ((prev_high_w - close) / (close + eps)).clip(lower=0.0, upper=0.60)
    resistance_proximity = np.exp(-upside_room_pct / 0.042)

    # 2) 双头量价背离: 逼近前高阻力 (<4%) 且对数量能相对峰值回落 + 上影线受阻 + ATR 张力蓄势
    lv_fast = log_v_clean.rolling(max(3, w // 4), min_periods=2).mean()
    lv_peak = lv_fast.rolling(w_res, min_periods=5).max()
    vol_shrink_div = (lv_peak - lv_fast).clip(lower=0.0, upper=2.5)

    bar_rng = (high - low).clip(lower=close * 1e-4 + eps)
    upper_wick = ((high - np.maximum(open_p, close)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    atr_fast = bar_rng.rolling(max(3, w // 4), min_periods=2).mean()
    atr_slow = bar_rng.rolling(w, min_periods=4).mean()
    atr_tension = (atr_fast / (atr_slow + eps)).clip(0.4, 2.8)

    raw_hazard = (0.48 * resistance_proximity * (0.55 + 0.45 * vol_shrink_div) + 0.27 * upper_wick + 0.25 * (atr_tension - 0.85))
    r_med = raw_hazard.rolling(w * 2, min_periods=4).median().fillna(raw_hazard)
    r_mad = (raw_hazard - r_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    z_score = ((raw_hazard - r_med) / (1.4826 * r_mad + 1e-5)).clip(-3.5, 4.5)
    score = z_score.where(has_var, 0.0).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.28, index=df_bars.index, dtype=float)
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
