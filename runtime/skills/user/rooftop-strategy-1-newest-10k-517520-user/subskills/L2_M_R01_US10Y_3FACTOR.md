# L2 算子子 Skill · 10Y美债三因子拆解与期限溢价紧缩门 (M_R01)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R01_US10Y_3FACTOR`
- **核心职责摘要**: 当平衡通胀率走平而实际利率与期限溢价主导10Y美债上行时，触发紧缩预警，压降高估值长久期科技敞口。

## 触发判据与边界条件

```text
(TIPS_10Y + Term_Premium) / Nominal_10Y >= 0.45 AND Term_Premium >= 0.15
```

## 绑定确定性 量化算子 算子函数 (`calc_us10y_three_factor_regime`)

```python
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
```

