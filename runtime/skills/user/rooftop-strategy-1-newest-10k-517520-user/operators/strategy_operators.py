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


def calc_initial_portfolio_handoff_state(
    step_index: int,
    target_total_weight: float,
    gold_stock_stop_triggered: bool = False,
    initial_capital_cny: float = 10000.0,
    initial_gold_etf_cny: float = 2000.0,
    handoff_bars: int = 12,
) -> dict:
    """Deterministic causal handoff from Day-0 user holding (10,000 CNY = 2,000 CNY 517520 [20%] + 8,000 CNY Cash [80%])."""
    cap = max(initial_capital_cny, 1.0)
    init_gold_w = round(min(0.95, max(0.0, initial_gold_etf_cny / cap)), 4)
    init_cash_w = round(1.0 - init_gold_w, 4)
    alpha = round(min(1.0, max(0.0, float(step_index) / float(max(handoff_bars, 1)))), 4)
    guarded_init_gold_w = round(init_gold_w * (0.15 if gold_stock_stop_triggered else 1.0), 4)
    blended_gross_w = round((1.0 - alpha) * guarded_init_gold_w + alpha * target_total_weight, 4)
    return {
        "initial_capital_cny": round(cap, 2),
        "initial_gold_etf_symbol": "517520",
        "initial_gold_etf_weight": init_gold_w,
        "initial_cash_weight": init_cash_w,
        "handoff_alpha": alpha,
        "blended_gross_exposure": blended_gross_w,
        "remaining_cash_weight": round(max(0.0, 1.0 - blended_gross_w), 4),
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
    """策略范式1：宏观跨资产 · 多周期风险调整动量 + 量能突破确认 + 120日截面离散度情景记忆调权 (newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.94))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.36))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    rvol_m = ret_1d.rolling(14, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    rvol_s = ret_1d.rolling(43, min_periods=8).std().clip(lower=0.004).fillna(0.015)

    # 1) 多周期夏普式趋势动量评分 (7d / 14d / 43d)
    s_fast = close_df.pct_change(7).fillna(0.0) / (rvol_m * np.sqrt(7.0) + eps)
    s_mid = close_df.pct_change(14).fillna(0.0) / (rvol_m * np.sqrt(14.0) + eps)
    s_slow = close_df.pct_change(43).fillna(0.0) / (rvol_s * np.sqrt(43.0) + eps)
    accel_term = (s_fast - s_mid).clip(lower=0.0, upper=1.8) * 0.24
    trend_sharpe = (0.34 * s_fast + 0.41 * s_mid + 0.25 * s_slow + accel_term).clip(lower=-2.0, upper=3.5)

    # 2) 量能突破确认与抛物线过热锁利门控
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_25 = vol_df.rolling(25, min_periods=5).mean()
    vol_confirm = (0.75 + 0.35 * (vol_5 / (vol_25 + eps)).clip(0.4, 2.2)).clip(0.75, 1.50)

    ma_slow = close_df.rolling(43, min_periods=8).mean()
    stretch = (close_df - ma_slow) / (ma_slow + eps)
    parabolic_trim = pd.DataFrame(
        np.where(stretch > 0.200, 0.48, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling(14, min_periods=3).max()
    dd_local = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_local >= stop_loss_pct) & (close_df < 0.985 * ma_slow), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) 120日情景记忆：当截面20日收益离散度高于120日滚动中位数时高幂次集中龙头，低离散震荡期降仓平铺
    ret_20 = close_df.pct_change(20).fillna(0.0)
    cs_disp = ret_20.std(axis=1).fillna(0.0)
    disp_med_120 = cs_disp.rolling(120, min_periods=15).median().fillna(cs_disp)
    high_disp_flag = (cs_disp >= disp_med_120).astype(float)

    cs_med = trend_sharpe.median(axis=1)
    pos_edge = trend_sharpe.sub(cs_med * 0.35, axis=0).clip(lower=0.0) + 0.02 * (close_df >= ma_slow).astype(float)
    hi_conv = (pos_edge ** 2.15) / (rvol_m + 0.004)
    lo_conv = (pos_edge ** 1.25) / (rvol_s + 0.005)
    episodic_w = hi_conv.mul(high_disp_flag, axis=0) + lo_conv.mul(1.0 - high_disp_flag, axis=0)
    raw_w = (episodic_w * vol_confirm * parabolic_trim * stop_gate).clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_slow).mean(axis=1).fillna(0.5)
    regime_gross = np.where(high_disp_flag > 0.5, 0.86 + 0.14 * breadth, 0.64 + 0.20 * breadth)
    target_gross = pd.Series(regime_gross, index=close_df.index).clip(0.35, 1.0) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    # 517520 黄金股ETF趋势感知核心底仓锚定 (仅当 517520 在标的面版中且守稳 0.97 * MA60 时激活)
    cols_lookup = {str(c): c for c in close_df.columns}
    gold_anchor_col = cols_lookup.get("517520") if "517520" in cols_lookup else cols_lookup.get("SHSE.517520")
    if gold_anchor_col is not None:
        g_px = close_df[gold_anchor_col]
        g_ma60 = g_px.rolling(60, min_periods=8).mean()
        g_pk20 = g_px.rolling(20, min_periods=3).max()
        g_dd20 = (g_pk20 - g_px) / (g_pk20 + eps)
        g_ok = ((g_px >= 0.97 * g_ma60) & (g_dd20 < stop_loss_pct)).astype(float)
        g_floor = 0.170 * g_ok
        cur_gw = weights[gold_anchor_col]
        new_gw = np.minimum(target_gross, np.maximum(cur_gw, g_floor))
        other_cols = [c for c in close_df.columns if c != gold_anchor_col]
        if other_cols:
            other_sum = weights[other_cols].sum(axis=1)
            rem_cap = (target_gross - new_gw).clip(lower=0.0)
            other_scale = pd.Series(
                np.where(other_sum > rem_cap, rem_cap / (other_sum + eps), 1.0),
                index=close_df.index,
            )
            weights[other_cols] = weights[other_cols].mul(other_scale, axis=0)
        weights[gold_anchor_col] = new_gw

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
