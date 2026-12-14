---
name: da-etf-target-analysis
title: "A股ETF赛道景气度与七维优选数据分析 Skill"
description: "对 A 股 8 大核心行业/主题赛道与 51 只全市场代表性 ETF 执行景气度宽度评估、多周期 5d/20d/60d/120d/1y 相对强度轮动识别与七维优选排序诊断。"
skill_category: data_analysis_skill
paradigm: heterogeneous_skill
tags: ["动量轮动"]
creator: "RoofTop Lab 官方投研"
version: 1.0.0
architecture: "L0 赛道优选总控路由 -> L1 8大赛道景气宽度 / 多周期相对强度轮动 / 七维ETF优选器 -> L2 赛道ETF优选算子与时序因果诊断"
ground_truth_mode: atr_inflection
---

# A股ETF赛道景气度与七维优选数据分析 Skill (`da-etf-target-analysis`)

本异构数据分析 Skill 将原 **投资标的分析 · A股 ETF 投赛道与优选工作台** 完整转化为 **L0 → L1 → L2** 三层可执行组件包，统一支撑 **“先选高景气主线赛道 → 再识多周期资金轮动 → 最后在赛道内按七维标尺优选最佳 ETF 工具”** 的标准化量化投研闭环，并接入「数据处理skill测试」沙箱执行严格因果量价验证。

组件编排清单见 [manifest.json](manifest.json)，沙箱时序验证算子见 [generated_analysis.py](generated_analysis.py)。

---

## 一、L0 总控路由与三步赛道优选体系

1. **L1 子模块 01 —— 8 大核心赛道景气度与市场宽度评估**
   - 详见 [subskills/L1_01_Eight_Track_Prosperity_And_Breadth.md](subskills/L1_01_Eight_Track_Prosperity_And_Breadth.md)
   - 从动量（`momentum_subscore`）、资金流与量能扩张（`flow_subscore`）、均线与正收益市场宽度（`breadth_subscore`）及波动回撤控制（`risk_subscore`）四维合成 `track_score`，划分赛道状态（`主升景气赛道` / `强势轮动赛道` / `震荡蓄势赛道` / `防守观察赛道`）并定位每条赛道的领涨龙头 `leader_etf`。
2. **L1 子模块 02 —— 多周期（`5d/20d/60d/120d/1y`）相对强度对比与资金轮动主线识别**
   - 详见 [subskills/L1_02_Multi_Horizon_Relative_Strength_Rotation.md](subskills/L1_02_Multi_Horizon_Relative_Strength_Rotation.md)
   - 横向对比 8 大赛道短、中、长五档周期平均收益、近 120 交易日归一化净值曲线（`track_curve_120d`）与 `5D/20D` 成交额扩张比（`avg_volume_expansion`），定量识别 **主升加速、高位钝化、底部右侧反转、缩量退潮** 四类轮动象限。
3. **L1 子模块 03 —— 赛道与全市场 ETF 七维优选排序器**
   - 详见 [subskills/L1_03_Seven_Dimension_ETF_Selector.md](subskills/L1_03_Seven_Dimension_ETF_Selector.md)
   - 对全市场 51+ 只核心 ETF 提供 **7 大排序维度**（`composite` 综合优选分、`return_20d` 20日涨幅、`return_60d` 60日涨幅、`return_1y` 近1年涨幅、`sharpe` 夏普比率、`amount_20d` 20日日均成交额、`max_drawdown` 最小回撤控制）及单只 ETF 深度技术与流动性体检。

---

## 二、L2 跨平台 CLI 与独立算子调用规范

既可通过统一 CLI 子命令组 `target-analysis etf` 调用，也可直接运行本 Skill 内置 L2 算子：

```powershell
# 1. 查看全市场 ETF 成交额、站上 MA20 市场宽度、榜首赛道与榜首 ETF 总览
python -m app.cli --json target-analysis etf overview

# 2. 查看 8 大核心赛道景气度得分、宏观驱动逻辑与领涨龙头 ETF
python -m app.cli --json target-analysis etf tracks

# 3. 查看 8 大赛道 5d/20d/60d/120d/1y 多周期相对强度矩阵与资金轮动象限
python -m app.cli --json target-analysis etf rotation

# 4. 七维优选排序（支持 composite | return_20d | return_60d | return_1y | sharpe | amount_20d | max_drawdown）
python -m app.cli --json target-analysis etf rank --sort-by composite --top 15
python -m app.cli --json target-analysis etf rank --track consumer_pharma --sort-by sharpe --top 10

# 5. 单只 ETF 深度诊断（含所属赛道位置、四维子分、MA20/MA60/RSI14 与流动性指标）
python -m app.cli --json target-analysis etf diagnose --symbol 512800

# 6. 直接运行 L2 独立算子脚本（支持离线本地 SQLite 自动回退）
python CLI/skills/data_analysis/da-etf-target-analysis/operators/etf_target_ops.py --json rank --sort-by amount_20d --top 10
```

---

## 三、数据处理 Skill 沙箱可执行契约（`#dataskillbtView`）

- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **统计算法**：严格无未来函数（`<= t`）计算 ETF **七维相对动量梯度 × 滚动夏普效率 × `5D/20D` 换手流动性确认 × `MA20/MA60` 趋势结构 × 回撤控制复合诊断分**，输出标准列 `["score", "upper_thresh", "lower_thresh", "detected"]`。
