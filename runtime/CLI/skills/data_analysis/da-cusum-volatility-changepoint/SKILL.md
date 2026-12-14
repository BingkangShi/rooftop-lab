---
name: da-cusum-volatility-changepoint
title: "时间序列方差变点与波动率制度突变检测 Skill"
description: "对金融时间序列执行严格因果的 Page-CUSUM 方差结构突变检测，识别由低波稳态向高波震荡制度跃迁的拐点，并抵抗脏数据缺失与孤立尖峰干扰。"
skill_category: data_analysis_skill
tags: ["波动率检测"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 时序因果校验 -> L1 MAD 抗噪与 Page-CUSUM 方差累积和 -> L2 显著性阈值判定 + 鲁棒性断言"
ground_truth_mode: vol_jump
---

# 时间序列方差变点与波动率制度突变检测 Skill (`da-cusum-volatility-changepoint`)

## 一、核心统计诊断原理
1. **鲁棒波动率新息提取**：对收盘收益率执行 `3.5 × MAD` 去极值并融合日内高低极差，计算快周期波动率相对前期中位数基线的标准化新息。
2. **因果 Page-CUSUM 累积和变点检测**：递推累积正向波动率新息，精准识别金融时间序列由低波稳态向高波震荡跃迁的制度拐点。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频复权 OHLC 行情序列 (Close, High, Low)
- **抗噪清洗**：因果前向插补 (Causal FFill) + 3.5×MAD 抗尖峰鲁棒去噪
- **核心算子**：analyze_market_series(df_bars, window=20) · Page-CUSUM 方差累积和统计量
- **客观真值核验**：事后 T+H 窗口实现波动率跃迁事件（区间实现波动率 > 1.35× 前期滚动中位数 或 单日 |Ret| > 2.2σ 冲击）

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
