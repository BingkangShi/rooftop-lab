---
name: da-chip-divergence-nonparam
title: "筹码振幅收敛与量价背离非参数检验 Skill"
description: "采用非参数滚动秩统计量度量价格分位与对数成交量分位的结构背离，结合快慢周期真实波幅张力识别局部趋势衰竭与变盘拐点。"
skill_category: data_analysis_skill
tags: ["量价诊断"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 量价口径校验 -> L1 滚动 Spearman/秩斜率背离与 ATR 张力合成 -> L2 非参数显著性检验"
ground_truth_mode: atr_inflection
---

# 筹码振幅收敛与量价背离非参数检验 Skill (`da-chip-divergence-nonparam`)

## 一、核心统计诊断原理
1. **非参数滚动分位秩量价背离**：在滚动窗口内分别计算抗尖峰处理后的收盘价分位秩与对数成交量分位秩，度量无分布假设下的量价背离强度。
2. **ATR 快慢波幅张力合成**：结合短期与中期真实波幅比检验筹码收敛蓄势与局部趋势衰竭拐点。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频收盘价、高低振幅与成交量序列 (Close, High, Low, Volume)
- **抗噪清洗**：因果缺失值前推插补 + 对数成交量与价格滚动 MAD 去极值
- **核心算子**：analyze_market_series(df_bars, window=20) · 滚动秩分位量价背离与振幅张力检验
- **客观真值核验**：事后 T+H 窗口局部趋势拐点或均值回归转向变幅超过 1.5× ATR

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
