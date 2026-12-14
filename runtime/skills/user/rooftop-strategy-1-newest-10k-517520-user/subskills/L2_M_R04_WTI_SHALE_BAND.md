# L2 算子子 Skill · 原油边际生产成本带与通胀反噬三段论 (M_R04)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R04_WTI_SHALE_BAND`
- **核心职责摘要**: 以滚动边际生产成本归一化油价，区分页岩油成本底、补库突破波段（挂硬止损）与高油价反噬宽基股指三个区间。

## 触发判据与边界条件

```text
Cost_Ratio <= 1.06 (底仓带) | [1.08, 1.28) & >=MA20 (顺势波段) | >= 1.28 (通胀反噬止盈带)
```

## 绑定确定性 量化算子 算子函数 (`calc_wti_three_band_regime`)

```python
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
```

