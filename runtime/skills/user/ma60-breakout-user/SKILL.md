---
name: ma60-breakout
title: "60日均线突破因子"
description: "中期60日均线趋势突破与5日/20日放量共振确认选股因子，结合ATR20波动率归一化与长上影诱多假突破反事实降权。"
category: factor_skill
paradigm: heterogeneous_skill
tags: ["趋势跟踪"]
---

# 60日均线突破因子 (`ma60_breakout`)

- **因子标识**: `ma60_breakout`
- **因子类别**: `factor_skill`（截面选股因子 · 目标特征：中期60日均线趋势突破与放量确认截面特征）
- **构建范式**: `heterogeneous_skill`（L0 趋势路由 -> L1 双模块拆解 -> L2 确定性量化算子）
- **因子方向**: 正向选股因子（截面得分越高，代表有效站上60日均线且放量确认越强）

## 1. L0 总控路由契约 (`L0 -> L1 -> L2`)

本异构因子 Skill 由入口路由 `SKILL.md` 协同结构清单 `manifest.json` 进行渐进式调度，按因果顺序串联两个 L1 领域子模块与底层 L2 确定性算子：

1. **L0 入口与截面资格门控 (`SKILL.md` / `manifest.json`)**
   - 当候选池标的具备至少 60 个交易日连续前复权 OHLCV 序列时，于每日收盘后严格按 `<= t` 因果窗口触发截面评估。
2. **L1 模块一：60日均线突破距离与斜率共振 (`subskills/L1_01_MA60_Breakout_Strength.md`)**
   - 调用 `operators/factor_operators.py::calc_ma60_atr_breakout_strength`，以 20 日真实波幅 `ATR_20` 归一化收盘价相对 `MA_60` 的突破幅度，并叠加 `MA_60` 中期斜率方向确认。
3. **L1 模块二：量能扩张确认与长上影假突破过滤 (`subskills/L1_02_Volume_And_FakeBreak_Filter.md`)**
   - 调用 `operators/factor_operators.py::calc_volume_confirm_and_fakebreak_penalty`，检验 5 日均量相对 20 日均量的温和放量共振，同时对高位长上影线伴随巨量滞涨的诱多假突破样本施加反事实降权。
4. **L2 截面执行矩阵与零前视校验 (`generated_factor.py` / `code_verification.json`)**
   - 在当日全市场横截面内执行 `3.5-MAD` 极值缩尾与 `Z-Score` 标准化，输出严格无未来函数的因子暴露矩阵 `compute_factor_matrix`。

## 2. 核心数学表达式与风控边界

- **输入特征**: 日频前复权收盘价 `Close`、最高价 `High`、最低价 `Low`、成交量 `Volume`
- **预处理流程**: L1 截面 3.5-MAD 极值缩尾 + ATR20 波动率归一化 + 截面 Z-Score 标准化
- **核心合成算式**:
  $$\text{Score}_{i,t} = Z_{\text{cs}}\!\left(\frac{\text{Close}_{i,t} - \text{MA}_{60,i,t}}{\text{ATR}_{20,i,t}}\right) + 0.45 \cdot Z_{\text{cs}}\!\left(\ln\frac{\text{Vol}_{5\text{D},i,t}}{\text{Vol}_{20\text{D},i,t}}\right) - \text{FakeBreakPenalty}_{i,t}$$
- **信号终止条件**: 当收盘价有效跌破 60 日均线支撑（低于 `0.985 × MA60`）、量能快速退潮至 20 日均量下方或到达下一调仓评估窗口时信号终止。
