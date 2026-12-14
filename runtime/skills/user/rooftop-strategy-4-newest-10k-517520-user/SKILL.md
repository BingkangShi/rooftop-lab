---
name: rooftop-strategy-4-newest-10k-517520
title: "RoofTop官方推荐策略skill-4-newest（1万本金·2000元517520黄金股ETF起点）"
category: strategy_skill
tags: ["黄金股底仓"]
tag_en: "gold-etf-base"
forked_from_official: "rooftop-official-strategy-skill-4-newest-official"
base_skill_name: "rooftop-official-strategy-skill-4-newest"
version_tag: "20261207_0300"
description: "完整照抄RoofTop Lab官方推荐策略 skill-4-newest（版本 20261207_0300 · 历史错题本反事实比对 + 极端行情尾部回撤强控），将初始账户起点锚定为 10,000 元 RMB（已持有 2,000 元 517520 黄金股ETF永赢 [20.0%] + 8,000 元可用现金 [80.0%]）。"
version: "2.3.0-20261207_0300-user-10k-517520"
architecture: "历史错题本反事实比对 + 极端行情尾部回撤强控（1万本金·20%黄金股ETF实盘起点）"
initial_capital_cny: 10000
initial_gold_etf_symbol: "517520"
initial_gold_etf_name: "黄金股ETF永赢"
initial_gold_etf_amount_cny: 2000
initial_gold_etf_weight: 0.20
initial_cash_cny: 8000
initial_cash_weight: 0.80
updated_at: "2026-12-08 01:58:00+08:00"
backtest_policy: "client_side_only"
---
## 0. 用户域账户初始资金与持仓起点契约（10,000 RMB · 2,000 元 `517520` 黄金股ETF永赢起点）

> **策略克隆声明（本机用户域专属）**：本策略 **100% 完整照抄** RoofTop Lab官方推荐 **`RoofTop官方推荐策略skill-4-newest`**（版本 `20261207_0300` · 历史错题本反事实比对 + 极端行情尾部回撤强控）的全部 L0 总控路由、3 个 L1 领域模块、6 个 L2 确定性量化算子与每日最新投研语料增量规则，**仅将账户与持仓起点（`t = 0`）修改为您当前的真实持仓状态**。

| 初始账户字段 | 参数设定值 | 执行与风控约束说明 |
| :--- | :--- | :--- |
| **账户初始总资金 (`initial_capital_cny`)** | `¥10,000.00` (`10,000 RMB`) | 本机用户域策略标准起步本金基准 |
| **起点已持仓标的 (`t = 0` Initial Holding)** | `517520`（**黄金股ETF永赢**） | 初始持仓市值 **`¥2,000.00`**，占总资金权重 **`20.00%` (`0.20`)** |
| **起点可用现金 (`t = 0` Initial Cash)** | **`¥8,000.00`** | 占总资金权重 **`80.00%` (`0.80`)**，作为待建仓与轮动安全垫资金 |
| **起点底仓承接机制 (`517520` Binding)** | `M_R03 + M_R06 (20/40/40)` | 天然契合本策略 `M_R06` 全天候 `20% 贵金属/黄金 + 40% 行业科技ETF + 40% 宽基与国债现金` 的 `20%` 黄金标准底仓，并受 `M_R03` MA60 韧性门与 `6.5%` 波段硬止损保护；剩余 `8,000` 元现金按严格因果（无未来函数）节奏切入 `skill-4-newest` 目标组合 |

## 1. Seven-Layer Cognitive Portfolio Engine Architecture

| Layer | Core Responsibility & Epistemic Boundary |
| :--- | :--- |
| **Layer 1: Multi-Market Primary Data Ingestion** | Cross-market OHLCV, 3-statement filings, UST auction XML, 宏观统计数据库 & ETF share flows |
| **Layer 2: Point-in-Time Epistemic Cleansing** | Notice-date lag alignment, FX & non-recurring item restoration, unit normalization |
| **Layer 3: D1 Fundamental Data Cognition** | Forensic balance-sheet auditing (Inventory + Prepayments) & UST 3-factor decomposition |
| **Layer 4: D2 Advanced Logic & Valuation Bands** | Implied PE overdraft years, 10Y dividend channel, Chive L1-L5 crowding & 2Y curve pivot |
| **Layer 5: D3 Cross-Market & Supply-Chain Deduction** | Upstream vs module margin transmission, Hormuz/crude non-linear loop, AI hardware-to-cloud shift |
| **Layer 6: D4 Dynamic Portfolio Construction** | 20/40/40 macro allocation or Dividend-Tech barbell (8:2 / 5:5 / 3:7) with cluster overlap check |
| **Layer 7: Circuit-Breaker & Post-Mortem Attribution Loop** | 3-tier cost stop-loss enforcement, landmine avoidance recall, and realized alpha attribution |

## 2. Four-Dimensional Cognitive Spectrum (`D1 -> D2 -> D3 -> D4`)

### 2.1 维度一：基础数据认知 (Fundamental Data Cognition) (`D1_fundamental_cognition` | Mapped to Layer 1, Layer 2, Layer 3)
- **Core Cognitive Principles**:
  - 名义美债收益率必须拆解为 10Y TIPS 实际利率 + 10Y Breakeven 通胀预期 + 期限溢价三因子
  - 黄金唯一定价基准锚定国际标准化黄金期货与低溢价实物资产类别（ARCHETYPE_PHYSICAL_GOLD），原油锚定页岩油全周期边际开采成本比值（ARCHETYPE_CRUDE_ENERGY）
  - 非农与通胀数据核验必须剔除政府雇佣与统计口径水分，跟踪仓储物流与餐饮真实高频客流
- **Bound Operational Rules**:
  - **`M_R01_US10Y_3FACTOR` (10Y美债名义利率三因子拆解与期限溢价紧缩预警)**: Trigger `IF US10Y_Nominal_20D_Delta > 0 AND 10Y_Breakeven_20D_Delta <= 0 AND (US10Y_TIPS_Real + Term_Premium) / US10Y_Nominal >= 0.45` -> Target `ARCHETYPE_LONG_DURATION_TECH_EQ, ARCHETYPE_SOVEREIGN_BOND, ARCHETYPE_PHYSICAL_GOLD` (*Invalidation*: 央行启动实质性扩表(QE)或收益率曲线控制(YCC)压制长端实际利率与期限溢价)
- **Mandatory Diagnostic Checklist**:
  - [x] 核对美债三因子残差及 ON RRP / TGA / 银行准备金周度流量表
  - [x] 区分黄金 ETF 资金流出与全球央行资产负债表实物购金托底

### 2.2 维度二：高阶逻辑分析 (Advanced Logic Analysis) (`D2_advanced_logic` | Mapped to Layer 4)
- **Core Cognitive Principles**:
  - 紧盯 2Y 美债收益率触顶回落与 10Y-2Y 期限利差走阔作为黄金主升浪核心宏观扳机
  - 利用周线/月线双头结构、前高密集成交压力区计算盈亏比（距离强阻力 < 3%-4% 坚决不追高）
  - 严格区分单针探底插针与反抽不过的收盘有效跌破
- **Bound Operational Rules**:
  - **`M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT` (实物贵金属央行托底背离识别与短端利率/期限利差主升浪扳机)**: Trigger `IF (Gold_ETF_Flow_Delta_4W < 0 AND Gold_Close >= 0.985 * Gold_MA60) OR (Short_2Y_Yield_10D_Slope <= -0.05 AND Spread_10Y_2Y_10D_Delta >= 0.04)` -> Target `ARCHETYPE_PHYSICAL_GOLD, ARCHETYPE_PRECIOUS_METALS` (*Invalidation*: 贵金属基准收盘有效跌破MA60支撑区（下破后反抽不过再次下杀，非单针探底插针）且短端实际利率继续创出滚动新高)
- **Mandatory Diagnostic Checklist**:
  - [x] 计算标的价格距上方60日密集成交压力区百分比空间
  - [x] 检查汇率干预信号与美元指数二次抬头背离结构

### 2.3 维度三：跨市场与产业链策略推演 (Cross-Market & Supply-Chain Strategy Deduction) (`D3_cross_market_deduction` | Mapped to Layer 5)
- **Core Cognitive Principles**:
  - 美债、美股、AI企业债“三方抢夺存量准备金”推演：当 ON RRP 枯竭且不扩表时，高估值科技与半导体必遭流动性抽水
  - 航运咽喉与原油三段式非线性传导：页岩油边际成本底仓区（Ratio <= 1.02）-> 补库波段区（1.08~1.25，跌破1.08硬止损）-> 滞胀冲击区（Ratio >= 1.35）挤压亚洲出口国美元流动性并压制股指
  - AI产业链内部从高CapEx算力硬件（ARCHETYPE_AI_SEMI_HARDWARE）向具备自由现金流与Token定价权的AI云软件服务（ARCHETYPE_AI_CLOUD_MONETIZATION）轮动
- **Bound Operational Rules**:
  - **`M_R02_LIQUIDITY_DRAIN_TRIAD` (美元存量流动性“三方抢钱”机制与准备金枯竭预警)**: Trigger `IF ON_RRP_Buffer_Ratio <= 0.05 AND TGA_Rebuild_Delta > 0 AND CentralBank_Assets_Slope <= 0` -> Target `ARCHETYPE_HIGH_BETA_TECH_HARDWARE, ARCHETYPE_SOVEREIGN_BOND` (*Invalidation*: 央行重启扩表或财政账户大幅释放存款补充银行准备金)
  - **`M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR` (原油边际生产成本带锚定与地缘供给冲击非线性传导三段论)**: Trigger `IF Crude_To_Marginal_Cost_Ratio <= 1.05 (Cost Floor) OR (Inventory_Drawdown AND Price >= MA20 AND Crude_To_Marginal_Cost_Ratio in [1.08, 1.28]) OR Crude_To_Marginal_Cost_Ratio >= 1.30` -> Target `ARCHETYPE_ENERGY_COMMODITY, ARCHETYPE_BROAD_EQUITY_INDEX` (*Invalidation*: 原油收盘有效跌破波段止损阈值（Price < MA20 且跌破 1.08 倍边际成本线）或主产国大幅增产改变供给曲线)
- **Mandatory Diagnostic Checklist**:
  - [x] 跟踪 Cloud/Semi 相对强弱曲线与 AI 巨头企业债发行利差
  - [x] 执行 10Y 美债对美股与亚洲高集中度半导体市场的三情景压力测试

### 2.4 维度四：动态组合诊断与归因 (Dynamic Portfolio Diagnosis & Attribution) (`D4_portfolio_attribution` | Mapped to Layer 6, Layer 7)
- **Core Cognitive Principles**:
  - 宏观全天候 20/40/40 标准组合：20%实物贵金属与资源对冲 + 40%景气行业组合 + 40%宽基与短久期国债现金，严禁单一半导体主题超配重叠
  - 三档持仓成本纪律：极低成本底仓锁死不动、中高成本无杠杆支撑位仅加一次并做T降本、杠杆仓位“不设止损=不开仓”
  - 半导体风控三板斧：先卖全部浮盈锁利仅留底仓、高位绝不加仓、高危流动性窗口进一步减仓
- **Bound Operational Rules**:
  - **`M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION` (科技产业链“高资本开支硬件向现金流应用轮动”与高Beta硬件风控三板斧)**: Trigger `IF Hardware_Index_Upside_To_60D_High <= 4.0% AND Software_Cloud_vs_Hardware_20D_Spread >= +2.0%` -> Target `ARCHETYPE_HIGH_BETA_TECH_HARDWARE, ARCHETYPE_CASHFLOW_CLOUD_SOFTWARE` (*Invalidation*: 上游硬件板块估值与拥挤度充分回调出清（回落至MA60支撑且盈亏比空间 > 15%）且新一轮资本开支增速上修)
  - **`M_R06_PORTFOLIO_20_40_40_DISCIPLINE` (宏观全天候 20/40/40 跨品类分散配置与三档成本铁血止损纪律)**: Trigger `ALWAYS_ACTIVE_PORTFOLIO_GATE: Single_Sector_Weight <= 40% AND Tactical_Position_Has_Hard_Stop == True` -> Target `ARCHETYPE_PHYSICAL_GOLD, ARCHETYPE_SECTOR_EQUITY_ETF, ARCHETYPE_SOVEREIGN_BOND` (*Invalidation*: 仅当宏观流动性扩张与行业估值出清共振时，允许将国债/现金防守仓位适度向宽基与主线权益倾斜)
- **Mandatory Diagnostic Checklist**:
  - [x] 聚类诊断跨市场持仓是否存在隐性半导体/单一Beta敞口重叠 (>40%)
  - [x] 核验所有波段与杠杆多单是否已挂载基于ATR或均线比例的硬止损门控及第一目标止盈减半指令

## 3. Dynamic Portfolio Attribution & Drawdown Circuit-Breakers

- **CB-1 [Leverage Hard Stop]: Any leveraged tactical trade without a pre-attached scale-invariant stop-loss (e.g., Crude_To_Marginal_Cost_Ratio < 1.08, Gold Price/MA60 < 0.97) is automatically rejected.**
- **CB-2 [Single-Theme Concentration Cap]: Combined semiconductor & AI hardware exposure (ARCHETYPE_AI_SEMI_HARDWARE) cannot exceed 40% of total NAV.**
- **CB-3 [Reward-to-Risk Gate]: Block new long entries when price is within 3.5% below major multi-month resistance.**

## 5. 每日最新投研规则增量快照 (`20261207_0300` · 截止 `2026-12-07`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（宏观跨资产 · 历史错题反事实比对与尾部风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-4-original` -> 最新每日更新版 `rooftop-official-strategy-skill-4-newest`（版本标识 `20261207_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-07 03:00:23+08:00`
- **语料参考水位线**: 新增文档 `0` 篇（参考窗口 `6` 篇 + 已预提炼结构化方法 `12` 条）

### 5.1 最新投研语料增量规则
- **[2026-10-02] 通过通胀就业数据、MOVE与CTA仓位判断2年期美债利率回调风险（已核验结构化方法）**: 执行步骤：观察PCE、就业等数据是否弱于预期。 -> 若数据弱于预期，判断加息预期下降、2年期国债利率可能下跌。 -> 观察MOVE美债波动率指数是否偏高，以评估2年期国债利率回调可能性。 -> 观察高盛债券CTA的10年期美债空头头寸是否拉满；若经济数据不支持高利率，判断CTA反转可能推动债券价格上涨、利率下跌。；失效边界：未说明。
- **[2026-09-29] 地产股仓位管理（已核验结构化方法）**: 执行步骤：目前用5%的仓位布局地产公司的股票。 -> 如果股价大幅回调，考虑把5%的仓位扩大至10%以下。 -> 没有大幅回调，就不考虑扩大仓位。；失效边界：未说明。
- **[2026-09-29] 长期布局地产股的选股规则（已核验结构化方法）**: 执行步骤：如果想长期布局地产股，只买国资和央企。；失效边界：未说明。
- **[2026-09-29] 地产股布局与仓位管理（已核验结构化方法）**: 执行步骤：区分地产股与房价，不把布局地产股视为看多房价。 -> 长期布局地产股时只买国资和央企。 -> 当前用5%的仓位布局地产公司股票。 -> 若股价大幅回调，考虑把5%的仓位扩大至10%以下；没有大幅回调则不扩大仓位。；失效边界：没有大幅回调，就不考虑扩大仓位；作者未说明其他失效条件。。
- **[2026-09-29] 黄金与金矿股风险控制（已核验结构化方法）**: 执行步骤：在COMEX黄金期货价格逼近4800、10年期与2年期美债利差已回调时，采取保守策略，不激进、不追高。 -> 对追高金矿股且成本较高者，考虑止盈一部分。 -> 对成本较低者，继续等待市场选择方向。；失效边界：未说明；作者仅给出成本高低和是否追高的条件。。
- **[2026-11-23] 现在是黄仁勋的“日后招安”？（最新投研语料增量规则）**: 当党争全面渗透股市，周末就成了必须躲避的风险；“秋后祭旗，日后招安”，现在走到了“招安”这一步
- **[2026-10-11] 估值水平 vs 盈利预期，市场风险，关注下周走势，美元指数，半导体，黄金 (2-3)（最新投研语料增量规则）**: 未来一周尤其周一至周四较为关键，美国CPI与上证3741、COMEX黄金4259及科创/SOXX回踩共同决定短期方向；上证跌破3741应降低3600以上仓位并关注3600支撑；黄金统一以COMEX/纽约金口径分析，中长期基本面偏看好且处于筑底阶段，但短期受CPI和美元指数扰动
- **[2026-10-09] 估值水平 VS 盈利预期，市场风险，美元指数，半导体，黄金 (1-2)（最新投研语料增量规则）**: OpenAI年化收入显著低于媒体口径，引发美股、美债利率与美元指数同跌，显示市场主线是美债、美股与企业债三方争夺资金；AI盈利不及预期会压跌美股，并推动机构买入美债、压低名义与实际利率；2026年主要杀美股估值，2027年可能转向杀盈利预期
