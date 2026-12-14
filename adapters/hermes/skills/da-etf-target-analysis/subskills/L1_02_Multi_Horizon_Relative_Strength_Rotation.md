# L1 子技能 02：多周期 `5d/20d/60d/120d/1y` 赛道相对强度对比与资金轮动主线识别

- **所属异构 Skill**：`da-etf-target-analysis`（A股ETF赛道景气度与七维优选数据分析 Skill）
- **绑定底层算子**：[../operators/etf_target_ops.py](../operators/etf_target_ops.py)（`rotation`）

---

## 1. 五档时间窗口相对强度矩阵

单一周期涨跌幅容易混淆“超跌反抽”与“中期主升”。本模块同时对齐 8 大赛道在五个时间尺度的平均收益率：

| 周期窗口 | 字段名 | 交易含义 |
| :--- | :--- | :--- |
| **近 5 交易日** | `avg_return_5d_pct` | 周度短线催化与边际资金抢筹斜率 |
| **近 20 交易日** | `avg_return_20d_pct` | 月度波段主线强度（核心轮动观察窗口） |
| **近 60 交易日** | `avg_return_60d_pct` | 季度产业景气趋势确认 |
| **近 120 交易日** | `avg_return_120d_pct` | 半年牛熊结构与归一净值曲线（`track_curve_120d`，基期 `= 100`）终点位置 |
| **近 1 年（252日）** | `avg_return_1y_pct` | 年度长周期位置（结合估值/拥挤度防范长期高位均值回归） |

---

## 2. 动量加速度与四象限资金轮动判定规则

在 [../operators/etf_target_ops.py](../operators/etf_target_ops.py) 的 `rotation` 动作中，算子定量计算每条赛道的**短中期动量加速度**与**量能配合度**：

- **周度相对月度边际加速**：`accel_5d_vs_20d = avg_return_5d_pct - (avg_return_20d_pct / 4.0)`
- **月度相对季度趋势加速**：`accel_20d_vs_60d = avg_return_20d_pct - (avg_return_60d_pct / 3.0)`

结合 `breadth_above_ma20_pct`（站上 MA20 宽度）与 `avg_volume_expansion`（5D/20D 量比），自动将每条赛道归入四大轮动象限（`rotation_quadrant`）：

1. **`主升共振加速`**：`avg_return_20d_pct > 0` 且 `avg_return_60d_pct > 0`，`breadth_above_ma20_pct >= 60%` 且 `avg_volume_expansion >= 1.05x`；
2. **`底部右侧反转`**：`avg_return_60d_pct <= 0` 但 `avg_return_5d_pct > 0`、`accel_5d_vs_20d > 0.8%` 且量能放大，提示资金高低切换新方向；
3. **`高位放缓分歧`**：`avg_return_60d_pct > 5%` 但 `avg_return_5d_pct < 0` 或量能萎缩，提示追高盈亏比下降、宜锁利不追涨；
4. **`弱势缩量退潮`**：`avg_return_20d_pct <= 0` 且 `breadth_above_ma20_pct < 50%`，维持低配或观望。

---

## 3. 近 120 交易日相对强度净值曲线摘要

算子同步提取每条赛道 `track_curve_120d`（基期 `100.0`）的区间最高点、区间最低点、当前最新归一净值以及距 120 日高点的回撤幅度，无需前端重绘即可在终端或 Agent 对话中精准比对多条赛道的相对强弱走势。
