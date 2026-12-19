---
name: da-liquidity-drain-tail-contagion
title: "流动性结构·存量流动性抽水与高Beta拥挤踩踏预警 Skill"
description: "跟踪成交额收缩斜率、Amihud非流动性跳升与高波动拥挤度共振，提前识别存量流动性抽水引发的尾部回撤冲击。"
domain: official
skill_category: data_analysis_skill
tags: ["流动性预警"]
version: 3.0.0
architecture: "L0 成交额对数因果平滑 -> L1 Amihud冲击成本跳升率 -> L2 缩量阴跌与高波动拥挤踩踏合成指标"
ground_truth_mode: drawdown_tail
---

# 流动性结构·存量流动性抽水与高Beta拥挤踩踏预警 Skill (`da-liquidity-drain-tail-contagion`)

## 1. 量化结构诊断原理
- **诊断目标**：跟踪成交额收缩斜率、Amihud非流动性跳升与高波动拥挤度共振，提前识别存量流动性抽水引发的尾部回撤冲击。
- **因果流水线**：`L0 成交额对数因果平滑 -> L1 Amihud冲击成本跳升率 -> L2 缩量阴跌与高波动拥挤踩踏合成指标`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
