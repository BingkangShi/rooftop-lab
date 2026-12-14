# L1 子技能规范：纵轴价格对齐契约与因果时点换手衰减筹码模型

本规范定义 **RoofTop Lab** K 线看板在前端画布（`app/static/kline-board.js` + `app/static/kline-board.css`）与后端引擎（`app/kline_board.py` 及 L2 算子 `operators/kline_board_ops.py`）之间严格共享的纵轴对齐几何不变量与因果时点筹码分布算法。

---

## 1. 纵轴价格 100% 像素对齐契约（Vertical Price-Axis Alignment Invariant）

### 1.1 历史错位根因与消解
早期实现中，左侧 `.chart-left-stack` 由 `340px` 的 K 线主画布 `#priceMainSurface` 与下方 `~259px` 的技术指标栈 `.indicator-stack`（成交额 / KDJ / MACD）纵向拼接为 `599px`，而右侧 `.chip-side-panel` 将筹码 `<svg>` 拉伸到了 `527px`，导致同一价格在左右两侧画布上的纵坐标不一致。

固定 K 线看板通过以下三层不变量彻底消除任何纵轴偏差：

1. **同构 SVG 画布几何参数**：
   - K 线主画布 `#priceMainSurface > svg`：`viewBox="0 0 ${mainWidth} 340"`
   - 筹码主画布 `#chipSurfaceBox > svg.chip-profile-svg`：`viewBox="0 0 ${sideWidth} 340"`
   - 两者严格共享：
     - `height = 340`
     - `top = 8`
     - `bottom = 28`（底部 `28px` 同步留给横轴时间/密度基线，确保绘图区在垂直占比上 1:1 重合）
     - `plot_height = height - top - bottom = 304`

2. **统一价格上下界 `[min, max]` 与映射函数**：
   对当前可视窗口 `visible_series = full_series[start : end]` 及有效持仓纪律线 `levels`（成本线、止损线、止盈线）：
   - `raw_min = min(lows, levels)`，`raw_max = max(highs, levels)`
   - `padding = max((raw_max - raw_min) * 0.05, abs(raw_max) * 0.003, 0.001)`
   - `min = raw_min - padding`，`max = raw_max + padding`
   - 唯一纵坐标映射公式：
     `y(price) = top + (max - price) * plot_height / (max - min || 1)`

3. **零边框偏移与 `ResizeObserver` 实时同步**：
   - `.chip-side-panel` 外层设为 `margin: 0; padding: 0; border: 0`，`#chipSurfaceBox` 使用 `box-shadow: inset 0 0 0 1px var(--line)` 绘制内边框，避免 `1px` 外边框造成顶部像素下移。
   - `syncChipSurfaceAlignment` 通过 `ResizeObserver` 监听 `#priceMainSurface` 的真实渲染高度并同步赋给 `#chipSurfaceBox.style.height`，同时在 `y(activePoint.close)` 绘制贯通左右画布的水平收盘价准星线（`#crosshairY` 与 `#chipPriceCrosshair`）。

---

## 2. 因果时点换手衰减筹码模型（Causal Point-in-Time Turnover-Decay Model）

### 2.1 严格因果约束（Zero Future Lookahead）
给定完整 K 线序列 `S[0 .. N-1]` 与目标索引 `t`（`0 <= t < N`），计算函数 `compute_chip_profile_at(S, t, ...)` **仅允许访问 `S[0 .. t]`**：

- 满足强因果恒等式：`compute_chip_profile_at(S, t) == compute_chip_profile_at(S[:t+1], t)`。
- 统计网格上下界 `[stat_min, stat_max]` 与成交量指数移动平均 `weight_ema` 均仅由 `0 .. t` 的前缀数据递推生成，后续 `t+1 .. N-1` 的价格极值或巨量成交绝不反向污染历史时刻 `t` 的筹码形态。

### 2.2 三角形价格核与换手衰减迭代
对前缀序列中的每一根 K 线 `i = 0 .. t`：

1. **典型成交重心价**：
   `typical_i = clamp((open_i + high_i + low_i + 2 * close_i) / 5, low_i, high_i)`
2. **当期换手衰减系数 `alpha_i`**：
   - `i == 0` 时：`alpha_0 = 1.0`（初始化总筹码质量为 `1.0`）；
   - 若真实换手率 `turnover_rate` 可用：`alpha_i = clamp(turnover_rate / 100, 0.015, 0.35)`；
   - 若仅成交量/成交额可用：按因果递推 `weight_ema` 计算相对放量倍数 `rel_vol = clamp(w_i / weight_ema, 0.35, 2.8)`，结合各周期基准换手率（`1m`: `0.016` .. `1d`: `0.055` .. `1y`: `0.35`）得到 `alpha_i = clamp(base_alpha * rel_vol, 0.015, 0.35)`。
3. **筹码质量守恒更新**：
   在 `[low_i, high_i]` 区间构造以 `typical_i` 为峰值的归一化三角形核 `K_i`（总和为 `1.0`），更新每个价格分箱 `g`：
   `D_t[g] = (1 - alpha_i) * D_{t-1}[g] + alpha_i * K_i[g]`
   任意时刻总筹码质量恒为 `sum(D_t) == 1.0`。

### 2.3 32-Bar 惰性因果检查点加速（`< 0.4ms` 60fps 悬停响应）
前端在 `WeakMap` 中按需缓存前缀数值与每 `32` 根 K 线的因果检查点快照；当鼠标在 1,500+ 根分钟/日 K 线上快速滑动时，直接从最近的兼容检查点推进最多 `31` 根 K 线并投影至当前可视 `[min, max]` 的 `96` 个垂直对齐分箱，单帧耗时低于 `0.15ms`。底层批量诊断由 `operators/kline_board_ops.py` 统一导出。
