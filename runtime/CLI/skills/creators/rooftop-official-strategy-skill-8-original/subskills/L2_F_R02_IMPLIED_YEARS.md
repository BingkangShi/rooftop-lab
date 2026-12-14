# L2 算子子 Skill · 商业模式顶格PE与市值隐含透支年限计算器 (F_R02)

- **所属投研体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_F_R02_IMPLIED_YEARS`
- **核心职责摘要**: 按商业模式匹配顶格PE上限（上游垄断38x、中游制造24x、消费/平台22-25x、周期12x、红利14x），剔除透支未来2.5年以上的标的。

## 触发判据与边界条件

```text
Implied_Years >= 2.5 OR Current_PE >= 1.45 * Cap_PE -> OVERDRAFT_VETO
```

## 绑定确定性量化算子函数 (`calc_forward_pe_implied_years`)

```python
def calc_forward_pe_implied_years(market_cap: float, current_annual_profit: float, cap_pe: float, cagr_assumed: float = 0.35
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
```

