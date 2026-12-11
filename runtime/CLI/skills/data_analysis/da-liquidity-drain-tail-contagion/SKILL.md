---
name: da-liquidity-drain-tail-contagion
title: "流动性结构·存量流动性抽水与高Beta拥挤踩踏预警 Skill"
description: "通过滚动成交额萎缩失血斜率、高位放量滞涨背离与下行半方差跃迁联合统计量，提前预警未来 H 日左尾拥挤踩踏回撤。"
skill_category: data_analysis_skill
tags: ["流动性预警"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 存量资金水位监测 -> L1 成交额萎缩斜率 × 下行半方差非对称跃迁合成 -> L2 左尾极端回撤预警校准"
ground_truth_mode: left_tail
---

# 流动性结构·存量流动性抽水与高Beta拥挤踩踏预警 Skill (`da-liquidity-drain-tail-contagion`)

## 一、核心统计诊断原理
1. **存量流动性抽水微观映射**：高 Beta 板块在前期天量换手拥挤后出现对数成交额边际萎缩（失血斜率转正）且短期价格滞涨失速。
2. **下行半方差非对称跃迁**：多头拥挤踩踏初期，下行半标准差相对常态基线率先非线性跃迁，联合盘中冲高回落脆弱度提前预警左尾极端回撤。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频复权收盘/最低价、成交量与成交额序列 (Close, Low, Volume, Amount)
- **抗噪清洗**：因果前推插补 (Causal FFill) + 对数成交额 3.5×MAD 缩尾 + 下行半方差计算
- **核心算子**：analyze_market_series(df_bars, window=20) · 成交额萎缩抽水斜率 × 下行半方差跃迁 × 滞涨背离联合统计量
- **客观真值核验**：事后 T+H 窗口发生左尾拥挤踩踏回撤事件（未来窗口最大跌幅跌破样本 15% 左尾分位）

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
