import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """Agent Chat 验证合成截面多因子评分矩阵 (窗口=10日, 严格因果 <= t)."""
    eps = 1e-8

    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    ret_1d = close_df.pct_change(1).fillna(0.0)
    vol_w = ret_1d.rolling(10, min_periods=5).std().clip(lower=1e-4)

    # 风险调整趋势动量项
    mom_term = _cs_z(close_df.pct_change(10) / (vol_w + eps))
    # 短期偏离均值回归项
    ma_short = close_df.rolling(max(5, 10 // 2), min_periods=3).mean()
    rev_term = _cs_z(-(close_df - ma_short) / (ma_short + eps))
    # 特质低波稳健项
    lowvol_term = _cs_z(-vol_w)
    # 换手拥挤度与流动性质量修正项
    vol_crowd = np.log1p((vol_df.rolling(5, min_periods=2).mean() / (vol_df.rolling(10, min_periods=5).mean() + eps)).clip(0.0, 15.0))
    crowd_pen = _cs_z(-vol_crowd)

    raw = (0.25 * mom_term) + (0.20 * rev_term) + (0.25 * lowvol_term) + (0.25 * crowd_pen)
    return _cs_z(raw).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
