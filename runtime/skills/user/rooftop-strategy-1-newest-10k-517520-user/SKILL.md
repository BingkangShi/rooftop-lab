---
name: rooftop-strategy-1-newest-10k-517520
title: "RoofTop官方推荐策略skill-1-newest（1万本金·2000元517520黄金股ETF起点）"
category: strategy_skill
tags: ["黄金股底仓"]
tag_en: "gold-etf-base"
forked_from_official: "rooftop-official-strategy-skill-1-newest-official"
base_skill_name: "rooftop-official-strategy-skill-1-newest"
version_tag: "20261207_0300"
description: "完整照抄RoofTop Lab官方推荐策略 skill-1-newest（版本 20261207_0300 · 经验规则自演进 + 历史相似行情记忆调权），将初始账户起点锚定为 10,000 元 RMB（已持有 2,000 元 517520 黄金股ETF永赢 [20.0%] + 8,000 元可用现金 [80.0%]）。"
version: "2.3.0-20261207_0300-user-10k-517520"
architecture: "经验规则自演进 + 历史相似行情记忆调权（1万本金·20%黄金股ETF实盘起点）"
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

> **策略克隆声明（本机用户域专属）**：本策略 **100% 完整照抄** RoofTop Lab官方推荐 **`RoofTop官方推荐策略skill-1-newest`**（版本 `20261207_0300` · 经验规则自演进 + 历史相似行情记忆调权）的全部 L0 总控路由、3 个 L1 领域模块、6 个 L2 确定性量化算子与每日最新投研语料增量规则，**仅将账户与持仓起点（`t = 0`）修改为您当前的真实持仓状态**。

| 初始账户字段 | 参数设定值 | 执行与风控约束说明 |
| :--- | :--- | :--- |
| **账户初始总资金 (`initial_capital_cny`)** | `¥10,000.00` (`10,000 RMB`) | 本机用户域策略标准起步本金基准 |
| **起点已持仓标的 (`t = 0` Initial Holding)** | `517520`（**黄金股ETF永赢**） | 初始持仓市值 **`¥2,000.00`**，占总资金权重 **`20.00%` (`0.20`)** |
| **起点可用现金 (`t = 0` Initial Cash)** | **`¥8,000.00`** | 占总资金权重 **`80.00%` (`0.80`)**，作为待建仓与轮动安全垫资金 |
| **起点底仓承接机制 (`517520` Binding)** | `M_R03 + M_R06 (20/40/40)` | 天然契合本策略 `M_R06` 全天候 `20% 贵金属/黄金 + 40% 行业科技ETF + 40% 宽基与国债现金` 的 `20%` 黄金标准底仓，并受 `M_R03` MA60 韧性门与 `6.5%` 波段硬止损保护；剩余 `8,000` 元现金按严格因果（无未来函数）节奏切入 `skill-1-newest` 目标组合 |

## 1. Parametric Skill State & Validation-Gated Execution Contract

| Parameter Field | Value | Enforcement Rule |
| :--- | :--- | :--- |
| **Temporal Epistemic Cutoff (`t_0`)** | `2026-09-15` | Rejects any financial statement, price bar, or document with `timestamp > t_0` |
| **Rule Update Budget** | `ΔL <= 12 lines / ΔT <= 240 tokens` | Blocks full-document rewrites and unbounded instruction bloat |
| **Committed Validation Edits** | `3` | Only edits with held-out chronological validation gain `>= +0.005` are active |
| **Quarantined Rejected Edits** | `2` | Stored in `Rejected-Edit Buffer` to prevent re-introducing overfit heuristics |

## 2. Validation-Gated Core Analytical & Decision Rules

### 2.1 [M_R01_US10Y_3FACTOR] 10Y美债名义利率三因子拆解与期限溢价紧缩预警
- **Category**: `macro_transmission` | **Cognitive Layer**: `D1_fundamental_cognition` | **Prior Weight**: `1.15`
- **Explicit Trigger Condition**: `IF US10Y_Nominal_20D_Delta > 0 AND 10Y_Breakeven_20D_Delta <= 0 AND (US10Y_TIPS_Real + Term_Premium) / US10Y_Nominal >= 0.45`
- **Required PIT Inputs**: `macro_nominal_10y`, `macro_real_10y`, `macro_breakeven_10y`, `macro_term_premium_10y`
- **Target Universe**: `ARCHETYPE_LONG_DURATION_TECH_EQ`, `ARCHETYPE_SOVEREIGN_BOND`, `ARCHETYPE_PHYSICAL_GOLD`
- **Analytical Execution Steps**:
  1. 提取名义长端国债收益率、TIPS实际利率与Breakeven平衡通胀率序列
  2. 计算平衡通胀缺口与隐含期限溢价 Term_Premium = Nominal_10Y - TIPS_10Y - Breakeven_10Y
  3. 检验近20日名义利率变动中实际利率+期限溢价贡献占比是否超过阈值
  4. 若实际利率与期限溢价主导上行，下调高久期高Beta成长权益权重，切换至短久期国债与实物贵金属类别
- **Invalidation & Stop-Loss Gate**: 央行启动实质性扩表(QE)或收益率曲线控制(YCC)压制长端实际利率与期限溢价

### 2.2 [M_R02_LIQUIDITY_DRAIN_TRIAD] 美元存量流动性“三方抢钱”机制与准备金枯竭预警
- **Category**: `macro_transmission` | **Cognitive Layer**: `D3_cross_market_deduction` | **Prior Weight**: `1.20`
- **Explicit Trigger Condition**: `IF ON_RRP_Buffer_Ratio <= 0.05 AND TGA_Rebuild_Delta > 0 AND CentralBank_Assets_Slope <= 0`
- **Required PIT Inputs**: `macro_on_rrp`, `macro_tga`, `macro_cb_balance_sheet`, `sector_high_beta_tech_index`
- **Target Universe**: `ARCHETYPE_HIGH_BETA_TECH_HARDWARE`, `ARCHETYPE_SOVEREIGN_BOND`
- **Analytical Execution Steps**:
  1. 核查隔夜逆回购余额、财政TGA账户余额与央行总资产周频变化
  2. 计算净美元流动性指标 Net_Liquidity = CentralBank_Assets - TGA - ON_RRP 的 4周与12周变化率
  3. 当 ON_RRP 缓冲垫耗尽且 Net_Liquidity 连续转负时，收缩高集中度高Beta硬件敞口
- **Invalidation & Stop-Loss Gate**: 央行重启扩表或财政账户大幅释放存款补充银行准备金

### 2.3 [M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT] 实物贵金属央行托底背离识别与短端利率/期限利差主升浪扳机
- **Category**: `commodity_cycle` | **Cognitive Layer**: `D2_advanced_logic` | **Prior Weight**: `1.30`
- **Explicit Trigger Condition**: `IF (Gold_ETF_Flow_Delta_4W < 0 AND Gold_Close >= 0.985 * Gold_MA60) OR (Short_2Y_Yield_10D_Slope <= -0.05 AND Spread_10Y_2Y_10D_Delta >= 0.04)`
- **Required PIT Inputs**: `commodity_gold_price_ratio_ma60`, `etf_physical_flow_4w`, `macro_short_2y_yield`, `macro_10y_2y_spread`
- **Target Universe**: `ARCHETYPE_PHYSICAL_GOLD`, `ARCHETYPE_PRECIOUS_METALS`
- **Analytical Execution Steps**:
  1. 计算实物贵金属基准价格相对于20日/60日均线的偏离比率（Close / MA60）
  2. 跟踪短端2Y国债收益率近10日斜率及10Y-2Y期限利差走阔幅度
  3. 在央行托底支撑区（Close >= 0.985 * MA60）建立无杠杆底仓，在短端利率触顶与利差走阔确认时执行右侧加仓；对高波动弹性品种在触及滚动60日上轨阻力区时锁定杠杆浮盈
- **参数化规则自演进 Validation-Committed Patch**: 唯一锚定国际标准化黄金期货与低溢价实物挂钩资产类别（ARCHETYPE_PHYSICAL_GOLD），剔除高Beta矿业权益股噪声；当ETF持仓连续流出但金价守稳60日均线0.985倍且US2Y收益率10日斜率转负(<= -5bps)、10Y-2Y利差走阔(>= +4bps)时确认右侧主升浪扳机。
- **Invalidation & Stop-Loss Gate**: 贵金属基准收盘有效跌破MA60支撑区（下破后反抽不过再次下杀，非单针探底插针）且短端实际利率继续创出滚动新高

### 2.4 [M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR] 原油边际生产成本带锚定与地缘供给冲击非线性传导三段论
- **Category**: `commodity_cycle` | **Cognitive Layer**: `D3_cross_market_deduction` | **Prior Weight**: `1.18`
- **Explicit Trigger Condition**: `IF Crude_To_Marginal_Cost_Ratio <= 1.05 (Cost Floor) OR (Inventory_Drawdown AND Price >= MA20 AND Crude_To_Marginal_Cost_Ratio in [1.08, 1.28]) OR Crude_To_Marginal_Cost_Ratio >= 1.30`
- **Required PIT Inputs**: `commodity_crude_price`, `commodity_crude_ma20`, `commodity_marginal_breakeven_cost`
- **Target Universe**: `ARCHETYPE_ENERGY_COMMODITY`, `ARCHETYPE_BROAD_EQUITY_INDEX`
- **Analytical Execution Steps**:
  1. 计算原油价格相对于滚动边际生产成本基准的比值 Crude_Cost_Ratio = Price / Marginal_Cost 与 Price / MA20
  2. 判定当前所处三段式状态：成本底仓带（<=1.05）、补库顺势波段带（1.08–1.28 且 >= MA20）、过热反噬权益带（>=1.30）
  3. 严格执行三段式仓位纪律：底仓长拿、波段加仓挂硬止损、冲击过热带分批止盈并防御股市回撤
- **参数化规则自演进 Validation-Committed Patch**: 硬性风险门控：原油在页岩油全周期边际成本比值区间（1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25）的补库波段加仓头寸，必须绑定跌破 1.08 倍成本线的收盘有效止损门控，严禁将短线地缘脉冲新闻外推为无止损长线多单。
- **Invalidation & Stop-Loss Gate**: 原油收盘有效跌破波段止损阈值（Price < MA20 且跌破 1.08 倍边际成本线）或主产国大幅增产改变供给曲线

### 2.5 [M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION] 科技产业链“高资本开支硬件向现金流应用轮动”与高Beta硬件风控三板斧
- **Category**: `portfolio_risk_control` | **Cognitive Layer**: `D4_portfolio_attribution` | **Prior Weight**: `1.22`
- **Explicit Trigger Condition**: `IF Hardware_Index_Upside_To_60D_High <= 4.0% AND Software_Cloud_vs_Hardware_20D_Spread >= +2.0%`
- **Required PIT Inputs**: `sector_hardware_close`, `sector_hardware_high_60d`, `sector_hardware_ret_20d`, `sector_cloud_software_ret_20d`
- **Target Universe**: `ARCHETYPE_HIGH_BETA_TECH_HARDWARE`, `ARCHETYPE_CASHFLOW_CLOUD_SOFTWARE`
- **Analytical Execution Steps**:
  1. 计算下游现金流软件/云服务板块相对上游半导体硬件板块的20日超额收益差（Cloud_vs_Semi_Spread_20D）
  2. 计算硬件板块当前价格距离过去60日最高点压力位的百分比空间 Upside_Room_Pct = (High_60D - Close) / Close
  3. 当上方空间 <= 4%（盈亏比恶化）或应用端相对强弱金叉走扩时，触发三板斧风控，收缩上游硬件敞口并切换至低波现金流软件或国债防守
- **Invalidation & Stop-Loss Gate**: 上游硬件板块估值与拥挤度充分回调出清（回落至MA60支撑且盈亏比空间 > 15%）且新一轮资本开支增速上修

### 2.6 [M_R06_PORTFOLIO_20_40_40_DISCIPLINE] 宏观全天候 20/40/40 跨品类分散配置与三档成本铁血止损纪律
- **Category**: `portfolio_risk_control` | **Cognitive Layer**: `D4_portfolio_attribution` | **Prior Weight**: `1.25`
- **Explicit Trigger Condition**: `ALWAYS_ACTIVE_PORTFOLIO_GATE: Single_Sector_Weight <= 40% AND Tactical_Position_Has_Hard_Stop == True`
- **Required PIT Inputs**: `portfolio_category_weights`, `sector_correlation_matrix`, `position_drawdown_from_entry`
- **Target Universe**: `ARCHETYPE_PHYSICAL_GOLD`, `ARCHETYPE_SECTOR_EQUITY_ETF`, `ARCHETYPE_SOVEREIGN_BOND`
- **Analytical Execution Steps**:
  1. 审计当前组合在实物贵金属、行业成长权益、宽基与主权国债三类资产中的权重偏离度
  2. 对任何偏离 > 15% 或相关性重叠 > 40% 的单一高波行业执行再平衡剪枝
  3. 验证所有波段加仓指令是否同时绑定硬止损回撤阈值与第一目标止盈位
- **Invalidation & Stop-Loss Gate**: 仅当宏观流动性扩张与行业估值出清共振时，允许将国债/现金防守仓位适度向宽基与主线权益倾斜

## 3. Committed Bounded Rule Patches & Anti-Overfitting Quarantine

### 3.1 Committed Bounded Edits (`Held-Out Validation Gain > 0`)
- **`M_EDIT_01_ADD_STOP_LOSS_CLAUSE` (`Add` on `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR`, `ΔVal = +0.0410`)**: 硬性风险门控：原油在页岩油全周期边际成本比值区间（1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25）的补库波段加仓头寸，必须绑定跌破 1.08 倍成本线的收盘有效止损门控，严禁将短线地缘脉冲新闻外推为无止损长线多单。
- **`M_EDIT_02_REPLACE_GOLD_BENCHMARK_ANCHOR` (`Replace` on `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT`, `ΔVal = +0.0470`)**: 唯一锚定国际标准化黄金期货与低溢价实物挂钩资产类别（ARCHETYPE_PHYSICAL_GOLD），剔除高Beta矿业权益股噪声；当ETF持仓连续流出但金价守稳60日均线0.985倍且US2Y收益率10日斜率转负(<= -5bps)、10Y-2Y利差走阔(>= +4bps)时确认右侧主升浪扳机。
- **`M_EDIT_04_DELETE_UNBOUNDED_MACRO_NARRATIVE` (`Delete` on `M_R01_US10Y_3FACTOR`, `ΔVal = +0.0190`)**: Pruned redundant non-executable prose.

### 3.2 Rejected-Edit Buffer (Prohibited Overfitting Patterns)
- **`M_EDIT_03_OVERFIT_SINGLE_DAY_NOISE` (`sig=0b8f1c82c44a5f6e`)**: Blocked — Validation score degraded (0.7500 -> 0.7020) (Spurious in-sample single-day correlation rule (expected to fail held-out validation gate and enter Rejected-Edit Buffer).)
- **`M_EDIT_05_EXCEED_LR_BUDGET_REWRITE` (`sig=d509ad067735b79b`)**: Blocked — Exceeded Rule Update Budget (lines=20/12, tokens=380/240) (Violates Rule Update budget (delta_lines=20 > 12, delta_tokens=380 > 240); must be blocked.)

## 4. Point-in-Time Empirical Case Rules (`t <= t_val`)

- **[2026-04-12] 石油仓位与波段管理**: 以尽量追求较好的盈亏比为目标。；战争开打前已布局石油，均价比较低。；这个阶段不考虑加仓石油，但这是根据作者自身情况考虑的。（失效条件：作者未说明整体失效条件；仅提出 WTI 没到 85 美元以下时不考虑加仓。）
- **[2026-04-12] 黄金震荡期波段与分情况处理**: 黄金目前仍处于震荡行情，按照波段的思路做；作者提到等到大趋势再次启动，就不用操心这么多。；杠杆情况：做多的止盈，但不建议做空。；不建议做空的理由包括：过去一段时间已有很多杠杆资金逐渐离场；接下来涨跌幅度都不会太大；各大央行对黄金态度持续看好，下跌幅度不会太大，做空盈利空间并不大。（失效条件：作者未明确整体失效条件；提到等到大趋势再次启动，就不用操心这么多。）
- **[2026-04-12] 白银均价控制**: 白银均价控制在 70 以下。（失效条件：未说明）
- **[2026-04-12] 石油底仓加波段操作**: 在战争开打前低位布局石油，作者称当时已提醒布局；在川普TACO前止盈一部分、留一部分；现阶段不加仓，WTI没到85美元以下不考虑加仓（失效条件：未说明）
- **[2026-04-12] 无杠杆黄金持仓降低持仓成本**: 止盈一部分高成本持仓（例：100万中高于4700的20万可减掉）；不动资金的大头；等下周市场恐慌时再买回来（失效条件：未说明）
- **[2026-04-12] 普通上班族黄金持有与加仓**: 平常没时间看盘则不必太操心平常波动；均价4700～4500继续持有；若跌到4500再加仓（失效条件：未说明）
- **[2026-04-13] 杠杆黄金仓位：做多止盈、不做空**: 对做多仓位止盈。；不建议做空。（失效条件：未说明）
- **[2026-04-13] 无杠杆黄金降低持仓成本**: 若想降低持仓成本，可止盈一部分。；不要动资金的大头。；等下周市场恐慌时再买回来。（失效条件：未说明）

## 5. 每日最新投研规则增量快照 (`20261207_0300` · 截止 `2026-12-07`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（宏观跨资产 · 经验规则自演进与情景记忆调权）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-1-original` -> 最新每日更新版 `rooftop-official-strategy-skill-1-newest`（版本标识 `20261207_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-07 03:00:26+08:00`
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
