"""Deterministic L2 Quantitative Factor Operators for 60日均线突破因子 (ma60_breakout)."""
from __future__ import annotations

import math
from typing import Dict, List


FACTOR_FORMULA_EXPR = (
    "0.65 * zscore(winsorize((close - mean(close, 60)) / (std(close, 20) + 0.0001))) "
    "+ 0.35 * zscore(winsorize(mean(volume, 5) / (mean(volume, 20) + 1)))"
)


def calc_ma60_atr_breakout_strength(
    close: float,
    ma60: float,
    atr20: float,
    ma60_prev10: float | None = None,
) -> Dict[str, float | bool]:
    """Compute ATR20-normalized 60-day MA breakout distance and slope alignment."""
    safe_atr = max(float(atr20), abs(float(close)) * 1e-4, 1e-6)
    safe_ma60 = max(float(ma60), 1e-6)
    raw_dist_atr = (float(close) - safe_ma60) / safe_atr
    # Smooth saturation beyond +/- 4 ATR so overextended spikes do not dominate
    saturated_dist = 4.0 * math.tanh(raw_dist_atr / 4.0)
    prev_anchor = float(ma60_prev10) if ma60_prev10 is not None else safe_ma60
    slope_atr = (safe_ma60 - prev_anchor) / (safe_atr * math.sqrt(10.0))
    above_support = float(close) >= 0.985 * safe_ma60
    support_bonus = 0.25 if above_support else -0.45
    strength = saturated_dist + 0.30 * max(-1.5, min(1.5, slope_atr)) + support_bonus
    return {
        "raw_dist_atr": round(raw_dist_atr, 4),
        "slope_atr": round(slope_atr, 4),
        "above_ma60_support": above_support,
        "breakout_strength": round(strength, 4),
    }


def calc_volume_confirm_and_fakebreak_penalty(
    vol_5d: float,
    vol_20d: float,
    high: float,
    low: float,
    close: float,
    prev_close: float,
) -> Dict[str, float | bool]:
    """Evaluate 5D/20D volume expansion confirmation minus upper-shadow fake-breakout penalty."""
    v5 = max(float(vol_5d), 0.0)
    v20 = max(float(vol_20d), 1e-6)
    vol_ratio = min(6.0, max(0.1, v5 / v20))
    log_vol_confirm = max(-1.5, min(1.8, math.log((v5 + 1.0) / (v20 + 1.0))))

    body_top = max(float(close), float(prev_close))
    bar_range = max(float(high) - float(low), abs(float(close)) * 1e-4, 1e-6)
    upper_shadow_ratio = max(0.0, (float(high) - body_top) / bar_range)

    is_fake_break = (upper_shadow_ratio > 0.42) and (vol_ratio > 1.15)
    penalty = max(0.0, upper_shadow_ratio - 0.42) * max(0.0, min(3.0, vol_ratio - 1.15)) * 1.35
    return {
        "vol_ratio_5_20": round(vol_ratio, 4),
        "log_vol_confirm": round(log_vol_confirm, 4),
        "upper_shadow_ratio": round(upper_shadow_ratio, 4),
        "is_fake_breakout": is_fake_break,
        "fake_break_penalty": round(penalty, 4),
    }


def cross_sectional_mad_zscore(values: List[float], mad_clip: float = 3.5) -> List[float]:
    """Apply 3.5-MAD robust winsorization followed by cross-sectional Z-score standardization."""
    if not values:
        return []
    n = len(values)
    ordered = sorted(float(v) for v in values)
    mid = n // 2
    med = ordered[mid] if n % 2 == 1 else 0.5 * (ordered[mid - 1] + ordered[mid])
    abs_dev = sorted(abs(float(v) - med) for v in values)
    mad = abs_dev[mid] if n % 2 == 1 else 0.5 * (abs_dev[mid - 1] + abs_dev[mid])
    mean_raw = sum(float(v) for v in values) / n
    std_raw = math.sqrt(sum((float(v) - mean_raw) ** 2 for v in values) / max(n - 1, 1))
    scale = max(1.4826 * mad, 0.5 * std_raw, 1e-6)
    lo, hi = med - mad_clip * scale, med + mad_clip * scale
    clipped = [min(hi, max(lo, float(v))) for v in values]
    mu = sum(clipped) / n
    sd = max(math.sqrt(sum((x - mu) ** 2 for x in clipped) / max(n - 1, 1)), 1e-6)
    return [round(max(-3.5, min(3.5, (x - mu) / sd)), 5) for x in clipped]
