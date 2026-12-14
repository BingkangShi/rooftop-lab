# 插件固定功能手册 1：K线看板与动态筹码分布（K-Line Board）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **配套 `infra` 域 Skill**：[`rooftop-kline-board`](../skills/infra/rooftop-kline-board/SKILL.md)
- **对应可视化面板**：`rooftop_open_panel(panel="overview")`（**总览**视图独立全页 K 线看板 & 运行中策略总市值 K 线页签）

---

## 1. 功能定位与核心特性

**K线看板与动态筹码分布（K-Line Board）** 是 RoofTop Lab 面向多市场标的（A 股指数/个股/场内 ETF、港股指数、美股指数、加密资产 BTC/ETH，以及运行中盯盘策略的组合总市值序列）构建的高精度可视化与命令行分析模块：

1. **分钟级至年K全周期覆盖（13 档标准周期）**：
   - **日内与分时序列**：`time`（分时）、`5d`（五日分时）、`1m`、`5m`、`15m`、`30m`、`60m`、`120m`（严格遵循各市场开盘时段切桶：A 股 `09:30–11:30, 13:00–15:00` 绝不跨午休拼接；港股 `09:30–12:00, 13:00–16:00`；美股按 `America/New_York` 交易日对齐；加密资产 24h 连续切桶）。
   - **日频及以上长周期序列**：`1d`（日K）、`1w`（周K）、`1mo`（月K）、`1q`（季K）、`1y`（年K）。
   - *注：场外公募基金（`FUND.*`）仅具备日频公布净值（NAV），不适用分钟级盘口与成交量筹码模型。*

2. **全周期纵轴对齐 120 分箱动态筹码分布（Y-Axis Aligned Chip Distribution）**：
   - 筹码分布图与左侧主 K 线画布**严格共享同一价格纵轴（Y-Axis Price Scale）**，无论滚轮缩放、拖拽平移还是切换分钟线/日线/周线/年线，每一个价格分箱的筹码峰谷都与左侧 K 线实体高低点像素级水平对齐。
   - 基于 **120 价格分箱（120 Price Bins）+ 三角核成交密度分布 + 换手衰减模型**，实时计算并标注：
     - **获利盘比例（Profit Ratio %）** 与当前收盘/悬停价上下方筹码着色区分；
     - **平均持仓成本（Average Cost）** 峰值锚点；
     - **90% 与 70% 筹码集中度区间（90% / 70% Concentration Band & Compactness）**，用于识别底部单峰密集突破或高位双峰派发背离。

3. **鼠标悬停时刻因果筹码追踪（Hover-Bar Causal Chip Tracking）**：
   - 当用户在 K 线画布上移动十字光标悬停于任意历史 K 线 `T_hover` 时，右侧筹码分布面板**实时重算截至 `T_hover` 当刻（`t <= T_hover`）的历史筹码结构**，绝不混入 `t > T_hover` 的未来成交数据。
   - 移出画布后自动恢复至最新一根 K 线的实时筹码分布快照，支持在复盘任意历史变盘节点时直观检验当时的真实筹码支撑与套牢盘压力。

4. **多指标叠加与持仓风控纪律线联动**：
   - 主图支持均线簇（MA5 / MA10 / MA20 / MA60）及持仓 **成本线、硬止损红线、移动止损线、目标止盈线** 叠加；
   - 副图支持 **成交量 / 成交额（Volume / Amount）**、**MACD**、**KDJ** 等技术指标同步缩放联动。

---

## 2. CLI 调用指南（`kline-board` 与 `quant kline`）

宿主 Coding Agent 可通过专用 `kline-board` 子命令（详见 [`rooftop-kline-board` Skill](../skills/infra/rooftop-kline-board/SKILL.md)）或统一工具 `quant kline|quotes` 获取结构化 JSON 数据与自定义看板链接。

### 2.1 `kline-board` 专用看板 CLI

```powershell
# 1. 列出当前看板支持的全球核心指数、自选池与研究池标的目录
python -m app.cli --json kline-board symbols

# 2. 查看指定标的与周期的 K 线序列、均线指标与最新报价摘要（支持 1m/5m/15m/30m/60m/120m/1d/1w/1mo/1q/1y）
python -m app.cli --json kline-board show --symbol 510300 --period 1d
python -m app.cli --json kline-board show --symbol 600036 --period 30m

# 3. 计算指定标的在特定周期（及可选历史截止时刻/K线索引）的 120 分箱动态筹码分布与集中度指标
python -m app.cli --json kline-board chip --symbol 510300 --period 1d
python -m app.cli --json kline-board chip --symbol HKI.HSTECH --period 1w

# 4. 生成可直接打开定位至目标标的、周期与自定义多标的看板视图的本地 Sidecar URL
python -m app.cli --json kline-board url --symbol 510300 --period 60m
```

*(macOS / Linux 环境同样可直接执行 `./CLI/rooftop-lab --json kline-board symbols|show|chip|url ...`)*

### 2.2 `rooftop_quant_lab` MCP 工具与 `quant` CLI 等价调用

```powershell
# 获取多标的实时盘口快照
python -m app.cli --json quant quotes --symbols "000001.SH,399001.SZ,510300,HKI.HSTECH,USI.IXIC,CRYPTO.BTCUSD"

# 获取指定周期完整图表载荷（含 K 线 OHLCV 与筹码分布输入序列）
python -m app.cli --json quant kline --symbol 510300 --period 1d
python -m app.cli --json quant kline --symbol 510300 --period minutes --params "{\"limit\": 240}"
```

对应 MCP 工具调用参数示例（`rooftop_quant_lab`）：
```json
{
  "operation": "kline",
  "symbol": "510300",
  "period": "60m"
}
```

---

## 3. 支持的市场代码规范速查

| 市场类别 | 代码格式示例 | 支持周期范围 | 说明 |
| :--- | :--- | :--- | :--- |
| **A 股核心指数** | `000001.SH`（上证）、`399001.SZ`（深成指）、`399006.SZ`（创业板）、`000688.SH`（科创50）、`BJSE.899050`（北证50） | 分时、分钟级（`1m`–`120m`）、`1d`–`1y` | 北京时间交易时段切桶 |
| **A 股个股与场内 ETF** | `510300`（沪深300ETF）、`512800`（银行ETF）、`600036`（招商银行） | 分时、分钟级（`1m`–`120m`）、`1d`–`1y` | 支持六位简码或带交易所前缀代码 |
| **港股指数** | `HKI.HSI`（恒生指数）、`HKI.HSTECH`（恒生科技） | 分时、日频及以上（按本地缓存粒度覆盖分钟线） | 港股早午盘 `09:30–12:00, 13:00–16:00` |
| **美股指数与标的** | `USI.DJI`（道琼斯）、`USI.GSPC`（标普500）、`USI.IXIC`（纳斯达克） | 日频及以上（`1d`–`1y`）及可用分钟序列 | 自动按美东夏令时/冬令时对齐交易日 |
| **加密资产** | `CRYPTO.BTCUSD`、`CRYPTO.ETHUSD` | 24h 全时段序列与 `1d`–`1y` | 全天候连续交易切桶 |
| **主权国债收益率** | `CNGB.1Y`、`CNGB.2Y`、`CNGB.10Y`、`UST.2Y`、`UST.10Y` | 日频收益率序列（单位：`%` 年化收益率） | 用于宏观流动性锚定，非债券净价 |

---

## 4. Agent 分析与使用红线

1. **严禁伪造未缓存周期数据**：若某境外指数或场外基金（`FUND.*`）无分钟级成交量数据，必须如实说明仅支持日频序列分析，不得外推编造分钟级筹码峰。
2. **因果复盘纪律**：在配合数据处理 Skill（如 `da-60d-resistance-double-top`、`da-chip-divergence-nonparam`）复盘历史压力位时，必须以事件发生当日及之前的因果筹码分布为准，严禁引用事后成交筹码反推事前支撑位。
