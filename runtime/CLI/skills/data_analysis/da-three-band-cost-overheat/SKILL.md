---
name: da-three-band-cost-overheat
title: "成本通道·三段式成本通道偏离与过热反噬冲击诊断 Skill"
description: "构建滚动 VWAP 复合中枢成本带，计算价格相对成本中枢比值 Cost_Band_Ratio 与实现波动率扩张 Z-Score，定量诊断 >=1.25x 过热冲击区的事后高波反噬真值。"
skill_category: data_analysis_skill
tags: ["量价诊断"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 滚动成交额加权成本中枢锚定 -> L1 三段式成本偏离度 × 波动率扩张Z值合成 -> L2 过热反噬真值检验"
ground_truth_mode: vol_jump
---

# 成本通道·三段式成本通道偏离与过热反噬冲击诊断 Skill (`da-three-band-cost-overheat`)

## 一、核心统计诊断原理
1. **三段式非线性边际成本通道**：以滚动成交量加权成本 `VWAP` 与 25% 低分位复合锚构建 `Marginal_Cost_Anchor`，划分底仓安全带（`<= 1.06`）、顺势持有带（`1.08 ~ 1.25`）与过热反噬冲击带（`>= 1.25`）。
2. **过热偏离耦合波幅扩张**：当 `Cost_Band_Ratio` 进入过热区间且快慢周期真实波幅比扩张时，预警高波动均值回归冲击风险。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频复权收盘价、高低价与成交额序列 (Close, High, Low, Amount)
- **抗噪清洗**：因果前推插补 (Causal FFill) + 3.5×MAD 抗噪缩尾 + 滚动 VWAP 成本锚定
- **核心算子**：analyze_market_series(df_bars, window=20) · Cost_Band_Ratio 三段式成本偏离 × 波动率扩张 Z 统计量
- **客观真值核验**：事后 T+H 窗口波动率跃迁与过热均值回归反噬冲击事件（实现波动率 > 1.35× 中位数或 > 2.2σ 冲击）

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
