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
    """策略范式2：宏观跨资产 · 看多/看空多角色辩论共识 + 全天候下行半波动风险平价配权 (newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.93))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_mid = close_df.rolling(14, min_periods=4).mean()
    ma_slow = close_df.rolling(43, min_periods=8).mean()
    ret_mid = close_df.pct_change(14).fillna(0.0)
    ret_slow = close_df.pct_change(43).fillna(ret_mid)

    # 1) Bull Agent: 中期均线多头排列 + 趋势动量确认 + OBV能量潮资金净流入斜率
    ma_align = (
        0.38 * (close_df > ma_mid).astype(float)
        + 0.32 * (ma_mid > ma_slow).astype(float)
        + ((0.60 * ret_mid + 0.40 * ret_slow) * 3.8).clip(lower=-0.25, upper=0.95)
    )
    signed_vol = np.sign(ret_1d) * vol_df
    obv_slope = (
        signed_vol.rolling(14, min_periods=4).sum()
        / (vol_df.rolling(14, min_periods=4).sum() + eps)
    ).clip(lower=-0.5, upper=0.8)
    bull_score = ((ma_align + 0.42 * obv_slope) * (ret_slow > -0.01).astype(float)).clip(lower=0.0, upper=2.2)

    # 2) Bear Agent Veto: 10日RSI过热 + 40日前高长上影受阻 + 连续放量下跌一票否决
    gain = ret_1d.clip(lower=0.0).rolling(10, min_periods=3).mean()
    loss = (-ret_1d.clip(upper=0.0)).rolling(10, min_periods=3).mean()
    rsi = 100.0 - (100.0 / (1.0 + gain / (loss + eps)))
    rsi_overheat = ((rsi - 73.0) / 18.0).clip(lower=0.0, upper=1.2)

    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    upper_wick = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    high_40 = high_df.rolling(40, min_periods=6).max()
    wick_reject = np.where((close_df >= 0.965 * high_40) & (upper_wick > 0.50), 0.50, 0.0)

    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    vol_drop = ((ret_1d < -0.009) & (vol_df > 1.25 * vol_20)).astype(float).rolling(4, min_periods=1).sum()
    drop_veto = np.where(vol_drop >= 2.0, 0.75, 0.0)

    bear_veto = rsi_overheat + pd.DataFrame(wick_reject + drop_veto, index=close_df.index, columns=close_df.columns)

    # 3) 多空辩论净确信度 + 全天候30日下行半波动率风险平价 (1 / DownsideVol_30^1.25)
    net_debate = (bull_score - 1.18 * bear_veto).clip(lower=0.0)
    cs_q60 = net_debate.quantile(0.55, axis=1)
    consensus = pd.DataFrame(
        np.where((net_debate >= 0.22) & net_debate.ge(cs_q60, axis=0), net_debate, 0.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_vol_30 = np.sqrt(down_sq.rolling(30, min_periods=5).mean() + 1e-6).clip(lower=0.0065)
    inv_down_parity = 1.0 / (down_vol_30 ** 1.25 + 1e-4)

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (inv_down_parity * (consensus ** 1.75) * stop_gate).clip(lower=0.0).fillna(0.0)
    pass_ratio = (consensus > 0.0).mean(axis=1).fillna(0.3)
    target_gross = (0.58 + 0.42 * (pass_ratio * 1.8).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
