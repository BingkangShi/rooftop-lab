import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式5：财报基本面 · 高信噪比复利成长 (40日考夫曼效率 × 60日正收益胜率一致性 × 机构稳态吸筹惩罚暴量游资, original 稳健基线参数, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.91))))
    single_cap = float(min(0.44, max(0.15, p.get("single_sector_cap", 0.33))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 1) 40日有向考夫曼路径效率系数 KER = max(0, Close - Close_W) / sum(|diff_1|, W)
    pos_disp = (close_df - close_df.shift(40)).clip(lower=0.0).fillna(0.0)
    path_len = close_df.diff(1).abs().rolling(40, min_periods=6).sum()
    ker = (pos_disp / (path_len + eps)).clip(lower=0.0, upper=1.0)

    # 2) 60日日度正收益胜率一致性 (高ROE/现金流白马平稳复利轨迹特征)
    win_consistency = (ret_1d > 0.0).astype(float).rolling(60, min_periods=10).mean().fillna(0.45)

    # 3) 机构稳态吸筹确认：惩罚单日 > 3.20x 均量的题材游资爆炒脉冲
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    spec_spikes = ((vol_df / (vol_20 + eps)) > 3.20).astype(float).rolling(15, min_periods=2).sum().fillna(0.0)
    steady_accum = np.exp(-0.42 * spec_spikes)

    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.004).fillna(0.015)
    ret_ker = close_df.pct_change(40).fillna(0.0).clip(lower=0.0)
    ret_fast = close_df.pct_change(10).fillna(0.0).clip(lower=0.0)
    compounder_quality = (
        (ker + 0.04 * (close_df >= ma_60).astype(float))
        * (win_consistency ** 1.45)
        * steady_accum
        * ((ret_ker + 0.00 * ret_fast + 0.015) / (rvol_30 + 0.004))
    )

    roll_pk = close_df.rolling(25, min_periods=3).max()
    dd_25 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_25 >= stop_loss_pct) & (close_df < 0.98 * ma_60), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    cs_med = compounder_quality.median(axis=1)
    alpha_edge = compounder_quality.sub(cs_med * 0.50, axis=0).clip(lower=0.0)
    raw_w = ((alpha_edge ** 1.90) * stop_gate).clip(lower=0.0).fillna(0.0)

    healthy_frac = (close_df >= 0.99 * ma_60).mean(axis=1).fillna(0.5)
    target_gross = (0.68 + 0.32 * healthy_frac.clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)

    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
