# L1 子技能 01：8 大核心行业/主题赛道景气度排名、宏观驱动与市场宽度分析

- **所属异构 Skill**：`da-etf-target-analysis`（A股ETF赛道景气度与七维优选数据分析 Skill）
- **绑定底层算子**：[../operators/etf_target_ops.py](../operators/etf_target_ops.py)（`overview` / `tracks`）

---

## 1. “先投赛道、再选工具”核心设计逻辑

ETF 投资的核心超额收益来自 **中观赛道景气度与资金共识**，而非单一成分股的特质博弈。本模块将全市场 51+ 只代表性权益/主题 ETF 归入 **8 大核心行业与宏观主题赛道**（涵盖半导体/AI算力科技、高端制造与机器人军工、新能源与智能汽车、必选消费食饮与创新药、大金融券商银行保险、红利低波与央国企价值、有色黄金与资源商品、核心宽基指数底仓等），在每条赛道上同步展示：

- **赛道投资主线（`track_thesis`）** 与 **宏观/产业催化因子（`macro_driver`）**；
- **赛道综合景气分（`track_score`，0–100 分）** 与 **景气状态标签（`track_regime`）**；
- **赛道领涨龙头工具（`leader_etf`）**：该赛道内景气与流动性综合表现最优的标杆 ETF。

---

## 2. 四维赛道景气度评分模型

每条赛道的 `track_score` 由以下四个无未来函数横截面子维度合成：

1. **多周期动量子分（`momentum_subscore`）**：综合赛道内成分 ETF 在 `5D / 20D / 60D / 120D` 的平均收益率，识别趋势持续性。
2. **资金流与量能扩张子分（`flow_subscore`）**：
   - `total_daily_amount_5d_yi`（近 5 日赛道日均成交额合计，亿元）与 `total_daily_amount_20d_yi`（近 20 日日均成交额合计，亿元）；
   - `avg_volume_expansion`（`5D / 20D` 量能扩张倍数），大于 `1.15x` 代表增量资金显著涌入该赛道。
3. **赛道内部市场宽度子分（`breadth_subscore`）**：
   - `breadth_above_ma20_pct`：赛道内站上 20 日均线的 ETF 占比（`%`）；
   - `breadth_positive_20d_pct`：赛道内近 20 日录得正收益的 ETF 占比（`%`）；
   - 当赛道涨幅高且宽度 `>= 75%` 时，确认属于全赛道普涨共振而非孤立小规模品种脉冲。
4. **风险回撤效率子分（`risk_subscore`）**：
   - 考核 `avg_volatility_pct`（赛道平均年化波动率）、`avg_max_drawdown_pct`（平均最大回撤）与 `avg_sharpe`（平均夏普比率），惩罚暴涨暴跌的高脆弱拥挤赛道。

---

## 3. 算子执行入口

调用 [../operators/etf_target_ops.py](../operators/etf_target_ops.py) 的 `overview` 与 `tracks` 动作，可一次性获取全市场 ETF 日均总成交额、全市场站上 `MA20` 宽度百分比，以及按 `track_score` 降序排列的 8 大赛道完整景气成绩单。
