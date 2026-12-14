---
name: da-three-band-cost-overheat
title: "成本通道·三段式成本通道偏离与过热反噬冲击诊断 Skill"
description: "基于长期滚动均价与波动通道构建底仓安全带、顺势扩张带与极端偏离过热带三段式诊断序列，识别高位过热反噬拐点。"
domain: official
skill_category: data_analysis_skill
tags: ["量价诊断"]
version: 3.0.0
architecture: "L0 滚动中位数成本锚定 -> L1 三段式无量纲成本比值分带 -> L2 过热加速偏离与动量衰减预警"
ground_truth_mode: atr_inflection
---

# 成本通道·三段式成本通道偏离与过热反噬冲击诊断 Skill (`da-three-band-cost-overheat`)

## 1. 量化结构诊断原理
- **诊断目标**：基于长期滚动均价与波动通道构建底仓安全带、顺势扩张带与极端偏离过热带三段式诊断序列，识别高位过热反噬拐点。
- **因果流水线**：`L0 滚动中位数成本锚定 -> L1 三段式无量纲成本比值分带 -> L2 过热加速偏离与动量衰减预警`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
