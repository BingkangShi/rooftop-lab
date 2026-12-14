---
name: rooftop-official-strategy-skill-6-original
title: "RoofTop官方推荐策略skill-6-original"
description: "财报基本面量化投研方法论（三表排雷还原、顶格PE透支年限、散户拥挤度指数与红利科技杠铃配比）· 多角色财报审计与多空辩论排雷风控体系"
category: strategy_skill
paradigm: heterogeneous_skill
version: 3.0.0
architecture: "多角色财报会诊 + 多空对抗辩论 + 财务排雷一票否决"
pit_cutoff: "2026-09-15"
---

# RoofTop官方推荐策略skill-6-original

- **所属投研体系**: `RoofTop官方投研`
- **核心架构**: 多角色财报会诊 + 多空对抗辩论 + 财务排雷一票否决
- **运行机制**: 让5个不同专长的分析模块分别审查利润真伪、存货预付款、估值贵贱、散户情绪和红利性价比，接着让看多方与看空方对争议股票展开辩论，任何有财务瑕疵或估值严重透支的股票都会被排雷官直接拉黑清零。
- **确定性算子库**: [`operators/strategy_operators.py`](operators/strategy_operators.py)
- **回测执行源码**: [`generated_strategy.py`](generated_strategy.py)

## 0. 分层子模块与算子路由索引

- [`subskills/L1_01_Fundamental_Forensics.md`](subskills/L1_01_Fundamental_Forensics.md) — L1 领域子 Skill · 利润表汇兑损益还原与资产负债表存货/预付款排雷
- [`subskills/L1_02_Valuation_And_Crowding.md`](subskills/L1_02_Valuation_And_Crowding.md) — L1 领域子 Skill · 商业模式顶格PE隐含透支年限与散户五级拥挤度对账
- [`subskills/L1_03_Dividend_Barbell_And_Cyclicals.md`](subskills/L1_03_Dividend_Barbell_And_Cyclicals.md) — L1 领域子 Skill · 红利十年4%年化平行通道跷跷板与周期/银行反转核验
- [`subskills/L2_F_R01_FX_CORE_PROFIT.md`](subskills/L2_F_R01_FX_CORE_PROFIT.md) — L2 算子子 Skill · 扣非净利汇兑还原与双季环比排雷器 (F_R01)
- [`subskills/L2_F_R02_IMPLIED_YEARS.md`](subskills/L2_F_R02_IMPLIED_YEARS.md) — L2 算子子 Skill · 商业模式顶格PE与市值隐含透支年限计算器 (F_R02)
- [`subskills/L2_F_R03_INVENTORY_PREPAID.md`](subskills/L2_F_R03_INVENTORY_PREPAID.md) — L2 算子子 Skill · 存货+预付款锁产能验证与渠道压货排雷门 (F_R03)
- [`subskills/L2_F_R04_CHIVE_CROWDING.md`](subskills/L2_F_R04_CHIVE_CROWDING.md) — L2 算子子 Skill · 散户五级韭菜拥挤度指数与宽基ETF放量指纹 (F_R04)
- [`subskills/L2_F_R05_DIVIDEND_BARBELL.md`](subskills/L2_F_R05_DIVIDEND_BARBELL.md) — L2 算子子 Skill · 红利十年通道分位数与红利-科技跷跷板配比器 (F_R05)
- [`subskills/L2_F_R06_CYCLICAL_BANK_GATE.md`](subskills/L2_F_R06_CYCLICAL_BANK_GATE.md) — L2 算子子 Skill · 上游矿产10-12x动态PE通道与银行反转三信号门 (F_R06)

## 1. Verifiable Subtask Decomposition Contract

| Subtask ID | Objective | Required Inputs | Deliverable & Verification Criterion |
| :--- | :--- | :--- | :--- |
| **`ST1_FUNDAMENTAL_AND_LIQUIDITY_GROUNDING`** | Verify Point-in-Time primary financial statements or macro liquidity plumbing indicators. | `pit_financial_statements`, `macro_yield_and_liquidity_series` | Restored core earnings / 3-factor yield & net liquidity table with exact PIT timestamps. (*Check*: All series timestamps <= t_0; accounting or yield identity residual < 1e-4.) |
| **`ST2_VALUATION_AND_CROWDING_DIAGNOSIS`** | Quantify valuation implied overdraft years, commodity cost bands, and retail crowding (L1+L2). | `Restored core earnings / 3-factor yield & net liquidity table`, `daily_price_and_volume_bars` | Sector valuation percentile, implied overdraft years, and crowding regime classification. (*Check*: Target PE ceiling matches business model taxonomy; crowding score bounded in [0, 100].) |
| **`ST3_PORTFOLIO_SIZING_AND_STOP_LOSS_GATE`** | Construct risk-budgeted allocation weights with explicit invalidation and hard stop-loss levels. | `Sector valuation percentile, implied overdraft years, and crowding regime classification` | Target portfolio weights summing to 1.0 and per-position stop-loss / take-profit triggers. (*Check*: Sum of weights == 1.0; single volatile sector <= 0.40; every tactical position has a stop-loss.) |

## 2. Dependency-Ordered Minimal Sub-Skill Execution Graph

- **Topological Execution Order**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION` -> `F_R02_FORWARD_PE_IMPLIED_YEARS` -> `F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS` -> `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT` -> `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW` -> `F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL`
- **Context Pruning Efficiency**: Pruned `6` redundant/unverified nodes (`-56.76%` prompt token overhead).

### 2.1 Sub-Skill Node `F_R01_CORE_PROFIT_AND_FX_RESTORATION` — 扣非归母净利还原、汇兑损益剔除与单季环比真伪淡季鉴别法
- **Upstream Dependencies**: `ROOT (No upstream dependency)`
- **Activation Trigger**: `IF Reported_Net_Profit_YoY diverges from Deduct_Net_Profit_QoQ OR |FX_Gain_Loss / Net_Profit| >= 10%`
- **Input Schema**: `deduct_net_profit`, `single_quarter_deduct_np_qoq_pct`, `fx_translation_loss`, `gross_margin_pct`, `roe_pct`
- **Output Schema**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION_SIGNAL`, `F_R01_CORE_PROFIT_AND_FX_RESTORATION_METRICS`
- **Deterministic Execution Procedure**:
  1. 提取标的最新已披露季报（notice_date <= t_0）的归母净利、扣非归母净利、单季扣非环比增速及财务费用汇兑分项
  2. 计算汇兑还原后主业扣非利润 Restored_Core_NP = Deduct_NP + FX_Loss - FX_Gain
  3. 核查连续两个单季度（t-1季与t季）扣非净利环比与毛利率环比方向，判定属于“汇兑假摔错杀”还是“双季连续恶化排雷”
- **Invalidation Condition**: 下一份正式财报披露显示单季扣非净利环比转正且经营现金流同步改善
- **Node Pre-Delivery Checks**:
  - [x] 验证财报 notice_date <= t_0（遵守一季报5/01、半年报8/31、三季报10/31、年报4/30法定披露时滞）
  - [x] 必须同时报告单季环比（QoQ）与累计同比（YoY），严禁仅凭累计同比掩盖单季恶化

### 2.2 Sub-Skill Node `F_R02_FORWARD_PE_IMPLIED_YEARS` — 商业模式顶格PE上限锚定与“市值隐含预期透支年限”倒推法
- **Upstream Dependencies**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION`
- **Activation Trigger**: `IF Implied_Overdraft_Years >= 2.5 OR Current_PE_TTM >= 1.45 * Business_Model_Cap_PE`
- **Input Schema**: `total_mv`, `pe_ttm`, `deduct_net_profit`, `business_model_cap_pe`, `historical_profit_cagr`
- **Output Schema**: `F_R02_FORWARD_PE_IMPLIED_YEARS_SIGNAL`, `F_R02_FORWARD_PE_IMPLIED_YEARS_METRICS`
- **Deterministic Execution Procedure**:
  1. 根据标的所属 L1/L2/L3 产业链位置与商业模式属性匹配顶格 PE 上限（Cap_PE）
  2. 用当前总市值除以 Cap_PE 倒推所需年化净利润 Required_Profit，并计算隐含透支年限 Implied_Years
  3. 当 Implied_Years >= 2.5 年或 PE_TTM 超过行业顶格上限 1.45 倍且单季环比增速放缓时，触发高估排雷减仓信号
- **Invalidation Condition**: 估值回调使 Implied_Years 回落至 1.0 年以内，或已披露单季扣非利润环比加速突破买方预期上限
- **Node Pre-Delivery Checks**:
  - [x] 显式分离 t_0 截面真实利润/市值（Historical Base Rate）与未来复合增速假设（Forward Assumption）
  - [x] 核对行业顶格 PE 锚定档位是否与商业模式匹配（严禁给可选消费/中游加工赋予上游垄断估值）

### 2.3 Sub-Skill Node `F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS` — 资产负债表先行排雷：“存货+预付款双验证”与“上游原厂vs下游模组/渠道压货切割法”
- **Upstream Dependencies**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION`
- **Activation Trigger**: `IF (Is_Upstream_Bottleneck AND Inventory_QoQ_Delta >= 15% AND Prepaid_QoQ_Delta >= 20% AND OCF_To_NP >= 0.75) OR (Not_Upstream AND Inventory_Days_Delta >= 12% AND OCF_To_NP < 0.70)`
- **Input Schema**: `inventory_turnover_days_delta`, `prepaid_accounts_ratio_delta`, `cashflow_to_profit_ratio`, `supply_chain_tier`
- **Output Schema**: `F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS_SIGNAL`, `F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS_METRICS`
- **Deterministic Execution Procedure**:
  1. 提取存货周转天数环比变动（inv_days_delta_pct）、预付款项占比变动（prepaid_ratio_delta_pct）与净现比（ocf_to_np）
  2. 识别标的在产业链中的议价权分类：上游产能瓶颈原厂 vs 下游外购原材料的加工模组/经销商分销消费品
  3. 对满足上游锁产能条件的标的赋予景气加分；对净现比 < 0.70 且存货周转恶化的标的触发一票否决排雷（Landmine）
- **Invalidation Condition**: 下游终端真实动销加速带动存货周转天数环比下降且净现比恢复至 0.90 以上
- **Node Pre-Delivery Checks**:
  - [x] 严格核对企业在产业链中的位置（上游产能瓶颈原厂 vs 外购原材料模组厂/经销商分销消费品）
  - [x] 检查经营活动现金流净额与净利润比值（ocf_to_np）是否低于 0.70 红线

### 2.4 Sub-Skill Node `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT` — 散户五级分层“韭菜拥挤度指数（L1+L2浓度）”与宽基ETF放量托底三项指纹对账
- **Upstream Dependencies**: `ROOT (No upstream dependency)`
- **Activation Trigger**: `IF Sector_Chive_Concentration >= 72% OR (Price_Drawdown < -15% AND Index_PE_Delta > 0 AND ETF_Shares_At_Peak) OR (Broad_ETF_Vol_Ratio_15D >= 5.0)`
- **Input Schema**: `sector_ret_10d_pct`, `sector_turnover_ratio_15d`, `broad_etf_vol_ratio_15d`, `index_eps_revision_slope`
- **Output Schema**: `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT_SIGNAL`, `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT_METRICS`
- **Deterministic Execution Procedure**:
  1. 基于近10日动量斜率与近15日换手率比值计算板块散户拥挤度得分（chive_l1_l2_pct）
  2. 检验是否存在“价格下跌但加权PE上升（分母EPS下修）+ 散户份额淤积”的价值陷阱特征
  3. 当拥挤度 >= 72% 或触发分母萎缩型价值陷阱时执行减仓/规避；当拥挤度 <= 40% 且宽基ETF放量倍数 >= 5.0 时确认底部托底信号
- **Invalidation Condition**: 成分股真实盈利预测拐头向上修复分母EPS，或宽基ETF连续多日确认5倍放量净申购
- **Node Pre-Delivery Checks**:
  - [x] 验证 ETF 放量倍数严格采用 [t_0 - 15D, t_0] 窗口内的真实成交额计算
  - [x] 对持续阴跌板块强制核查分母 EPS 变化方向，防止落入“越跌PE越贵”的价值陷阱

### 2.5 Sub-Skill Node `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW` — 高股息红利十年4%年化对数平行通道分位数与“红利—科技跷跷板”杠铃动态配比
- **Upstream Dependencies**: `F_R02_FORWARD_PE_IMPLIED_YEARS`, `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT`
- **Activation Trigger**: `IF Dividend_Channel_Percentile <= 0.25 (Accumulate Zone) OR Dividend_Channel_Percentile >= 0.75 (Trim Zone) OR (Dividend_Channel_Percentile <= 0.25 AND Tech_Chive_Concentration >= 72%)`
- **Input Schema**: `dividend_channel_percentile_pit`, `tech_valuation_percentile_pit`, `sector_chive_concentration_pct`
- **Output Schema**: `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW_SIGNAL`, `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW_METRICS`
- **Deterministic Execution Procedure**:
  1. 基于 <= t_0 的历史序列计算高股息红利指数在4%年化平行通道中的相对位置分位数 Channel_Pos
  2. 提取成长科技宽基的滚动估值分位数（Tech_Valuation_Percentile）与散户拥挤度（chive_pct）
  3. 按无量纲分位数阈值在 7:3（防守）、5:5（均衡）、3:7（进攻）之间动态调整“高股息红利 + 科技成长”杠铃权重
- **Invalidation Condition**: 高股息成分股分红率发生结构性下修（整体股息率跌破无风险利率+200bps）
- **Node Pre-Delivery Checks**:
  - [x] 验证杠铃组合权重之和恒等于 1.0，且所有通道输入均为 <= t_0 的无量纲分位数 [0, 1]
  - [x] 严禁在算子中硬编码任何特定年份的绝对指数点位

### 2.6 Sub-Skill Node `F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL` — 上游周期资源（产量指引×实时大宗均价动态前瞻PE通道）与银行股反转三信号核验
- **Upstream Dependencies**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION`
- **Activation Trigger**: `IF (Upstream_Miner_Forward_PE < 10.2 AND Miner_vs_Commodity_Spread_20D <= 2.0%) OR (Upstream_Miner_Forward_PE > 12.2 AND Miner_vs_Commodity_Spread_20D >= 8.0%) OR Bank_Three_Reversal_Signals_Met`
- **Input Schema**: `cyclical_dynamic_forward_pe`, `stock_vs_commodity_spread_20d`, `bank_npl_2q_trend`, `bank_nim_qoq`, `bank_rev_2q_yoy`
- **Output Schema**: `F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL_SIGNAL`, `F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL_METRICS`
- **Deterministic Execution Procedure**:
  1. 结合 <= t_0 的挂钩大宗商品价格与已披露产量指引测算上游资源股动态前瞻 PE（forward_pe）
  2. 计算资源股相对底层商品基准的20日超额偏离度（stock_vs_commodity_spread_20d）
  3. 对商业银行标的核查连续两季不良率、净息差（bank_nim）与连续两季单季营收增速是否同时达标
- **Invalidation Condition**: 挂钩大宗商品价格破位下跌导致矿企动态前瞻利润下修，或银行贷款不良迁徙率重新抬头
- **Node Pre-Delivery Checks**:
  - [x] 确认周期股前瞻利润测算严格使用 <= t_0 的商品价格与已披露产量指引
  - [x] 确认银行股反转判断核验了连续两个季度指标，不将单季反弹误判为反转

## 3. Global Pre-Delivery Check Gate (Mandatory Before Output)

- **Gate Status**: `PASSED`
- **Mandatory Verification Checklist**:
  - [x] Accounting & Yield Decomposition Identity Check (|Residual| <= 1e-4)
  - [x] Sector Valuation Ceiling & Non-Negative Implied Profit Bound Check
  - [x] Portfolio Weight Conservation (sum == 1.0) & Concentration Limit Check
  - [x] Point-in-Time Source Citation & Invalidation Condition Completeness Check
  - [x] [F_R01_CORE_PROFIT_AND_FX_RESTORATION] 验证财报 notice_date <= t_0（遵守一季报5/01、半年报8/31、三季报10/31、年报4/30法定披露时滞）
  - [x] [F_R01_CORE_PROFIT_AND_FX_RESTORATION] 必须同时报告单季环比（QoQ）与累计同比（YoY），严禁仅凭累计同比掩盖单季恶化
  - [x] [F_R02_FORWARD_PE_IMPLIED_YEARS] 显式分离 t_0 截面真实利润/市值（Historical Base Rate）与未来复合增速假设（Forward Assumption）
  - [x] [F_R02_FORWARD_PE_IMPLIED_YEARS] 核对行业顶格 PE 锚定档位是否与商业模式匹配（严禁给可选消费/中游加工赋予上游垄断估值）
  - [x] [F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS] 严格核对企业在产业链中的位置（上游产能瓶颈原厂 vs 外购原材料模组厂/经销商分销消费品）
  - [x] [F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS] 检查经营活动现金流净额与净利润比值（ocf_to_np）是否低于 0.70 红线
