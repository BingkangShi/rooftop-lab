---
name: rooftop-strategy-2-newest-10k-517520
title: "RoofTop官方推荐策略skill-2-newest（1万本金·2000元517520黄金股ETF起点）"
category: strategy_skill
tags: ["黄金股底仓"]
tag_en: "gold-etf-base"
forked_from_official: "rooftop-official-strategy-skill-2-newest-official"
base_skill_name: "rooftop-official-strategy-skill-2-newest"
version_tag: "20261207_0300"
description: "完整照抄RoofTop Lab官方推荐策略 skill-2-newest（版本 20261207_0300 · 多角色分工协作 + 看多看空对抗辩论 + 风控一票否决），将初始账户起点锚定为 10,000 元 RMB（已持有 2,000 元 517520 黄金股ETF永赢 [20.0%] + 8,000 元可用现金 [80.0%]）。"
version: "2.3.0-20261207_0300-user-10k-517520"
architecture: "多角色分工协作 + 看多看空对抗辩论 + 风控一票否决（1万本金·20%黄金股ETF实盘起点）"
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

> **策略克隆声明（本机用户域专属）**：本策略 **100% 完整照抄** RoofTop Lab官方推荐 **`RoofTop官方推荐策略skill-2-newest`**（版本 `20261207_0300` · 多角色分工协作 + 看多看空对抗辩论 + 风控一票否决）的全部 L0 总控路由、3 个 L1 领域模块、6 个 L2 确定性量化算子与每日最新投研语料增量规则，**仅将账户与持仓起点（`t = 0`）修改为您当前的真实持仓状态**。

| 初始账户字段 | 参数设定值 | 执行与风控约束说明 |
| :--- | :--- | :--- |
| **账户初始总资金 (`initial_capital_cny`)** | `¥10,000.00` (`10,000 RMB`) | 本机用户域策略标准起步本金基准 |
| **起点已持仓标的 (`t = 0` Initial Holding)** | `517520`（**黄金股ETF永赢**） | 初始持仓市值 **`¥2,000.00`**，占总资金权重 **`20.00%` (`0.20`)** |
| **起点可用现金 (`t = 0` Initial Cash)** | **`¥8,000.00`** | 占总资金权重 **`80.00%` (`0.80`)**，作为待建仓与轮动安全垫资金 |
| **起点底仓承接机制 (`517520` Binding)** | `M_R03 + M_R06 (20/40/40)` | 天然契合本策略 `M_R06` 全天候 `20% 贵金属/黄金 + 40% 行业科技ETF + 40% 宽基与国债现金` 的 `20%` 黄金标准底仓，并受 `M_R03` MA60 韧性门与 `6.5%` 波段硬止损保护；剩余 `8,000` 元现金按严格因果（无未来函数）节奏切入 `skill-2-newest` 目标组合 |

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

## 5. 每日最新投研规则增量快照 (`20261207_0300` · 截止 `2026-12-07`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（宏观跨资产 · 多角色协同分析与多空辩论风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-2-original` -> 最新每日更新版 `rooftop-official-strategy-skill-2-newest`（版本标识 `20261207_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-07 03:00:20+08:00`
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
