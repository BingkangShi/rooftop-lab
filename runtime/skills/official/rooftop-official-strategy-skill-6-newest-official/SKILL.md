---
name: rooftop-official-strategy-skill-6-newest
title: "RoofTop官方推荐策略skill-6-newest"
base_skill_name: "rooftop-official-strategy-skill-6-original"
version_tag: "20270101_0300"
description: Atomic dependency-ordered sub-skill routing and pre-delivery verification system (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20270101_0300"
architecture: "财报基本面 · 多角色财报审计与多空辩论风控"
pit_cutoff: "2026-09-15"
selected_subskills: 6
token_reduction_pct: 56.76
updated_at: "2027-01-01 03:00:14+08:00"
reasoning_effort: "xhigh"
thinking_mode: "enabled"
backtest_policy: "client_side_only"
---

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

## 5. 每日最新投研规则增量快照 (`20270101_0300` · 截止 `2027-01-01`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 多角色财报审计与多空辩论风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-6-original` -> 最新每日更新版 `rooftop-official-strategy-skill-6-newest`（版本标识 `20270101_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2027-01-01 03:00:14+08:00`
- **语料参考水位线**: 新增文档 `3` 篇（参考窗口 `3` 篇 + 已预提炼结构化方法 `0` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-31 指数收复3600点的情绪修复验证]**: 触发：上证指数收复3600点但当日实际涨幅仅0.76%，且散户情绪滞后、活跃度下滑；按指数韧性、成交与买盘来源、散户情绪/活跃度、板块轮动、防御资产相对强弱五个维度并行核验。多方：指数靠自身韧性突破3600点，最悲观阶段可能过去；空方：买盘来源与持续性未验证，情绪修复弱于指数表现。风控否决：买盘来源未验证或散户活跃度继续下滑时，不得把突破直接外推为趋势加仓；信号置信度不足3%仓位直接剔除。失效：后续出现指数站稳3600点、成交与买盘来源同步验证、散户活跃度回升，则解除该否决并重新评估。
- **[2026-12-31 央国企红利股追高红线]**: 触发：央国企红利股前期累计涨幅较大、银行板块进入散户拥挤度前三，且红利估值需以10年期国债收益率走势为定价锚；按利率锚、拥挤度、涨幅位置、资金属性、回撤纪律五个维度辩论。多方：资产荒下红利资产仍有配置价值；空方：高位拥挤后盲目追高、错误坚持“越跌越买”曾导致重亏。风控否决：10年期国债收益率上行或拥挤度维持前三时，禁止追高央国企红利股；仅允许在未追高且利率锚稳定时保留定投观察。失效：10年期国债收益率未上行、拥挤度回落且涨幅位置消化后，再恢复红利资产配置评估。
- **[2026-12-31 创业板/科创板定投与设备板块盈利修复]**: 触发：创业板、科创板浮亏约5%，设备板块由亏转盈，执行自动定投；按持仓浮亏、板块盈利状态、定投纪律、趋势确认、回撤风险五个维度核验。多方：浮亏收窄且设备板块重新盈利，支持纪律化定投；空方：年初追高传统价值板块并坚持“越跌越买”曾造成重亏，说明无确认的逆势加仓不可复制。风控否决：设备板块重新转亏或出现无趋势确认的“越跌越买”加仓冲动时，暂停新增定投；置信度不足3%仓位的信号剔除。失效：设备板块盈利状态稳定、浮亏继续收窄且定投纪律未触发追高条件，则恢复常规定投。
- **[2026-12-31 伦铜冲高回落后的短线回避]**: 触发：伦铜盘中涨幅一度达7%，收盘后涨幅快速收窄至3%，回吐约4个百分点、回吐过半；按盘中涨幅、收盘后回吐幅度、短线趋势、波动风险、仓位约束五个维度核验。多方：盘中7%涨幅显示短线强势；空方：收盘后涨幅由7%回落至3%，短线明显转弱并面临回调压力。风控否决：出现冲高回落且涨幅回吐过半时，禁止短线追多；置信度不足3%仓位直接剔除。失效：若伦铜重新站稳并收复7%涨幅水平，则解除短线回避并重新评估。
- **[2026-12-31 多角色辩论与风控一票否决总则]**: 触发：任一候选策略信号进入回测加载前，必须完成五个专科维度拆解、多方与空方各列证据并接受风控官一票否决。风控否决红线：买盘来源未验证、散户拥挤度进入前三仍追高、央国企红利高位追涨、伦铜冲高回落且涨幅回吐过半、设备板块重新转亏仍“越跌越买”、信号置信度不足3%仓位，任一命中即否决或自动剔除。失效：否决条件全部解除且多空证据重新平衡后，方可恢复信号加载。

- **[2026-12-31] 2026年12.31期A股散户拥挤度观察：上证指数收复3600点，情绪修复与买盘来源仍待验证（最新投研语料增量规则）**: 相对认可银行、煤炭、红利及低波等防御板块的稳健性，对乳制品、美容护理中的小盘股以及食品饮料、锂电池、商贸零售、软件等短线方向偏谨慎；”相对上证指数当日0.76%的实际涨幅带有情绪化夸张色彩；） 2026年12月31日上证指数收盘报3610.97点（上涨27.40点，涨幅0.76%），4758只股票上涨，但股吧负面情绪占比仍达62.4%，有效发帖账号降至90,654个（环比降6.4%），散户样本减少约4%
- **[2026-12-31] 伦铜盘中冲高回落，涨幅由7%大幅收窄至3%（最新投研语料增量规则）**: 原 改写时间：2026-12-31 17:18 **真实立场**：`bearish` — 作者对伦铜在3点收盘后涨幅由7%大幅回落至3%的跳水走势持谨慎偏空态度，担忧盘后涨幅快速回吐带来短线回调压力；**反讽判定**：直述（无明显反讽） 在3点收盘时，伦铜（LME铜）盘中涨幅仍维持在7%；随后伦铜出现大幅冲高回落，涨幅从7%快速收窄至3%
- **[2026-12-31] 12月31日散户拥挤度指数年终收官：切勿追高高位央国企红利股，解析资产荒下红利资产定价锚（最新投研语料增量规则）**: 原 改写时间：2026-12-31 17:11 **真实立场**：`mixed` — 作者明确警示切勿盲目追高前期涨幅过大的央国企红利股，认为红利板块后续估值需以10年期国债收益率走势为定价锚辩证看待；同时对目前浮亏约5%的创业板、科创板及已扭亏为盈的设备板块维持自动定投配置；作者持仓中创业板、科创板浮亏收窄至5%左右，设备板块重新实现盈利，后续采取自动定投策略
