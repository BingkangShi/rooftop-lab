# L1 子技能编排：Agent 自定义 K 线看板诊断与深链接交互工作流

本文档为 Coding Agent 提供基于固定 K 线看板（`app.cli kline-board` 与 L2 算子 `operators/kline_board_ops.py`）响应用户自定义行情与筹码分析请求的标准编排流程。

---

## 工作流一：看板标的发现与聚焦 UI 一键跳转

当用户询问“帮我打开恒生科技 60 分钟 K 线看板”或“看看当前看板上有哪些标的可以分析筹码”时：

1. **查询可用标的池**（含全球指数、港美股、数字资产、国债收益率、当前持仓与研究池）：
   ```bash
   python -m app.cli --json kline-board symbols --query 恒生
   ```
2. **生成聚焦深链接并获取最新筹码摘要**：
   ```bash
   python -m app.cli --json kline-board show --symbol HKI.HSTECH --period 60m --bars 90 --no-series
   python -m app.cli --json kline-board url --symbol HKI.HSTECH --period 60m
   ```
3. **交互交付**：在回复中给出当期收盘价、获利比例、平均成本、70%/90% 筹码集中区间，并附上 `ui_deep_link`（如 `/?view=marketquote&asset=HKI.HSTECH&period=60m`）或在扩展侧边栏引导用户直接悬停查看逐根 K 线筹码变化。

---

## 工作流二：突破/回调前后的历史时点因果筹码演化对比

当用户希望对比某只标的在“启动前平台期”、“冲高放量日”与“当前回调位置”三个时刻的筹码上移或锁仓情况（例如检验底部获利盘是否已在高位派发）时：

1. **调用 L2 算子 `compare` 子命令一次性对比多个历史时刻或索引**：
   ```bash
   # 按相对/绝对索引对比（例如倒数第 60 根、倒数第 20 根与最新一根）
   python skills/infra/rooftop-kline-board/operators/kline_board_ops.py compare \
     --symbol 000001.SH --period 1d --points "-60,-20,-1"

   # 或按具体历史日期/分钟时间戳对比
   python skills/infra/rooftop-kline-board/operators/kline_board_ops.py compare \
     --symbol 000001.SH --period 1d --timestamps "2025-06-30,2025-10-15,2026-02-20"
   ```
2. **解读核心指标演化**：
   - **平均成本位移（`avg_cost_delta`）**：若价格大幅上行而 `avg_cost` 缓慢抬升且 `c90_pct` 发散，说明底部筹码部分锁仓；若 `avg_cost` 快速追上现价且 `c70_pct` 在高位重新收窄（`< 12%`），说明筹码已完成高位充分换手。
   - **获利比例（`profit_ratio_pct`）**：结合现价相对 70% 筹码区间上沿/下沿的位置，识别上方套牢密集峰阻力与下方筹码密集峰支撑。

---

## 工作流三：跨时间粒度（分钟级 → 日线 → 周/月/年线）筹码共振诊断

当用户需要从长期估值结构到日内微观支撑做多尺度定制看板分析时：

1. **调用 L2 算子 `multi-period` 子命令同步拉取多粒度筹码结构**：
   ```bash
   python skills/infra/rooftop-kline-board/operators/kline_board_ops.py multi-period \
     --symbol 000001.SH --periods "15m,60m,1d,1w,1y"
   ```
2. **多周期综合研判**：
   - `1y` / `1mo` / `1w`：定位跨年度与中期核心筹码价值中枢（`avg_cost` 与 `p70_range`）；
   - `1d`：定位波段持仓成本与主力换手密集区；
   - `60m` / `15m`：定位短线交易日内的即时支撑/压力位与微观获利盘兑现压力。
   - 所有周期返回体中的 `y_axis` 与 `target_bar.y_close == chip_distribution.close_y` 均严格验证纵轴对齐一致性。
