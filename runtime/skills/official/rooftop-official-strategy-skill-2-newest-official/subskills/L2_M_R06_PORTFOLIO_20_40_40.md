# L2 算子子 Skill · 全天候 20/40/40 跨资产配置与三档成本止损门 (M_R06)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R06_PORTFOLIO_20_40_40`
- **核心职责摘要**: 汇总宏观紧缩、黄金央行底与半导体三板斧信号，动态生成匿名跨资产原型目标权重并绑定波段硬止损。

## 触发判据与边界条件

```text
ALWAYS_ACTIVE: 20% 贵金属 + 40% 行业ETF + 40% 宽基/国债现金
```

## 绑定确定性 量化算子 算子函数 (`calc_macro_portfolio_allocation`)

```python
def calc_macro_portfolio_allocation(tightening_alert: bool, gold_signal: float, semi_risk_alert: bool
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
```

