"""Deterministic Strategy Operators for 财报基本面 (official_fundamental) — Strictly Scale-Invariant & PIT."""
import math


def calc_fx_restored_core_profit(
    deduct_np: float, prev_deduct_np: float, fx_loss: float = 0.0, prev_q4_deduct_np: float = 1.0
) -> dict:
    restored_np = round(deduct_np + fx_loss, 4)
    reported_yoy = round((deduct_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    restored_yoy = round((restored_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    two_quarter_deterioration = (prev_q4_deduct_np <= 0) and (restored_yoy < 0)
    fx_false_drop = (reported_yoy < -15.0) and (restored_yoy > 10.0) and (not two_quarter_deterioration)
    return {
        "restored_np": restored_np,
        "reported_yoy_pct": reported_yoy,
        "restored_yoy_pct": restored_yoy,
        "fx_false_drop": fx_false_drop,
        "two_quarter_deterioration": two_quarter_deterioration,
    }


def calc_forward_pe_implied_years(
    market_cap: float, current_annual_profit: float, cap_pe: float, cagr_assumed: float = 0.35
) -> dict:
    required_profit = round(market_cap / max(cap_pe, 1.0), 4)
    current_pe = round(market_cap / max(current_annual_profit, 1e-6), 2)
    ratio = max(required_profit / max(current_annual_profit, 1e-6), 0.1)
    implied_years = round(math.log(ratio) / math.log(1.0 + max(cagr_assumed, 0.05)), 2) if ratio > 1.0 else 0.0
    overdraft_alert = (implied_years >= 2.5) or (current_pe >= cap_pe * 1.45)
    return {
        "current_pe": current_pe,
        "cap_pe": cap_pe,
        "required_profit": required_profit,
        "implied_years": implied_years,
        "overdraft_alert": overdraft_alert,
    }


def calc_inventory_prepaid_forensic_score(
    inv_days_delta_pct: float, prepaid_ratio_delta_pct: float, ocf_to_np: float, is_upstream_fab_or_chip: bool
) -> dict:
    supply_chain_lock_bull = is_upstream_fab_or_chip and (prepaid_ratio_delta_pct >= 20.0) and (ocf_to_np >= 0.75)
    channel_stuffing_landmine = (not is_upstream_fab_or_chip) and (inv_days_delta_pct >= 12.0) and (ocf_to_np < 0.70)
    return {
        "supply_chain_lock_bull": supply_chain_lock_bull,
        "channel_stuffing_landmine": channel_stuffing_landmine,
        "ocf_to_np": round(ocf_to_np, 3),
    }


def calc_chive_crowding_and_etf_fingerprint(
    ret_10d_pct: float, turnover_ratio_15d: float, broad_etf_vol_ratio_15d: float, official_signal: bool = False
) -> dict:
    chive_l1_l2_pct = min(92.0, max(20.0, round(45.0 + 1.8 * ret_10d_pct + 12.0 * (turnover_ratio_15d - 1.0), 1)))
    overcrowded_sell = chive_l1_l2_pct >= 72.0
    washed_out_buy = chive_l1_l2_pct <= 40.0
    national_team_score = (
        (1 if official_signal else 0)
        + (1 if broad_etf_vol_ratio_15d >= 5.0 else 0)
        + (1 if ret_10d_pct <= -4.0 else 0)
    )
    return {
        "chive_l1_l2_pct": chive_l1_l2_pct,
        "overcrowded_sell": overcrowded_sell,
        "washed_out_buy": washed_out_buy,
        "national_team_fingerprint_score": national_team_score,
    }


def calc_dividend_channel_and_barbell_weights(
    div_channel_pos: float, tech_val_percentile: float, chive_pct: float
) -> dict:
    channel_pos = round(max(0.0, min(1.0, div_channel_pos)), 3)
    div_cheap = channel_pos <= 0.25
    tech_overheated = (tech_val_percentile >= 0.80) or (chive_pct >= 72.0)
    if div_cheap and tech_overheated:
        div_w, tech_w, regime = 0.70, 0.30, "defensive_dividend_overweight"
    elif (not div_cheap) and (tech_val_percentile <= 0.35) and (chive_pct <= 42.0):
        div_w, tech_w, regime = 0.30, 0.70, "offensive_tech_overweight"
    else:
        div_w, tech_w, regime = 0.50, 0.50, "balanced_barbell"
    return {
        "channel_pos": channel_pos,
        "div_cheap": div_cheap,
        "tech_overheated": tech_overheated,
        "dividend_weight": div_w,
        "tech_weight": tech_w,
        "regime": regime,
    }


def calc_cyclical_and_bank_valuation_gate(
    forward_pe: float,
    stock_vs_gold_spread_20d: float,
    bank_npl_2q_down: bool = False,
    bank_nim_stable: bool = False,
    bank_rev_2q_pos: bool = False,
) -> dict:
    miner_undervalued = (forward_pe < 10.2) and (stock_vs_gold_spread_20d <= 2.0)
    miner_overheated = (forward_pe > 12.2) and (stock_vs_gold_spread_20d >= 8.0)
    bank_true_reversal = bank_npl_2q_down and bank_nim_stable and bank_rev_2q_pos
    return {
        "zijin_undervalued": miner_undervalued,
        "zijin_overheated": miner_overheated,
        "bank_true_reversal": bank_true_reversal,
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
    """策略范式7：财报基本面 · 三级排雷淘汰树 (S1剔除后40%最大回撤脆弱标的 -> S2剔除前25%投机振幅拥挤标的 -> S3按32日索提诺比率配权, newest 敏捷演进参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.93))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)

    # Stage 1: 资产负债脆弱性红线 — 剔除截面60日最大回撤与下行半标准差最差的后40%标的
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    cur_dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    max_dd_60 = cur_dd_60.rolling(60, min_periods=8).max().fillna(cur_dd_60)
    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_std = np.sqrt(down_sq.rolling(32, min_periods=6).mean() + 1e-6)
    safety_score = -(0.60 * max_dd_60.rank(axis=1, pct=True) + 0.40 * down_std.rank(axis=1, pct=True))
    stage1_survive = (safety_score.rank(axis=1, pct=True) > 0.42).astype(float)

    # Stage 2: 投机拥挤淘汰门 — 剔除20日振幅扩张与长上影投机度最高的前25%标的
    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    amp_20 = (bar_rng / (close_df + eps)).rolling(20, min_periods=4).mean()
    wick_20 = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(15, min_periods=3).mean()
    spec_crowd = 0.65 * amp_20.rank(axis=1, pct=True) + 0.35 * wick_20.rank(axis=1, pct=True)
    stage2_survive = (spec_crowd.rank(axis=1, pct=True) <= 0.73).astype(float)

    survivors = stage1_survive * stage2_survive
    no_surv = (survivors.sum(axis=1) < 0.5).astype(float)
    eff_survivors = survivors + stage1_survive.mul(no_surv, axis=0)

    # Stage 3: 幸存优质标的按 32 日索提诺比率 (Sortino Ratio) 纪律配权
    mean_ret = ret_1d.rolling(32, min_periods=6).mean().fillna(0.0)
    sortino = (mean_ret / (down_std + 0.0025)).clip(lower=-1.0, upper=3.5)
    pos_sortino = (sortino.clip(lower=0.0) + 0.05 * (mean_ret > -0.0005).astype(float))

    roll_pk_20 = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk_20 - close_df) / (roll_pk_20 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (eff_survivors * (pos_sortino ** 1.65) * stop_gate).clip(lower=0.0).fillna(0.0)
    pos_ratio = ((eff_survivors > 0.5) & (sortino > 0.0)).mean(axis=1).fillna(0.4)
    target_gross = (0.62 + 0.38 * (pos_ratio * 2.0).clip(0.0, 1.0)) * max_gross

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
        g_floor = 0.150 * g_ok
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
