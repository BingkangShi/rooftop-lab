# L1 模块 01 · 60日均线突破距离与中期斜率共振 (`L1_01_MA60_Breakout_Strength`)

- **所属因子 Skill**: `60日均线突破因子` (`ma60_breakout`)
- **上游路由**: `SKILL.md` (L0 总控路由)
- **绑定 L2 算子**: `operators/factor_operators.py::calc_ma60_atr_breakout_strength` 与 `generated_factor.py::compute_factor_matrix`

## 1. 模块职责与量化逻辑

传统均线突破百分比 `(Close / MA60 - 1)` 容易偏向高波动小盘题材股，导致因子截面暴露被高 Beta 噪声主导。本模块通过 20 日平均真实波幅 `ATR_20` 对 60 日均线突破幅度进行波动率归一化，并引入中期均线自身斜率共振项：

1. **真实波幅 `ATR_20` 因果估计**:
   - $\text{TR}_t = \max\big(\text{High}_t - \text{Low}_t,\; |\text{High}_t - \text{Close}_{t-1}|,\; |\text{Low}_t - \text{Close}_{t-1}|\big)$
   - $\text{ATR}_{20,t} = \text{Mean}(\text{TR}_{t-19:t})$，严格仅读取 `<= t` 历史日线。
2. **波动率归一化突破强度**:
   - $\text{BreakoutATR}_t = \frac{\text{Close}_t - \text{MA}_{60,t}}{\text{ATR}_{20,t} + \epsilon}$
   - 当收盘价刚刚有效突破走平或上翘的 `MA_60`（处于 `0.2 ~ 2.8` 倍 `ATR_20` 主升启动带）时赋予高顺势得分；当过度乖离（超过 `4.0` 倍 `ATR_20`）时通过温和饱和抑制追高风险。
3. **MA60 斜率方向共振**:
   - 计算 `MA_60` 近 10 日变化除以 `ATR_20`，在均线拐头向上且收盘站稳 `0.985 × MA_60` 上方时给予趋势稳健度加成；跌破 `0.985 × MA_60` 时扣减破位惩罚。

## 2. 无未来函数纪律

- 所有滚动均值、标准差与极值统计仅在 `trade_date <= t` 窗口内完成，严禁跨期回填或全样本时序标准化。
