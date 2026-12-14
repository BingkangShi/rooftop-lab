---
name: rooftop-official-strategy-skill-2-original
title: "RoofTop官方推荐策略skill-2-original"
description: "宏观跨资产量化投研方法论（宏观利率拆解、存量流动性监控、实物贵金属、能源成本通道与全天候组合配比）· 多角色协同分析与多空辩论风控体系"
category: strategy_skill
paradigm: heterogeneous_skill
version: 3.0.0
architecture: "多角色分工协作 + 看多看空对抗辩论 + 风控一票否决"
pit_cutoff: "2026-09-15"
---

# RoofTop官方推荐策略skill-2-original

- **所属投研体系**: `RoofTop官方投研`
- **核心架构**: 多角色分工协作 + 看多看空对抗辩论 + 风控一票否决
- **运行机制**: 模拟专业投委会开会：先由5个专科分析模块分别研究利率、资金面、黄金、原油和科技股，再让“看多方”和“看空方”互相挑刺辩论，砍掉理由不充分的杂音交易，最后由风控官审核通过后才下单。
- **确定性算子库**: [`operators/strategy_operators.py`](operators/strategy_operators.py)
- **回测执行源码**: [`generated_strategy.py`](generated_strategy.py)

## 0. 分层子模块与算子路由索引

- [`subskills/L1_01_Macro_Liquidity.md`](subskills/L1_01_Macro_Liquidity.md) — L1 领域子 Skill · 宏观长端利率拆解与美元存量流动性抽水监控
- [`subskills/L1_02_Commodities_PreciousMetals_Energy.md`](subskills/L1_02_Commodities_PreciousMetals_Energy.md) — L1 领域子 Skill · 实物贵金属央行底与原油边际生产成本三段论
- [`subskills/L1_03_TechRotation_And_20_40_40_Portfolio.md`](subskills/L1_03_TechRotation_And_20_40_40_Portfolio.md) — L1 领域子 Skill · 科技硬件向现金流应用轮动与 20/40/40 全天候仓位铁律
- [`subskills/L2_M_R01_US10Y_3FACTOR.md`](subskills/L2_M_R01_US10Y_3FACTOR.md) — L2 算子子 Skill · 10Y美债三因子拆解与期限溢价紧缩门 (M_R01)
- [`subskills/L2_M_R02_LIQUIDITY_DRAIN_TRIAD.md`](subskills/L2_M_R02_LIQUIDITY_DRAIN_TRIAD.md) — L2 算子子 Skill · 美元流动性三方抢钱与准备金枯竭检测器 (M_R02)
- [`subskills/L2_M_R03_GOLD_CB_FLOOR.md`](subskills/L2_M_R03_GOLD_CB_FLOOR.md) — L2 算子子 Skill · 实物黄金央行托底背离与2Y利率拐点扳机 (M_R03)
- [`subskills/L2_M_R04_WTI_SHALE_BAND.md`](subskills/L2_M_R04_WTI_SHALE_BAND.md) — L2 算子子 Skill · 原油边际生产成本带与通胀反噬三段论 (M_R04)
- [`subskills/L2_M_R05_SEMI_THREE_AXES.md`](subskills/L2_M_R05_SEMI_THREE_AXES.md) — L2 算子子 Skill · 高Beta半导体三板斧与云软件现金流轮动 (M_R05)
- [`subskills/L2_M_R06_PORTFOLIO_20_40_40.md`](subskills/L2_M_R06_PORTFOLIO_20_40_40.md) — L2 算子子 Skill · 全天候 20/40/40 跨资产配置与三档成本止损门 (M_R06)

## 1. Verifiable Subtask Decomposition Contract

| Subtask ID | Objective | Required Inputs | Deliverable & Verification Criterion |
| :--- | :--- | :--- | :--- |
| **`ST1_FUNDAMENTAL_AND_LIQUIDITY_GROUNDING`** | Verify Point-in-Time primary financial statements or macro liquidity plumbing indicators. | `pit_financial_statements`, `macro_yield_and_liquidity_series` | Restored core earnings / 3-factor yield & net liquidity table with exact PIT timestamps. (*Check*: All series timestamps <= t_0; accounting or yield identity residual < 1e-4.) |
| **`ST2_VALUATION_AND_CROWDING_DIAGNOSIS`** | Quantify valuation implied overdraft years, commodity cost bands, and retail crowding (L1+L2). | `Restored core earnings / 3-factor yield & net liquidity table`, `daily_price_and_volume_bars` | Sector valuation percentile, implied overdraft years, and crowding regime classification. (*Check*: Target PE ceiling matches business model taxonomy; crowding score bounded in [0, 100].) |
| **`ST3_PORTFOLIO_SIZING_AND_STOP_LOSS_GATE`** | Construct risk-budgeted allocation weights with explicit invalidation and hard stop-loss levels. | `Sector valuation percentile, implied overdraft years, and crowding regime classification` | Target portfolio weights summing to 1.0 and per-position stop-loss / take-profit triggers. (*Check*: Sum of weights == 1.0; single volatile sector <= 0.40; every tactical position has a stop-loss.) |

## 2. Dependency-Ordered Minimal Sub-Skill Execution Graph

- **Topological Execution Order**: `M_R01_US10Y_3FACTOR` -> `M_R02_LIQUIDITY_DRAIN_TRIAD` -> `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT` -> `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR` -> `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION` -> `M_R06_PORTFOLIO_20_40_40_DISCIPLINE`
- **Context Pruning Efficiency**: Pruned `6` redundant/unverified nodes (`-56.76%` prompt token overhead).

### 2.1 Sub-Skill Node `M_R01_US10Y_3FACTOR` — 10Y美债名义利率三因子拆解与期限溢价紧缩预警
- **Upstream Dependencies**: `ROOT (No upstream dependency)`
- **Activation Trigger**: `IF US10Y_Nominal_20D_Delta > 0 AND 10Y_Breakeven_20D_Delta <= 0 AND (US10Y_TIPS_Real + Term_Premium) / US10Y_Nominal >= 0.45`
- **Input Schema**: `macro_nominal_10y`, `macro_real_10y`, `macro_breakeven_10y`, `macro_term_premium_10y`
- **Output Schema**: `M_R01_US10Y_3FACTOR_SIGNAL`, `M_R01_US10Y_3FACTOR_METRICS`
- **Deterministic Execution Procedure**:
  1. 提取名义长端国债收益率、TIPS实际利率与Breakeven平衡通胀率序列
  2. 计算平衡通胀缺口与隐含期限溢价 Term_Premium = Nominal_10Y - TIPS_10Y - Breakeven_10Y
  3. 检验近20日名义利率变动中实际利率+期限溢价贡献占比是否超过阈值
  4. 若实际利率与期限溢价主导上行，下调高久期高Beta成长权益权重，切换至短久期国债与实物贵金属类别
- **Invalidation Condition**: 央行启动实质性扩表(QE)或收益率曲线控制(YCC)压制长端实际利率与期限溢价
- **Node Pre-Delivery Checks**:
  - [x] 验证恒等式 |US10Y - (TIPS10Y + Breakeven10Y + TermPremium)| < 1e-4
  - [x] 核对数据截面日期 <= t_0，禁止使用 t_0 之后的 FOMC 声明或债市收盘价

### 2.2 Sub-Skill Node `M_R02_LIQUIDITY_DRAIN_TRIAD` — 美元存量流动性“三方抢钱”机制与准备金枯竭预警
- **Upstream Dependencies**: `M_R01_US10Y_3FACTOR`
- **Activation Trigger**: `IF ON_RRP_Buffer_Ratio <= 0.05 AND TGA_Rebuild_Delta > 0 AND CentralBank_Assets_Slope <= 0`
- **Input Schema**: `macro_on_rrp`, `macro_tga`, `macro_cb_balance_sheet`, `sector_high_beta_tech_index`
- **Output Schema**: `M_R02_LIQUIDITY_DRAIN_TRIAD_SIGNAL`, `M_R02_LIQUIDITY_DRAIN_TRIAD_METRICS`
- **Deterministic Execution Procedure**:
  1. 核查隔夜逆回购余额、财政TGA账户余额与央行总资产周频变化
  2. 计算净美元流动性指标 Net_Liquidity = CentralBank_Assets - TGA - ON_RRP 的 4周与12周变化率
  3. 当 ON_RRP 缓冲垫耗尽且 Net_Liquidity 连续转负时，收缩高集中度高Beta硬件敞口
- **Invalidation Condition**: 央行重启扩表或财政账户大幅释放存款补充银行准备金
- **Node Pre-Delivery Checks**:
  - [x] 确认央行总资产、TGA、ON_RRP 单位统一归一化
  - [x] 验证 Net_Liquidity 变动率与历史基准事实分离，不掺杂未来行情

### 2.3 Sub-Skill Node `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT` — 实物贵金属央行托底背离识别与短端利率/期限利差主升浪扳机
- **Upstream Dependencies**: `M_R01_US10Y_3FACTOR`
- **Activation Trigger**: `IF (Gold_ETF_Flow_Delta_4W < 0 AND Gold_Close >= 0.985 * Gold_MA60) OR (Short_2Y_Yield_10D_Slope <= -0.05 AND Spread_10Y_2Y_10D_Delta >= 0.04)`
- **Input Schema**: `commodity_gold_price_ratio_ma60`, `etf_physical_flow_4w`, `macro_short_2y_yield`, `macro_10y_2y_spread`
- **Output Schema**: `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT_SIGNAL`, `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT_METRICS`
- **Deterministic Execution Procedure**:
  1. 计算实物贵金属基准价格相对于20日/60日均线的偏离比率（Close / MA60）
  2. 跟踪短端2Y国债收益率近10日斜率及10Y-2Y期限利差走阔幅度
  3. 在央行托底支撑区（Close >= 0.985 * MA60）建立无杠杆底仓，在短端利率触顶与利差走阔确认时执行右侧加仓；对高波动弹性品种在触及滚动60日上轨阻力区时锁定杠杆浮盈
- **Invalidation Condition**: 贵金属基准收盘有效跌破MA60支撑区（下破后反抽不过再次下杀，非单针探底插针）且短端实际利率继续创出滚动新高
- **Node Pre-Delivery Checks**:
  - [x] 确认贵金属价格输入已按60日均线归一化（消除绝对价格水平锚定偏差）
  - [x] 区分单针探底插针与反抽不过的有效跌破

### 2.4 Sub-Skill Node `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR` — 原油边际生产成本带锚定与地缘供给冲击非线性传导三段论
- **Upstream Dependencies**: `ROOT (No upstream dependency)`
- **Activation Trigger**: `IF Crude_To_Marginal_Cost_Ratio <= 1.05 (Cost Floor) OR (Inventory_Drawdown AND Price >= MA20 AND Crude_To_Marginal_Cost_Ratio in [1.08, 1.28]) OR Crude_To_Marginal_Cost_Ratio >= 1.30`
- **Input Schema**: `commodity_crude_price`, `commodity_crude_ma20`, `commodity_marginal_breakeven_cost`
- **Output Schema**: `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR_SIGNAL`, `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR_METRICS`
- **Deterministic Execution Procedure**:
  1. 计算原油价格相对于滚动边际生产成本基准的比值 Crude_Cost_Ratio = Price / Marginal_Cost 与 Price / MA20
  2. 判定当前所处三段式状态：成本底仓带（<=1.05）、补库顺势波段带（1.08–1.28 且 >= MA20）、过热反噬权益带（>=1.30）
  3. 严格执行三段式仓位纪律：底仓长拿、波段加仓挂硬止损、冲击过热带分批止盈并防御股市回撤
- **Invalidation Condition**: 原油收盘有效跌破波段止损阈值（Price < MA20 且跌破 1.08 倍边际成本线）或主产国大幅增产改变供给曲线
- **Node Pre-Delivery Checks**:
  - [x] 确认原油价格已通过边际生产成本归一化为无量纲比值 cost_ratio
  - [x] 检查高能源溢价（cost_ratio >= 1.28）对降息空间与股指箱体的负向约束

### 2.5 Sub-Skill Node `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION` — 科技产业链“高资本开支硬件向现金流应用轮动”与高Beta硬件风控三板斧
- **Upstream Dependencies**: `M_R02_LIQUIDITY_DRAIN_TRIAD`
- **Activation Trigger**: `IF Hardware_Index_Upside_To_60D_High <= 4.0% AND Software_Cloud_vs_Hardware_20D_Spread >= +2.0%`
- **Input Schema**: `sector_hardware_close`, `sector_hardware_high_60d`, `sector_hardware_ret_20d`, `sector_cloud_software_ret_20d`
- **Output Schema**: `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION_SIGNAL`, `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION_METRICS`
- **Deterministic Execution Procedure**:
  1. 计算下游现金流软件/云服务板块相对上游半导体硬件板块的20日超额收益差（Cloud_vs_Semi_Spread_20D）
  2. 计算硬件板块当前价格距离过去60日最高点压力位的百分比空间 Upside_Room_Pct = (High_60D - Close) / Close
  3. 当上方空间 <= 4%（盈亏比恶化）或应用端相对强弱金叉走扩时，触发三板斧风控，收缩上游硬件敞口并切换至低波现金流软件或国债防守
- **Invalidation Condition**: 上游硬件板块估值与拥挤度充分回调出清（回落至MA60支撑且盈亏比空间 > 15%）且新一轮资本开支增速上修
- **Node Pre-Delivery Checks**:
  - [x] 核对距离上方60日密集成交压力区空间是否 <= 4%，严禁在低盈亏比位置追高
  - [x] 确保持仓拆分为零风险底仓与浮盈波段仓，不把止盈减仓混淆为清仓做空底仓

### 2.6 Sub-Skill Node `M_R06_PORTFOLIO_20_40_40_DISCIPLINE` — 宏观全天候 20/40/40 跨品类分散配置与三档成本铁血止损纪律
- **Upstream Dependencies**: `M_R01_US10Y_3FACTOR`, `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT`, `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION`
- **Activation Trigger**: `ALWAYS_ACTIVE_PORTFOLIO_GATE: Single_Sector_Weight <= 40% AND Tactical_Position_Has_Hard_Stop == True`
- **Input Schema**: `portfolio_category_weights`, `sector_correlation_matrix`, `position_drawdown_from_entry`
- **Output Schema**: `M_R06_PORTFOLIO_20_40_40_DISCIPLINE_SIGNAL`, `M_R06_PORTFOLIO_20_40_40_DISCIPLINE_METRICS`
- **Deterministic Execution Procedure**:
  1. 审计当前组合在实物贵金属、行业成长权益、宽基与主权国债三类资产中的权重偏离度
  2. 对任何偏离 > 15% 或相关性重叠 > 40% 的单一高波行业执行再平衡剪枝
  3. 验证所有波段加仓指令是否同时绑定硬止损回撤阈值与第一目标止盈位
- **Invalidation Condition**: 仅当宏观流动性扩张与行业估值出清共振时，允许将国债/现金防守仓位适度向宽基与主线权益倾斜
- **Node Pre-Delivery Checks**:
  - [x] 验证组合权重之和恒等于 1.0 (100%) 且单一高波行业权重 <= 40%
  - [x] 验证所有波段/杠杆策略均显式包含比例硬止损位与失效条件

## 3. Global Pre-Delivery Check Gate (Mandatory Before Output)

- **Gate Status**: `PASSED`
- **Mandatory Verification Checklist**:
  - [x] Accounting & Yield Decomposition Identity Check (|Residual| <= 1e-4)
  - [x] Sector Valuation Ceiling & Non-Negative Implied Profit Bound Check
  - [x] Portfolio Weight Conservation (sum == 1.0) & Concentration Limit Check
  - [x] Point-in-Time Source Citation & Invalidation Condition Completeness Check
  - [x] [M_R01_US10Y_3FACTOR] 验证恒等式 |US10Y - (TIPS10Y + Breakeven10Y + TermPremium)| < 1e-4
  - [x] [M_R01_US10Y_3FACTOR] 核对数据截面日期 <= t_0，禁止使用 t_0 之后的 FOMC 声明或债市收盘价
  - [x] [M_R02_LIQUIDITY_DRAIN_TRIAD] 确认央行总资产、TGA、ON_RRP 单位统一归一化
  - [x] [M_R02_LIQUIDITY_DRAIN_TRIAD] 验证 Net_Liquidity 变动率与历史基准事实分离，不掺杂未来行情
  - [x] [M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT] 确认贵金属价格输入已按60日均线归一化（消除绝对价格水平锚定偏差）
  - [x] [M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT] 区分单针探底插针与反抽不过的有效跌破
