# L1 模块 02 · 量能扩张确认与长上影诱多假突破过滤门 (`L1_02_Volume_And_FakeBreak_Filter`)

- **所属因子 Skill**: `60日均线突破因子` (`ma60_breakout`)
- **上游路由**: `SKILL.md` -> `subskills/L1_01_MA60_Breakout_Strength.md`
- **绑定 L2 算子**: `operators/factor_operators.py::calc_volume_confirm_and_fakebreak_penalty` 与 `generated_factor.py::compute_factor_matrix`

## 1. 模块职责与反事实过滤规则

均线突破策略最大的回撤来源是**缩量虚破**与**高位天量长上影诱多假突破**。本模块在价格突破信号之上施加两道量价结构检验：

1. **5日/20日温和放量共振确认**:
   - 计算短期对数量比 $\text{VolConfirm}_t = \ln\!\left(\frac{\text{MA}(\text{Volume}, 5)_t + 1}{\text{MA}(\text{Volume}, 20)_t + 1}\right)$。
   - 温和持续放量（5日均量约为20日均量的 `1.15x ~ 2.20x`）确认增量资金真实进场承接60日均线筹码。
2. **长上影巨量滞涨假突破反事实惩罚 (`FakeBreakPenalty`)**:
   - 计算近 3 日平均上影线占全天高低振幅比例：
     $$\text{UpperShadowRatio}_t = \frac{\text{High}_t - \max(\text{Close}_t, \text{Close}_{t-1})}{\max(\text{High}_t - \text{Low}_t, \epsilon)}$$
   - 当标的在 `MA_60` 上方出现长上影线（`UpperShadowRatio > 0.42`）且伴随异常放量冲高回落（`Vol_5D / Vol_20D > 1.15`）或过度偏离 60 日高点强阻力位时，触发假突破降权项 `FakeBreakPenalty`，在横截面排序中自动压低诱多标的得分。
3. **横截面 3.5-MAD 缩尾与 Z-Score 标准化**:
   - 调用 `operators/factor_operators.py::cross_sectional_mad_zscore` 在每个交易日横截面上执行 `3.5 × 1.4826 × MAD` 抗极值缩尾后标准化，确保单只极端异动股不会扭曲全截面权重。
