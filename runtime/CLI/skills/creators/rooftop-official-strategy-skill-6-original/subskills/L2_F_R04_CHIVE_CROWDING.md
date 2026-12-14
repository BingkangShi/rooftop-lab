# L2 算子子 Skill · 散户五级韭菜拥挤度指数与宽基ETF放量指纹 (F_R04)

- **所属投研体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_F_R04_CHIVE_CROWDING`
- **核心职责摘要**: 量化散户情绪亢奋度并防范分母EPS萎缩型价值陷阱（越跌PE越贵），对账国家队宽基5倍放量托底指纹。

## 触发判据与边界条件

```text
Chive_L1_L2_Pct >= 72% (Overcrowded Sell) | <= 40% & ETF_Vol_Ratio >= 5.0 (Bottom Buy)
```

## 绑定确定性量化算子函数 (`calc_chive_crowding_and_etf_fingerprint`)

```python
def calc_chive_crowding_and_etf_fingerprint(ret_10d_pct: float, turnover_ratio_15d: float, broad_etf_vol_ratio_15d: float, official_signal: bool = False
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
```

