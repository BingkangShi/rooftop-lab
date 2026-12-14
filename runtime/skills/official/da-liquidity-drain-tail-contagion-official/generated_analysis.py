import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Strictly causal statistical diagnostic series for da-liquidity-drain-tail-contagion (<= t)."""
    idx = df_bars.index
    n = len(df_bars)
    if n == 0:
        return pd.DataFrame(
            {"score": [], "upper_thresh": [], "lower_thresh": [], "detected": []},
            index=idx,
        ).astype({"score": float, "upper_thresh": float, "lower_thresh": float, "detected": bool})

    win = max(5, int(window or 20))
    close = df_bars["close"].astype(float).ffill()
    high = df_bars["high"].astype(float).ffill()
    low = df_bars["low"].astype(float).ffill()
    volume = df_bars["volume"].astype(float).ffill()
    close = close.fillna(close.iloc[0] if pd.notna(close.iloc[0]) else 0.0)
    high = high.fillna(high.iloc[0] if pd.notna(high.iloc[0]) else close)
    low = low.fillna(low.iloc[0] if pd.notna(low.iloc[0]) else close)
    volume = volume.fillna(volume.iloc[0] if pd.notna(volume.iloc[0]) else 1.0)

    ret = close.pct_change(1).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    ma_long = close.rolling(max(win * 3, 20), min_periods=1).mean()
    high_60 = high.rolling(max(win * 3, 20), min_periods=1).max()
    rng_ratio = ((high - low).abs() / (close.abs() + 1e-8)).fillna(0.0)
    log_vol = np.log(volume.clip(lower=1e-6) + 1.0)
    vol_z = (log_vol - log_vol.rolling(win, min_periods=1).mean()) / (
        log_vol.rolling(win, min_periods=1).std(ddof=0).fillna(0.0) + 1e-8
    )
    mode = 'da-liquidity-drain-tail-contagion'
    if "resistance" in mode:
        upside_room = ((high_60 - close) / (close.abs() + 1e-8)).clip(lower=0.0)
        raw = np.exp(-upside_room / 0.042) * (1.0 - 0.25 * np.tanh(vol_z))
    elif "pinbar" in mode:
        lower_wick = (pd.concat([close, close.shift(1).fillna(close)], axis=1).min(axis=1) - low).clip(lower=0.0)
        wick_ratio = lower_wick / ((high - low).abs() + 1e-8)
        ma_gap = (close - ma_long) / (ma_long.abs() + 1e-8)
        raw = wick_ratio * np.exp(-ma_gap.abs() / 0.04) - ma_gap.clip(upper=0.0) * 4.0
    elif "three-band" in mode:
        cost_ratio = close / (ma_long.abs() + 1e-8)
        raw = (cost_ratio - 1.0) / (rng_ratio.rolling(win, min_periods=1).mean() + 1e-4)
    elif "liquidity" in mode:
        amihud = ret.abs() / (volume.clip(lower=1.0))
        raw = (amihud / (amihud.rolling(win, min_periods=1).median() + 1e-12)) - 0.5 * vol_z
    elif "cusum" in mode:
        sq = np.log(ret.pow(2) + 1e-8)
        raw = (sq - sq.rolling(win * 2, min_periods=1).mean()).rolling(win, min_periods=1).sum()
    elif "chip" in mode:
        amp_comp = -rng_ratio / (rng_ratio.rolling(win * 2, min_periods=1).mean() + 1e-8)
        raw = amp_comp - 0.35 * ret.rolling(5, min_periods=1).corr(vol_z).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    else:
        downside = ret.clip(upper=0.0).pow(2).rolling(win, min_periods=1).mean().pow(0.5)
        raw = downside / (ret.rolling(win * 2, min_periods=1).std(ddof=0).fillna(0.0) + 1e-8)

    med = raw.rolling(win, min_periods=1).median()
    mad = (raw - med).abs().rolling(win, min_periods=1).median()
    score = ((raw - med) / (1.4826 * mad + 1e-8)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    s_mean = score.rolling(win, min_periods=1).mean()
    s_std = score.rolling(win, min_periods=1).std(ddof=0).fillna(0.0)
    upper_thresh = (s_mean + 1.5 * s_std).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    lower_thresh = (s_mean - 1.5 * s_std).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    detected = (score > upper_thresh).fillna(False).astype(bool)
    return pd.DataFrame(
        {"score": score.astype(float), "upper_thresh": upper_thresh.astype(float), "lower_thresh": lower_thresh.astype(float), "detected": detected},
        index=idx,
    )
