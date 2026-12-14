---
name: da-chip-divergence-nonparam
title: "筹码振幅收敛与量价背离非参数检验 Skill"
description: "结合日内真实波幅收敛度与滚动Spearman秩相关量价背离非参数统计量，识别筹码沉淀后的变盘突破或高位派发。"
domain: official
skill_category: data_analysis_skill
tags: ["量价诊断"]
version: 3.0.0
architecture: "L0 鲁棒分位数标准化 -> L1 ATR振幅压缩比测算 -> L2 滚动秩相关量价背离非参数Z检验"
ground_truth_mode: atr_inflection
---

# 筹码振幅收敛与量价背离非参数检验 Skill (`da-chip-divergence-nonparam`)

## 1. 量化结构诊断原理
- **诊断目标**：结合日内真实波幅收敛度与滚动Spearman秩相关量价背离非参数统计量，识别筹码沉淀后的变盘突破或高位派发。
- **因果流水线**：`L0 鲁棒分位数标准化 -> L1 ATR振幅压缩比测算 -> L2 滚动秩相关量价背离非参数Z检验`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
