---
name: da-ma60-pinbar-vs-breakdown
title: "均线结构·单针探底插针 vs 反抽不过有效跌破鉴别 Skill"
description: "围绕60日均线支撑带量化长下影单针探底回抽韧性与缩量反抽受阻再下破结构，区分假跌破洗盘与趋势破位风险。"
domain: official
skill_category: data_analysis_skill
tags: ["量价诊断"]
version: 3.0.0
architecture: "L0 因果中位数去噪 -> L1 MA60偏离与下影线吸收强度 -> L2 反抽斜率衰竭与放量破位鉴别器"
ground_truth_mode: atr_inflection
---

# 均线结构·单针探底插针 vs 反抽不过有效跌破鉴别 Skill (`da-ma60-pinbar-vs-breakdown`)

## 1. 量化结构诊断原理
- **诊断目标**：围绕60日均线支撑带量化长下影单针探底回抽韧性与缩量反抽受阻再下破结构，区分假跌破洗盘与趋势破位风险。
- **因果流水线**：`L0 因果中位数去噪 -> L1 MA60偏离与下影线吸收强度 -> L2 反抽斜率衰竭与放量破位鉴别器`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
