# L2 算子子 Skill · 上游矿产10-12x动态PE通道与银行反转三信号门 (F_R06)

- **所属创作者体系**: `财报基本面`
- **节点层级标识**: `L2_F_R06_CYCLICAL_BANK_GATE`
- **核心职责摘要**: 结合<=t_0商品均价与产量指引锚定矿产资源10-12倍前瞻PE区间，并要求商业银行不良率、净息差、营收连续两季改善方可确认反转。

## 触发判据与边界条件

```text
Forward_PE < 10.2 & Spread <= 2% (Buy) | Forward_PE > 12.2 & Spread >= 8% (Trim) | Bank 3 Signals
```

## 绑定确定性 量化算子 算子函数 (`calc_cyclical_and_bank_valuation_gate`)

```python
def calc_cyclical_and_bank_valuation_gate(forward_pe: float,
    stock_vs_gold_spread_20d: float,
    bank_npl_2q_down: bool = False,
    bank_nim_stable: bool = False,
    bank_rev_2q_pos: bool = False,
) -> dict:
    miner_undervalued = (forward_pe < 10.2) and (stock_vs_gold_spread_20d <= 2.0)
    miner_overheated = (forward_pe > 12.2) and (stock_vs_gold_spread_20d >= 8.0)
    bank_true_reversal = bank_npl_2q_down and bank_nim_stable and bank_rev_2q_pos
    return {
        "zijin_undervalued": miner_undervalued,
        "zijin_overheated": miner_overheated,
        "bank_true_reversal": bank_true_reversal,
    }
```

## 用户域初始底仓绑定（`517520` 黄金股ETF永赢 · `¥2,000 / 20.0%`）

- `t = 0` 账户起点总资金 `¥10,000` 中已持有 `¥2,000`（`20.0%` 权重）的 `517520` 黄金股ETF永赢与 `¥8,000`（`80.0%` 权重）现金，由本算子节点按 `skill-8-newest` 确定性规则承接后续加减仓与波段硬止损。
