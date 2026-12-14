---
name: da-60d-resistance-double-top
title: "量价结构·60日密集成交压力区与双头量价背离诊断 Skill"
description: "定量计算标的距离过去滚动密集成交高点压力区空间 Upside_Room_Pct、高位二次冲高量能萎缩背离度及长上影抛压比率，严格无未来函数诊断阶段冲高受阻风险。"
skill_category: data_analysis_skill
tags: ["量价诊断"]
creator: "天台官方投研"
version: 3.0.0
architecture: "L0 密集成交压力空间校验 -> L1 60日前高逼近度 × 高位量能萎缩斜率 × 上影受阻合成 -> L2 事后拐点真值检验"
ground_truth_mode: atr_inflection
---

# 量价结构·60日密集成交压力区与双头量价背离诊断 Skill (`da-60d-resistance-double-top`)

## 一、核心统计诊断原理
1. **密集成交压力空间度量**：计算当前价格距过去滚动窗口（默认 60 日）最高点的百分比空间 `Upside_Room_Pct = (High_60D - Close) / Close`。当空间收窄至 `<= 4%` 时，指数型阻力临近度 `exp(-Upside_Room_Pct / 0.042)` 快速抬升。
2. **高位双顶量能萎缩背离**：当标的再次逼近前高压力区，但短期对数成交量相对前高峰值均量显著萎缩（量价背离），且日线伴随上影线受阻与 ATR 张力积聚时，触发冲高回落/阶段见顶高危信号。

## 二、因果统计算法流水线
- **原始输入**：SQLite 日频复权 OHLCV 行情序列 (Close, High, Low, Volume)
- **抗噪清洗**：因果前推插补 (Causal FFill) + 3.5×MAD 抗尖峰去噪 + 零方差保护
- **核心算子**：analyze_market_series(df_bars, window=20) · 60日压力逼近度 × 高位二次冲高缩量背离 × 上影线受阻
- **客观真值核验**：事后 T+H 窗口冲高回落/阶段见顶或局部拐点变幅超过 1.5× ATR 客观真值

## 三、可执行验证代码契约
- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **输出列契约**：`["score", "upper_thresh", "lower_thresh", "detected"]`
