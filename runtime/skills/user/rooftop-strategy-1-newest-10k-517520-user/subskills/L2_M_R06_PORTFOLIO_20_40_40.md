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

## 用户域初始底仓绑定（`517520` 黄金股ETF永赢 · `¥2,000 / 20.0%`）

- `t = 0` 账户起点总资金 `¥10,000` 中已持有 `¥2,000`（`20.0%` 权重）的 `517520` 黄金股ETF永赢与 `¥8,000`（`80.0%` 权重）现金，由本算子节点按 `skill-1-newest` 确定性规则承接后续加减仓与波段硬止损。
