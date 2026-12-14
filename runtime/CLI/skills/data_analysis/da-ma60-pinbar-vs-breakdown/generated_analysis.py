import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """均线结构·MA60 单针探底插针 vs 反抽不过有效跌破鉴别算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    ma_len = max(20, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    o_raw = pd.to_numeric(df_bars["open"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))
    open_p = o_raw.clip(lower=low, upper=high)
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    ma_anchor = close.rolling(ma_len, min_periods=5).mean()
    bar_rng = (high - low).clip(lower=close * 1e-4 + eps)

    # 1) 单针探底洗盘吸收强度: 均线附近长下影线收回 Close >= 0.985 * MA60 + 波幅收敛蓄势比
    lower_shadow = ((np.minimum(open_p, close) - low).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    support_touch = np.exp(-(((low / (ma_anchor + eps)) - 0.995) ** 2) / (2.0 * (0.045 ** 2)))
    pinbar_absorb = lower_shadow * (0.45 + 0.55 * support_touch) * (close >= 0.982 * ma_anchor).astype(float)

    # 2) 反抽不过有效破位张力: 偏离均线张力 × ATR 快慢波幅压缩蓄势比 (捕捉破位/反抽前的波幅拐点)
    atr_fast = bar_rng.rolling(max(3, w // 3), min_periods=2).mean()
    atr_slow = bar_rng.rolling(ma_len, min_periods=5).mean()
    atr_squeeze = (atr_slow / (atr_fast + eps)).clip(0.35, 3.2)
    ma_dev_tension = ((close - ma_anchor).abs() / (atr_fast + eps)).clip(0.0, 4.0)
    below_ma = (close < 0.995 * ma_anchor).rolling(3, min_periods=1).mean()
    failed_retest = (high.rolling(3, min_periods=1).max() <= 1.008 * ma_anchor).astype(float)
    vol_confirm = ((lv_clean - lv_med).clip(-1.0, 2.0) * 0.20 + 1.0)
    breakdown_force = (0.45 * below_ma * (0.4 + 0.6 * failed_retest) + 0.55 * (ma_dev_tension / 2.5)) * atr_squeeze

    # 综合关键支撑位博弈拐点强度 (单针洗盘反转张力 + 有效破位蓄势张力)
    pivot_intensity = (0.42 * pinbar_absorb * atr_squeeze + 0.58 * breakdown_force) * vol_confirm
    p_med = pivot_intensity.rolling(w * 2, min_periods=4).median().fillna(pivot_intensity)
    p_mad = (pivot_intensity - p_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((pivot_intensity - p_med) / (1.4826 * p_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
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
