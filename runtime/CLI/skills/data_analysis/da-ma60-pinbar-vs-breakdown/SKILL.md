---
name: da-ma60-pinbar-vs-breakdown
title: "均线结构·单针探底插针 vs 反抽不过有效跌破鉴别 Skill"
description: "量化 MA60 关键支撑位附近的单针探底下影线吸收比率与跌破后 3 日反抽斜率/量能结构，统计鉴别“洗盘单针探底”与“反抽不过有效破位”。"
skill_category: data_analysis_skill
tags: ["量价诊断"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 MA60支撑区定位 -> L1 下影线买盘吸收比 vs 跌破后3日反抽无力张力 -> L2 结构变盘显著性检验"
ground_truth_mode: atr_inflection
---

# 均线结构·单针探底插针 vs 反抽不过有效跌破鉴别 Skill (`da-ma60-pinbar-vs-breakdown`)

## 一、核心统计诊断原理
1. **严格区分插针洗盘与收盘有效跌破**：在 60 日均线关键支撑带附近，盘中急探但收盘拉回 `Close >= 0.985 * MA60` 且留出显著长下影线，属于底仓买盘承接的“单针探底插针”。
2. **反抽不过确认有效跌破**：若收盘跌破 `MA60` 支撑带，且随后 3 个交易日反抽最高价始终受制于均线下方并伴随波幅张力释放，则确认为有效破位变盘信号。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频复权 OHLCV 行情序列 (Open, High, Low, Close, Volume)
- **抗噪清洗**：因果前推插补 (Causal FFill) + 3.5×MAD 极值钳制 + 平坦序列保护
- **核心算子**：analyze_market_series(df_bars, window=20) · MA60 下影线买盘吸收比 vs 跌破后3日缩量反抽无力鉴别
- **客观真值核验**：事后 T+H 窗口均线附近结构变盘（单针探底V反修复或有效破位加速 > 1.5× ATR）

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
