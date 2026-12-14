import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """60日均线突破因子: ATR20归一化MA60突破强度 × 5D/20D量能共振确认 - 长上影诱多假突破惩罚 (严格因果 <= t)."""
    eps = 1e-8

    def _cs_mad_z(mat: pd.DataFrame) -> pd.DataFrame:
        med = mat.median(axis=1)
        mad = mat.sub(med, axis=0).abs().median(axis=1).fillna(0.0)
        sd_raw = mat.std(axis=1).fillna(0.0)
        scale = np.maximum(1.4826 * mad, 0.5 * sd_raw) + 1e-6
        centered = mat.sub(med, axis=0)
        bound = 3.5 * scale
        clipped = centered.clip(lower=-bound, upper=bound, axis=0).add(med, axis=0)
        mu = clipped.mean(axis=1)
        sd = clipped.std(axis=1).replace(0.0, np.nan)
        return clipped.sub(mu, axis=0).div(sd + eps, axis=0)

    prev_close = close_df.shift(1).fillna(close_df)
    tr_hl = (high_df - low_df).abs()
    tr_hc = (high_df - prev_close).abs()
    tr_lc = (low_df - prev_close).abs()
    true_range = np.maximum(tr_hl, np.maximum(tr_hc, tr_lc))
    atr_20 = true_range.rolling(20, min_periods=5).mean().clip(lower=close_df.abs() * 1e-4 + eps)

    # L1_01: 60日均线突破强度 (ATR20 波动率归一化) + MA60 中期斜率共振
    ma_60 = close_df.rolling(60, min_periods=15).mean()
    raw_breakout_atr = (close_df - ma_60) / (atr_20 + eps)
    sat_breakout = 4.0 * np.tanh(raw_breakout_atr / 4.0)
    ma60_slope = ((ma_60 - ma_60.shift(10).fillna(ma_60)) / (atr_20 * np.sqrt(10.0) + eps)).clip(-1.5, 1.5)
    support_gate = np.where(close_df >= 0.985 * ma_60, 0.25, -0.45)
    breakout_term = sat_breakout + 0.30 * ma60_slope + support_gate

    # L1_02: 5日/20日温和放量共振确认 & 高位长上影巨量假突破反事实惩罚
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=5).mean()
    log_vol_ratio = np.log((vol_5.clip(lower=0.0) + 1.0) / (vol_20.clip(lower=0.0) + 1.0)).clip(-1.5, 1.8)

    body_top = np.maximum(close_df, prev_close)
    bar_rng = (high_df - low_df).clip(lower=close_df.abs() * 1e-4 + eps)
    upper_shadow = ((high_df - body_top).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    vol_mult = (vol_5 / (vol_20 + eps)).clip(0.2, 4.5)
    fake_break_pen = np.maximum(0.0, upper_shadow - 0.42) * np.maximum(0.0, vol_mult - 1.15)

    z_breakout = _cs_mad_z(breakout_term)
    z_vol = _cs_mad_z(log_vol_ratio).fillna(0.0)
    z_fake = _cs_mad_z(fake_break_pen).clip(lower=0.0, upper=3.0).fillna(0.0)

    composite = z_breakout + 0.45 * z_vol - 0.35 * z_fake
    return _cs_mad_z(composite).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
