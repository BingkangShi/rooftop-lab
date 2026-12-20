"""Deterministic Strategy Operators for RoofTop官方投研 (official_macro) — Strictly Scale-Invariant & PIT."""

def calc_us10y_three_factor_regime(nominal_10y: float, tips_10y: float, breakeven_10y: float) -> dict:
    implied_breakeven = round(nominal_10y - tips_10y, 4)
    term_premium = round(nominal_10y - tips_10y - breakeven_10y, 4)
    real_plus_tp_share = round((tips_10y + term_premium) / max(nominal_10y, 1e-6), 4)
    tightening_alert = (real_plus_tp_share >= 0.45) and (term_premium >= 0.15)
    return {
        "implied_breakeven": implied_breakeven,
        "term_premium": term_premium,
        "real_plus_tp_share": real_plus_tp_share,
        "tightening_alert": tightening_alert,
    }


def calc_usd_net_liquidity_drain(walcl_bn: float, tga_bn: float, on_rrp_bn: float, prev_net_liq_bn: float) -> dict:
    net_liq_bn = round(walcl_bn - tga_bn - on_rrp_bn, 2)
    delta_pct = round((net_liq_bn - prev_net_liq_bn) / max(abs(prev_net_liq_bn), 1.0) * 100.0, 3)
    rrp_exhausted = (on_rrp_bn / max(walcl_bn, 1.0)) <= 0.03
    triad_squeeze = rrp_exhausted and (delta_pct < -1.0)
    return {
        "net_liquidity_bn": net_liq_bn,
        "delta_pct": delta_pct,
        "rrp_exhausted": rrp_exhausted,
        "triad_squeeze": triad_squeeze,
    }


def calc_gold_cb_floor_and_curve_trigger(
    gold_close: float,
    gold_ma60: float,
    us2y_delta_10d: float,
    spread_10y2y_delta_10d: float,
    etf_flow_delta: float = -1.0,
) -> dict:
    cb_floor_resilience = (etf_flow_delta <= 0) and (gold_close >= 0.985 * gold_ma60)
    curve_bull_steepening = (us2y_delta_10d <= -0.05) and (spread_10y2y_delta_10d >= 0.04)
    signal_score = (0.55 if cb_floor_resilience else 0.0) + (0.45 if curve_bull_steepening else 0.0)
    return {
        "cb_floor_resilience": cb_floor_resilience,
        "curve_bull_steepening": curve_bull_steepening,
        "signal_score": round(signal_score, 3),
    }


def calc_wti_three_band_regime(wti_price: float, ma20: float, marginal_cost: float = 68.0) -> dict:
    cost_ratio = round(wti_price / max(marginal_cost, 1e-6), 3)
    if cost_ratio <= 1.06:
        band, action, eq_impact = "shale_cost_floor", "accumulate_base", "neutral"
    elif 1.08 <= cost_ratio < 1.28 and wti_price >= ma20:
        band, action, eq_impact = "restock_breakout", "hold_with_hard_stop", "mild_headwind"
    elif cost_ratio >= 1.28:
        band, action, eq_impact = "supply_shock_overheat", "take_profit_trim", "equity_compression"
    else:
        band, action, eq_impact = "stop_triggered_neutral", "cut_tactical_keep_base", "neutral"
    return {"cost_ratio": cost_ratio, "band": band, "oil_action": action, "equity_impact": eq_impact}


def calc_semi_three_axes_risk_gate(
    semi_close: float, semi_high_60d: float, semi_ret_20d: float, cloud_ret_20d: float
) -> dict:
    upside_room_pct = round((semi_high_60d - semi_close) / max(semi_close, 1e-6) * 100.0, 2)
    poor_reward_risk = upside_room_pct <= 4.0 and semi_ret_20d > 8.0
    cloud_outperforming = (cloud_ret_20d - semi_ret_20d) >= 2.0
    trigger_three_axes = poor_reward_risk or (cloud_outperforming and semi_ret_20d > 0)
    return {
        "upside_room_pct": upside_room_pct,
        "poor_reward_risk": poor_reward_risk,
        "cloud_outperforming": cloud_outperforming,
        "trigger_three_axes": trigger_three_axes,
    }


def calc_macro_portfolio_allocation(
    tightening_alert: bool, gold_signal: float, semi_risk_alert: bool
) -> dict:
    gold_w = 0.25 if gold_signal >= 0.5 else 0.20
    sector_eq_w = 0.20 if (tightening_alert or semi_risk_alert) else 0.40
    broad_bond_cash_w = round(1.0 - gold_w - sector_eq_w, 4)
    return {
        "gold_weight": gold_w,
        "sector_etf_weight": sector_eq_w,
        "broad_and_bond_cash_weight": broad_bond_cash_w,
        "weights_sum": round(gold_w + sector_eq_w + broad_bond_cash_w, 4),
    }


# --- PARADIGM TARGET WEIGHTS ENTRY ---
import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式3：宏观跨资产 · 确定性三级分层决策树 (L1广度闸门 -> L2突破过滤 -> L3凸性龙头集中与硬止损, newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.97))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.38))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_mid = close_df.rolling(14, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_ref = high_df.rolling(32, min_periods=6).max()

    # Layer 1: 宏观市场广度体制闸门 -> 决定目标总敞口档位 (0.40 / 0.72 / 0.98)
    breadth = (ma_mid >= ma_60).mean(axis=1).fillna(0.5)
    l1_tier = np.where(breadth >= 0.56, 0.98, np.where(breadth >= 0.34, 0.72, 0.40))
    target_gross = pd.Series(l1_tier * (max_gross / 0.98), index=close_df.index).clip(0.25, max_gross)

    # Layer 2: 确定性突破与ATR扩张硬过滤
    tr_pct = ((high_df - low_df).clip(lower=0.0) / (close_df + eps))
    atr_fast = tr_pct.rolling(5, min_periods=2).mean()
    atr_slow = tr_pct.rolling(25, min_periods=5).mean()
    atr_expand = (atr_fast >= 0.88 * atr_slow).astype(float) * 0.45 + 0.55

    l2_pass = (
        (close_df >= ma_mid)
        & (ma_mid >= 0.995 * ma_60)
        & (close_df >= 0.942 * high_ref)
    ).astype(float)

    # 极端熊市兜底：若当日无标的满足硬突破，仅保留相对60日均线最强且未破位的防御种子
    rel_60 = (close_df / (ma_60 + eps)).rank(axis=1, pct=True)
    fallback_seed = ((rel_60 >= 0.80) & (close_df >= 0.975 * ma_60)).astype(float) * 0.25
    no_pass = (l2_pass.sum(axis=1) < 0.5).astype(float)
    effective_gate = l2_pass + fallback_seed.mul(no_pass, axis=0)

    # Layer 3: 凸性龙头幂次集中 (score^2.60) + 15日峰值回撤硬剪枝
    ret_mid = close_df.pct_change(14).fillna(0.0)
    ret_fast = close_df.pct_change(5).fillna(0.0)
    rvol = ret_1d.rolling(14, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    breakout_strength = (
        (ret_mid / (rvol + 0.003)).clip(lower=0.0)
        + 0.35 * (ret_fast / (rvol + 0.003)).clip(lower=0.0)
        + 0.35 * (close_df / (high_ref + eps)).clip(0.0, 1.05)
    ).clip(lower=0.0)

    roll_pk_15 = close_df.rolling(15, min_periods=2).max()
    dd_15 = (roll_pk_15 - close_df) / (roll_pk_15 + eps)
    hard_prune = pd.DataFrame(
        np.where((close_df < 0.963 * roll_pk_15) | (dd_15 >= stop_loss_pct), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = ((breakout_strength ** 2.60) * effective_gate * atr_expand * hard_prune).clip(lower=0.0).fillna(0.0)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
