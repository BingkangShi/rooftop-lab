import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式8：财报基本面 · 红利低波防守袖套 + 反事实排雷高弹性突破袖套动态杠铃策略 (original 稳健基线参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.91))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.33))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    rvol_60 = ret_1d.rolling(60, min_periods=10).std().clip(lower=0.003).fillna(0.015)

    # 1) 反事实财务陷阱一票否决：拦截近10日放量跳空破位 (ret_1d < -0.040 且 Vol > 1.8*Vol20) 及双均线空头阴跌陷阱
    dist_shock = ((ret_1d < -0.040) & (vol_df > 1.80 * vol_20)).astype(float).rolling(10, min_periods=1).max().fillna(0.0)
    value_trap = ((close_df < 0.94 * ma_60) & (ma_20 < 0.985 * ma_60)).astype(float)
    trap_clean = pd.DataFrame(
        np.where((dist_shock > 0.5) | (value_trap > 0.5), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk_25 = close_df.rolling(25, min_periods=3).max()
    dd_25 = (roll_pk_25 - close_df) / (roll_pk_25 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_25 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 2) 防守红利/低波袖套 (Sleeve A): 低60日波动 + 浅回撤 + 90日稳健正漂移 (聚焦前3防守核心)
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    ret_90 = close_df.pct_change(90).fillna(close_df.pct_change(30).fillna(0.0))
    def_drift_ok = ((ma_60 >= 0.99 * ma_120) & (ret_90 > -0.02)).astype(float) * 0.75 + 0.25
    def_raw = trap_clean * def_drift_ok * (1.0 / (rvol_60 + 0.003)) * np.exp(-3.5 * dd_60)
    def_rank = def_raw.rank(axis=1, method="first", ascending=False)
    def_top = def_raw.where(def_rank <= 3, 0.0)
    def_sleeve = def_top.div(def_top.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 3) 进攻高弹性突破袖套 (Sleeve B): 20日/40日动量 + 量能放大确认 × 反事实陷阱否决 (聚焦前3进攻核心)
    ret_off_f = close_df.pct_change(20).fillna(0.0)
    ret_off_s = close_df.pct_change(40).fillna(ret_off_f)
    vol_ratio = (vol_df.rolling(5, min_periods=2).mean() / (vol_20 + eps)).clip(0.5, 2.3)
    off_raw = (
        trap_clean
        * stop_gate
        * ((0.60 * ret_off_f + 0.40 * ret_off_s).clip(lower=0.0) ** 1.45)
        * vol_ratio
        * (close_df >= ma_20).astype(float)
    )
    off_rank = off_raw.rank(axis=1, method="first", ascending=False)
    off_top = off_raw.where(off_rank <= 3, 0.0)
    off_sleeve = off_top.div(off_top.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 4) 动态杠铃配比：弱广度期 65%红利防守/35%进攻 <-> 强广度期 25%红利防守/75%进攻
    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.5)
    off_mix = (0.32 + (0.72 - 0.32) * ((breadth - 0.35) / 0.30).clip(0.0, 1.0))
    has_off = (off_sleeve.sum(axis=1) > 1e-6).astype(float)
    eff_off_mix = off_mix * has_off

    barbell = def_sleeve.mul(1.0 - eff_off_mix, axis=0) + off_sleeve.mul(eff_off_mix, axis=0)
    target_gross = (0.76 + 0.24 * breadth.clip(0.0, 1.0)) * max_gross

    row_sum = barbell.sum(axis=1)
    norm_w = barbell.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
