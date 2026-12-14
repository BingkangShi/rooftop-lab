---
name: da-cusum-volatility-changepoint
title: "时间序列方差变点与波动率制度突变检测 Skill"
description: "采用因果滚动对数平方收益CUSUM累积和统计量检测波动率制度由低波平静期向高波湍流期的结构变点。"
domain: official
skill_category: data_analysis_skill
tags: ["波动率检测"]
version: 3.0.0
architecture: "L0 收益率抗尖峰截断 -> L1 滚动基准方差估计 -> L2 单侧因果CUSUM方差变点越界检验"
ground_truth_mode: volatility_shift
---

# 时间序列方差变点与波动率制度突变检测 Skill (`da-cusum-volatility-changepoint`)

## 1. 量化结构诊断原理
- **诊断目标**：采用因果滚动对数平方收益CUSUM累积和统计量检测波动率制度由低波平静期向高波湍流期的结构变点。
- **因果流水线**：`L0 收益率抗尖峰截断 -> L1 滚动基准方差估计 -> L2 单侧因果CUSUM方差变点越界检验`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
