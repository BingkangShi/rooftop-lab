# L1 子技能 03：赛道与全市场 ETF 7 维优选排序器与单标的深度体检

- **所属异构 Skill**：`da-etf-target-analysis`（A股ETF赛道景气度与七维优选数据分析 Skill）
- **绑定底层算子**：[../operators/etf_target_ops.py](../operators/etf_target_ops.py) 与沙箱算子 [../generated_analysis.py](../generated_analysis.py)

---

## 1. 同一赛道内为何必须优选 ETF 工具？

同一主题赛道下往往存在多只跟踪相近指数的 ETF，但在 **场内流动性深度（买卖盘冲击成本）、风险收益效率（夏普/卡玛比率）、跟踪回撤控制与均线技术位置** 上差异巨大。本模块通过四维子分合成每只 ETF 的 `etf_score`（0–100 分）：

- `momentum_score`：多周期趋势动量得分；
- `risk_efficiency_score`：夏普比率、卡玛比率与波动回撤效率得分；
- `liquidity_flow_score`：20 日日均成交额（`avg_amount_20d_yi`）与 5D/20D 放量活跃度得分（避免买入日成交额极低、滑点巨大的僵尸迷你品种）；
- `trend_structure_score`：`MA20` / `MA60` 多头排列、均线乖离率 `ma20_bias_pct` 与 `RSI(14)` 健康度得分。

---

## 2. 完整保留的 7 大 ETF 优选排序维度（`--sort-by`）

100% 对应原投资标的分析工作台的全部 7 种排序模式（既可跨全市场 51+ 只 ETF 全局排序，也可通过 `--track <track_id_or_name>` 限定在单一赛道内排序）：

| 排序参数 (`--sort-by`) | 对应底层指标字段 | 排序方向与投研适用场景 |
| :--- | :--- | :--- |
| **`composite`** *(默认)* | `etf_score` | **降序** · 动量、夏普效率、流动性与均线结构四维均衡优选 |
| **`return_20d`** | `return_20d_pct` | **降序** · 捕捉近 1 个月最强波段领涨先锋 ETF |
| **`return_60d`** | `return_60d_pct` | **降序** · 筛选季度级别趋势确立的中期主线 ETF |
| **`return_1y`** | `return_1y_pct` | **降序** · 检视年度长牛品种与高景气延续性 |
| **`sharpe`** | `sharpe_ratio` | **降序** · 优选单位波动风险回报比最高的稳健高效品种 |
| **`amount_20d`** | `avg_amount_20d_yi` | **降序** · 大资金配置首选高成交额、低冲击成本的核心旗舰 ETF |
| **`max_drawdown`** | `max_drawdown_1y_pct` | **按绝对值升序** · 防守底仓首选近 1 年回撤最小、抗跌性最强的低波红利/宽基 ETF |

---

## 3. 技术趋势状态分类与沙箱因果时序验证

1. **技术趋势状态标签（`trend_status`）**：
   - `均线多头 (站上MA20/60)`：`above_ma20 == true` 且 `above_ma60 == true`；
   - `短线修复 (站上MA20)`：`above_ma20 == true` 但尚未站稳 `MA60`；
   - `均线下方蓄势`：位于 `MA20` 下方，结合 `rsi_14` 观察是否进入超卖企稳区。
2. **单标的深度体检（`etf_target_ops.py diagnose --symbol 512800`）**：
   返回该 ETF 的全局排名 `global_rank`、赛道内排名 `track_rank`、所属赛道景气背景、完整收益率/波动率/回撤/成交额/量比/均线乖离指标以及 120 日归一化曲线统计。
3. **沙箱时序因果算子（[../generated_analysis.py](../generated_analysis.py)）**：
   在「数据处理skill测试」沙箱中，以严格因果滚动窗口合成 ETF 七维量价动量、滚动夏普、换手流动性与回撤稳定度检验统计量，验证无未来函数与抗脏数据能力。
