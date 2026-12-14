---
name: rooftop-kline-board
title: "K线看板与动态筹码分布引擎"
description: "RoofTop Lab 固定功能 Infra Skill：提供分钟级至年线级（time/5d/1m..1y）多粒度 K 线看板、100% 纵轴价格对齐的因果换手衰减动态筹码分布计算、任意历史时刻筹码诊断以及聚焦深链接导航。"
domain: infra
---

# RoofTop Lab 固定功能：K 线看板与动态时点筹码分布（Infra Skill）

本 Skill 是 **RoofTop Lab** 基础设施域（`infra`）的固定核心能力，将前端总览与独立 K 线详情页的 **多时间尺度 K 线看板 + 100% 纵轴价格对齐动态时点筹码分布** 封装为可供用户与 Coding Agent 随时组合调用的标准化 CLI、HTTP 接口与确定性 Python 算子。

> **分析边界说明**：本模块仅提供历史与实时行情 K 线、技术指标、持仓纪律线映射及量价换手筹码分布诊断，不执行任何实盘下单指令。

组件编排清单见 [manifest.json](manifest.json)，底层几何对齐契约与因果筹码模型详见 [subskills/01_vertical_chip_alignment_and_pit_model.md](subskills/01_vertical_chip_alignment_and_pit_model.md)，Agent 自定义看板诊断与多周期工作流详见 [subskills/02_agent_custom_board_workflows.md](subskills/02_agent_custom_board_workflows.md)。

---

## 1. 核心特性概览

1. **全粒度时间周期无缝切换**：
   原生支持 `time`（分时）、`5d`（五日）、`1m`、`5m`、`15m`、`30m`、`60m`、`120m`（分钟级）、`1d`（日K）、`1w`（周K）、`1mo`（月K）、`1q`（季K）、`1y`（年K），覆盖全球核心指数、港美股、数字资产、国债收益率及 A 股股票/ETF。
2. **100% 像素级纵轴价格对齐（Zoom & Resize Invariant）**：
   K 线主图（`#priceMainSurface`）与右侧筹码分布图（`#chipSurfaceBox > svg.chip-profile-svg`）共享完全一致的 `height = 340, top = 8, bottom = 28, plot_height = 304` 坐标系、相同的可视价格上下界 `[min, max]` 与同一映射函数 `y(price) = top + (max - price) * plot_height / (max - min || 1)`，并通过 `ResizeObserver` 同步渲染像素高度，在任何时间粒度、横轴缩放/平移和分屏尺寸下均保持 0 像素偏差。
3. **严格因果的鼠标跟随动态筹码分布（Point-in-Time Causal Chip Profile）**：
   - 前端悬停与后端 `--at` / `--at-index` 查询均严格截取 `0 .. target_index` 历史前缀 K 线，按换手率/相对成交量执行三角形价格核衰减迭代，**绝不读取目标时刻之后的任何未来 K 线**。
   - 实时标注**筹码时刻**（`指针跟随` vs `当前可视末根`）、**当期收盘价**、**获利比例**、**平均成本**以及 **70% / 90% 筹码区间与集中度**，且在后台 2 秒级实时行情轮询期间锁定用户当前悬停位置不跳变。

---

## 2. Infra CLI 快速调用手册

所有命令均支持本机 Sidecar 在线请求与无服务状态下的**自动离线本地数据库回退**（建议始终携带 `--json` 获取完整结构化 JSON）：

### 2.1 列出看板全部可用标的与支持周期
```bash
python -m app.cli --json kline-board symbols
python -m app.cli --json kline-board symbols --category market_board
python -m app.cli --json kline-board symbols --query 恒生
```

### 2.2 查看指定标的与时间粒度的 K 线看板及筹码分布
```bash
# 查看上证指数近 120 根日 K 线及可视末根筹码分布
python -m app.cli --json kline-board show --symbol 000001.SH --period 1d --bars 120

# 查看年 K 线（1y）或 15 分钟 K 线（15m）看板数据
python -m app.cli --json kline-board show --symbol 000001.SH --period 1y
python -m app.cli --json kline-board show --symbol 000001.SH --period 15m --bars 96

# 指定历史时刻（--at）或索引（--at-index）还原当时的因果筹码分布
python -m app.cli --json kline-board show --symbol 000001.SH --period 1d --at 2025-10-15 --no-series
```

### 2.3 单独计算某历史时点的因果筹码分布快照
```bash
python -m app.cli --json kline-board chip --symbol HKI.HSI --period 1d --at 2025-09-30 --bins 96
python -m app.cli --json kline-board chip --symbol 000001.SH --period 1w --at-index 25
```

### 2.4 生成聚焦 K 线看板 UI 深链接
```bash
python -m app.cli --json kline-board url --symbol HKI.HSTECH --period 60m
python -m app.cli --json kline-board url --symbol 000001.SH --period 1y --view overview
```

---

## 3. HTTP API 与 L2 确定性算子入口

- **HTTP 接口（由 `overview` 插件 `kline_chip` 子单元承载）**：
  - `GET /api/kline-board/symbols?category=...&query=...&limit=200`
  - `GET /api/kline-board?symbol=000001.SH&period=1d&bars=120&at=...&at_index=...&bins=96`
  - `POST /api/kline-board/chip-profile`（支持传 `{symbol, period, at_time, at_index, bins}` 或自定义 `{series: [...], at_index, min_price, max_price}`）
- **L2 独立算子（支持跨时点/跨周期批量对比）**：
  ```bash
  python skills/infra/rooftop-kline-board/operators/kline_board_ops.py compare --symbol 000001.SH --period 1d --points "-60,-20,-1"
  ```
