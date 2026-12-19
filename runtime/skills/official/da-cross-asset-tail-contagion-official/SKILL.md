---
name: da-cross-asset-tail-contagion
title: "跨资产领滞相关性与尾部极端风险传染分析 Skill"
description: "度量左尾分位收益聚集度、下行半方差扩张比与领滞自相关传染强度，刻画极端行情下的尾部风险联动放大。"
domain: official
skill_category: data_analysis_skill
tags: ["跨资产风险"]
version: 3.0.0
architecture: "L0 因果收益标准化 -> L1 下行半方差与左尾超额损失率 -> L2 领滞自相关尾部风险传染评分"
ground_truth_mode: drawdown_tail
---

# 跨资产领滞相关性与尾部极端风险传染分析 Skill (`da-cross-asset-tail-contagion`)

## 1. 量化结构诊断原理
- **诊断目标**：度量左尾分位收益聚集度、下行半方差扩张比与领滞自相关传染强度，刻画极端行情下的尾部风险联动放大。
- **因果流水线**：`L0 因果收益标准化 -> L1 下行半方差与左尾超额损失率 -> L2 领滞自相关尾部风险传染评分`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
