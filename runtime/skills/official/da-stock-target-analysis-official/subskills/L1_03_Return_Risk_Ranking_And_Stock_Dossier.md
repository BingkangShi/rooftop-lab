# L1 子技能 03：量价风险收益比评分、综合分层选股排名与单股深度诊断档案（Step 5 & Dossier）

- **所属异构 Skill**：`da-stock-target-analysis`（A股个股五步选股与深度诊断数据分析 Skill）
- **绑定底层算子**：[../operators/stock_target_ops.py](../operators/stock_target_ops.py) 与沙箱算子 [../generated_analysis.py](../generated_analysis.py)

---

## 1. 步骤 5：投资收益弹性、量价趋势与回撤风控合成（`step5_return_risk`，权重 35%）

基本面优良且估值合理的标的仍需量价趋势与回撤风险控制确认，防止陷入左侧长期阴跌。第 5 步基于日频行情序列计算 `return_risk_score`（0–100 分）：

- **多周期动量与年化回报**：`daily_change_pct`、`return_20d_pct`、`return_60d_pct`、`return_120d_pct`、`return_1y_pct`、`annualized_return_pct`。
- **波动与尾部回撤控制**：`annualized_volatility_pct`（年化波动率）、`downside_volatility_pct`（下行半波动率）、`max_drawdown_1y_pct`（近 1 年最大回撤）、`max_drawdown_3y_pct`（近 3 年最大回撤）。
- **风险调整收益效率**：`sharpe_ratio`（夏普比率）与 `calmar_ratio`（卡玛比率）。
- **均线结构与流动性深度**：`ma20`、`ma60`、`avg_amount_20d_yi`（20日日均成交额，亿元）及 `trend_signal`（多头主升 / 均线修复 / 震荡蓄势 / 弱势调整）。

---

## 2. 固定五步加权综合评分与四档入选分层

综合选股得分 `composite_score` 按固定透明权重合成：

$$\text{Composite} = 0.25 \times \text{Profitability} + 0.20 \times \text{Safety} + 0.20 \times \text{Valuation} + 0.35 \times \text{ReturnRisk}$$

根据 `composite_score` 与排雷红旗约束，将全市场候选股划分为四个标准档位（`selection_tier`）：
1. **`核心首选 (Top Tier)`**：基本面高景气、财务零重大红旗、估值性价比突出且量价处于多头健康结构；
2. **`重点配置 (Quality Pick)`**：四维均衡占优的行业核心龙头与稳健成长标的；
3. **`跟踪观察 (Watchlist)`**：具备部分亮点但等待估值消化或右侧趋势确认的观察池标的；
4. **`审慎规避 (Caution)`**：触发多项财务排雷红旗、估值明显透支或下行趋势未止跌标的。

### 支持的全部 10 种排序维度（`--sort-by`）
- `composite`：综合选股得分（默认）
- `profitability`：盈利质量得分（Step 2）
- `safety`：财务排雷安全分（Step 3）
- `valuation`：估值性价比分（Step 4）
- `return_risk`：收益风险趋势分（Step 5）
- `roe`：ROE 净资产收益率
- `deduct_yoy`：扣非净利同比增速
- `return_60d`：60 日涨幅
- `sharpe`：夏普比率
- `max_drawdown`：近 1 年最小回撤控制（按绝对回撤从小到大升序排列）

---

## 3. 单股五步深度诊断档案（`diagnose`）与沙箱因果时序验证

1. **单股深度诊断（`stock_target_ops.py diagnose --symbol <代码或名称>`）**：
   输出包含全市场排名 `global_rank`、行业内排名 `industry_rank`、一句话选股结论 `selection_rationale`、`step1_industry` 至 `step5_return_risk` 完整五步原始指标字典、`green_flags` / `red_flags` 审计清单，以及 `curve_120d` 近 120 交易日归一化走势起止点与极值摘要。
2. **沙箱时序因果算子（[../generated_analysis.py](../generated_analysis.py)）**：
   在「数据处理skill测试」沙箱中，对任意 A 股日频 OHLCV 序列执行严格无未来函数的五维质量-动量-低波-回撤护垫-量能确认时序诊断，检验其在 `T+H` 窗口的统计显著性与 5 级脏数据抗噪稳定性。
