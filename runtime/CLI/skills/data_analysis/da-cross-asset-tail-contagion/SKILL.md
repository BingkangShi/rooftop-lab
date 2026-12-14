---
name: da-cross-asset-tail-contagion
title: "跨资产领滞相关性与尾部极端风险传染分析 Skill"
description: "提取左尾下跌区间的条件超越强度及下行半方差异常残差，定量评估极端流动性回撤的左尾风险概率。"
skill_category: data_analysis_skill
tags: ["跨资产风险"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 时序因果对齐 -> L1 下尾条件超越与下行半方差残差 Z-Score -> L2 左尾风险预警判定"
ground_truth_mode: left_tail
---

# 跨资产领滞相关性与尾部极端风险传染分析 Skill (`da-cross-asset-tail-contagion`)

## 一、核心统计诊断原理
1. **左尾下行半方差残差扩张**：剥离常态对称波动基线，提取下跌区间快慢周期下行半标准差比值与盘中最大下探幅度。
2. **极端风险传染校准**：耦合对数量能异常冲击Z值生成因果左尾预警分，核验事后窗口 15% 左尾分位极端回撤事件。

## 二、因果统计算法流水线
- **原始输入**：标的日频收盘/最低价序列 + 成交量序列
- **抗噪清洗**：因果前推插补 + 3.5×MAD 噪点缩尾与零方差保护
- **核心算子**：analyze_market_series(df_bars, window=20) · 下尾条件超越与残差半方差 Z 检验
- **客观真值核验**：事后 T+H 窗口发生左尾极端回撤事件（未来窗口最大跌幅跌破样本 15% 左尾分位）

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
