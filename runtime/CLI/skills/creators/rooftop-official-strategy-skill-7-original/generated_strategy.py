import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式7：财报基本面 · 三级排雷淘汰树 (S1剔除后40%最大回撤脆弱标的 -> S2剔除前25%投机振幅拥挤标的 -> S3按45日索提诺比率配权, original 稳健基线参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.90))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.32))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)

    # Stage 1: 资产负债脆弱性红线 — 剔除截面60日最大回撤与下行半标准差最差的后40%标的
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    cur_dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    max_dd_60 = cur_dd_60.rolling(60, min_periods=8).max().fillna(cur_dd_60)
    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_std = np.sqrt(down_sq.rolling(45, min_periods=6).mean() + 1e-6)
    safety_score = -(0.60 * max_dd_60.rank(axis=1, pct=True) + 0.40 * down_std.rank(axis=1, pct=True))
    stage1_survive = (safety_score.rank(axis=1, pct=True) > 0.40).astype(float)

    # Stage 2: 投机拥挤淘汰门 — 剔除20日振幅扩张与长上影投机度最高的前25%标的
    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    amp_20 = (bar_rng / (close_df + eps)).rolling(20, min_periods=4).mean()
    wick_20 = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(15, min_periods=3).mean()
    spec_crowd = 0.65 * amp_20.rank(axis=1, pct=True) + 0.35 * wick_20.rank(axis=1, pct=True)
    stage2_survive = (spec_crowd.rank(axis=1, pct=True) <= 0.75).astype(float)

    survivors = stage1_survive * stage2_survive
    no_surv = (survivors.sum(axis=1) < 0.5).astype(float)
    eff_survivors = survivors + stage1_survive.mul(no_surv, axis=0)

    # Stage 3: 幸存优质标的按 45 日索提诺比率 (Sortino Ratio) 纪律配权
    mean_ret = ret_1d.rolling(45, min_periods=6).mean().fillna(0.0)
    sortino = (mean_ret / (down_std + 0.0025)).clip(lower=-1.0, upper=3.5)
    pos_sortino = (sortino.clip(lower=0.0) + 0.05 * (mean_ret > -0.0005).astype(float))

    roll_pk_20 = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk_20 - close_df) / (roll_pk_20 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (eff_survivors * (pos_sortino ** 1.35) * stop_gate).clip(lower=0.0).fillna(0.0)
    pos_ratio = ((eff_survivors > 0.5) & (sortino > 0.0)).mean(axis=1).fillna(0.4)
    target_gross = (0.62 + 0.38 * (pos_ratio * 2.0).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
