---
name: rooftop-official-strategy-skill-1-original
title: "RoofTop官方推荐策略skill-1-original"
description: "宏观跨资产量化投研方法论（宏观利率拆解、存量流动性监控、实物贵金属、能源成本通道与全天候组合配比）· 经验规则自演进与情景记忆调权体系"
category: strategy_skill
paradigm: heterogeneous_skill
version: 3.0.0
architecture: "经验规则自演进 + 历史相似行情记忆调权"
pit_cutoff: "2026-09-15"
---

# RoofTop官方推荐策略skill-1-original

- **所属投研体系**: `RoofTop官方投研`
- **核心架构**: 经验规则自演进 + 历史相似行情记忆调权
- **运行机制**: 每20个交易日自动对比当前市场环境与历史相似行情，哪条分析规则在类似行情下更准，就自动调高它的决策权重；同时根据利率、金价、油价和科技板块位置，把资金稳健分配到黄金、科技ETF和国债现金中。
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

## 1. Parametric Skill State & Validation-Gated Execution Contract

| Parameter Field | Value | Enforcement Rule |
| :--- | :--- | :--- |
| **Temporal Epistemic Cutoff (`t_0`)** | `2026-09-15` | Rejects any financial statement, price bar, or document with `timestamp > t_0` |
| **Bounded Rule Update Budget** | `ΔL <= 12 lines / ΔT <= 240 tokens` | Blocks full-document rewrites and unbounded instruction bloat |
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
- **Validation-Committed Rule Patch**: 唯一锚定国际标准化黄金期货与低溢价实物挂钩资产类别（ARCHETYPE_PHYSICAL_GOLD），剔除高Beta矿业权益股噪声；当ETF持仓连续流出但金价守稳60日均线0.985倍且US2Y收益率10日斜率转负(<= -5bps)、10Y-2Y利差走阔(>= +4bps)时确认右侧主升浪扳机。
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
- **Validation-Committed Rule Patch**: 硬性风险门控：原油在页岩油全周期边际成本比值区间（1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25）的补库波段加仓头寸，必须绑定跌破 1.08 倍成本线的收盘有效止损门控，严禁将短线地缘脉冲新闻外推为无止损长线多单。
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

## 3. Committed Validation-Gated Patches & Anti-Overfitting Quarantine

### 3.1 Committed Bounded Edits (`Held-Out Validation Gain > 0`)
- **`M_PATCH_01_ADD_STOP_LOSS_CLAUSE` (`Add` on `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR`, `ΔVal = +0.0410`)**: 硬性风险门控：原油在页岩油全周期边际成本比值区间（1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25）的补库波段加仓头寸，必须绑定跌破 1.08 倍成本线的收盘有效止损门控，严禁将短线地缘脉冲新闻外推为无止损长线多单。
- **`M_PATCH_02_REPLACE_GOLD_BENCHMARK_ANCHOR` (`Replace` on `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT`, `ΔVal = +0.0470`)**: 唯一锚定国际标准化黄金期货与低溢价实物挂钩资产类别（ARCHETYPE_PHYSICAL_GOLD），剔除高Beta矿业权益股噪声；当ETF持仓连续流出但金价守稳60日均线0.985倍且US2Y收益率10日斜率转负(<= -5bps)、10Y-2Y利差走阔(>= +4bps)时确认右侧主升浪扳机。
- **`M_PATCH_04_DELETE_UNBOUNDED_MACRO_NARRATIVE` (`Delete` on `M_R01_US10Y_3FACTOR`, `ΔVal = +0.0190`)**: Pruned redundant non-executable prose.

### 3.2 Rejected-Edit Buffer (Prohibited Overfitting Patterns)
- **`M_PATCH_03_OVERFIT_SINGLE_DAY_NOISE` (`sig=0b8f1c82c44a5f6e`)**: Blocked — Validation score degraded (0.7500 -> 0.7020) (Spurious in-sample single-day correlation rule (expected to fail held-out validation gate and enter Rejected-Edit Buffer).)
- **`M_PATCH_05_EXCEED_LR_BUDGET_REWRITE` (`sig=d509ad067735b79b`)**: Blocked — Exceeded Rule Update Budget (lines=20/12, tokens=380/240) (Violates bounded rule update budget (delta_lines=20 > 12, delta_tokens=380 > 240); must be blocked.)

## 4. Point-in-Time Empirical Case Rules (`t <= t_val`)

- **[2026-04-12] 石油仓位与波段管理**: 以尽量追求较好的盈亏比为目标。；战争开打前已布局石油，均价比较低。；这个阶段不考虑加仓石油，但这是依据底仓成本保护纪律执行。（失效条件：规则未单列整体失效条件；仅提出 WTI 没到 85 美元以下时不考虑加仓。）
- **[2026-04-12] 黄金震荡期波段与分情况处理**: 黄金目前仍处于震荡行情，按照波段的思路做；体系要求等到大趋势再次启动，就不用操心这么多。；杠杆情况：做多的止盈，但不建议做空。；不建议做空的理由包括：过去一段时间已有很多杠杆资金逐渐离场；接下来涨跌幅度都不会太大；各大央行对黄金态度持续看好，下跌幅度不会太大，做空盈利空间并不大。（失效条件：规则未单列整体失效条件；提到等到大趋势再次启动，就不用操心这么多。）
- **[2026-04-12] 白银均价控制**: 白银均价控制在 70 以下。（失效条件：未说明）
- **[2026-04-12] 石油底仓加波段操作**: 在战争开打前低位布局石油，前期已在成本带低位建仓；在川普TACO前止盈一部分、留一部分；现阶段不加仓，WTI没到85美元以下不考虑加仓（失效条件：未说明）
- **[2026-04-12] 无杠杆黄金持仓降低持仓成本**: 止盈一部分高成本持仓（例：100万中高于4700的20万可减掉）；不动资金的大头；等下周市场恐慌时再买回来（失效条件：未说明）
- **[2026-04-12] 普通上班族黄金持有与加仓**: 平常没时间看盘则不必太操心平常波动；均价4700～4500继续持有；若跌到4500再加仓（失效条件：未说明）
- **[2026-04-13] 杠杆黄金仓位：做多止盈、不做空**: 对做多仓位止盈。；不建议做空。（失效条件：未说明）
- **[2026-04-13] 无杠杆黄金降低持仓成本**: 若想降低持仓成本，可止盈一部分。；不要动资金的大头。；等下周市场恐慌时再买回来。（失效条件：未说明）
