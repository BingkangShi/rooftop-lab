"""Deterministic Strategy Operators for 天台官方投研 (official_macro) — Strictly Scale-Invariant & PIT."""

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
