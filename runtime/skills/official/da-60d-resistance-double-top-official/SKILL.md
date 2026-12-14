---
name: da-60d-resistance-double-top
title: "量价结构·60日密集成交压力区与双头量价背离诊断 Skill"
description: "量化价格逼近60日密集成交高点压力空间(<4%)与二次冲高量能萎缩背离度，检验未来窗口阶段见顶与波动拐点真值。"
domain: official
skill_category: data_analysis_skill
tags: ["量价诊断"]
version: 3.0.0
architecture: "L0 3.5×MAD抗尖峰清洗 -> L1 60日压力空间临近度测算 -> L2 二次冲高对数量能萎缩背离与上影受阻合成"
ground_truth_mode: atr_inflection
---

# 量价结构·60日密集成交压力区与双头量价背离诊断 Skill (`da-60d-resistance-double-top`)

## 1. 量化结构诊断原理
- **诊断目标**：量化价格逼近60日密集成交高点压力空间(<4%)与二次冲高量能萎缩背离度，检验未来窗口阶段见顶与波动拐点真值。
- **因果流水线**：`L0 3.5×MAD抗尖峰清洗 -> L1 60日压力空间临近度测算 -> L2 二次冲高对数量能萎缩背离与上影受阻合成`

## 2. 可执行验证代码契约
- **绑定文件**：`generated_analysis.py`
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
