---
name: rooftop-official-strategy-skill-6-newest
title: "天台官方推荐策略skill-6-newest"
base_skill_name: "rooftop-official-strategy-skill-6-original"
version_tag: "20261211_0300"
description: Atomic dependency-ordered sub-skill routing and pre-delivery verification system (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20261211_0300"
architecture: "财报基本面 · 多角色财报审计与多空辩论风控"
pit_cutoff: "2026-09-15"
selected_subskills: 6
token_reduction_pct: 56.76
updated_at: "2026-12-11 03:00:23+08:00"
update_model: "creator-analysis-deepseek"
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

## 5. 每日最新投研规则增量快照 (`20261211_0300` · 截止 `2026-12-11`)

- **投研更新引擎**: `天台官方投研更新引擎`（财报基本面 · 多角色财报审计与多空辩论风控）
- **策略研发团队**: `天台官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-6-original` -> 最新每日更新版 `rooftop-official-strategy-skill-6-newest`（版本标识 `20261211_0300`）
- **更新模型与思考强度**: `creator-analysis-deepseek` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-11 03:00:23+08:00`
- **语料参考水位线**: 新增文档 `2` 篇（参考窗口 `2` 篇 + 已预提炼结构化方法 `6` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-10/国家队资金真伪会诊]**: 触发条件：中证500 ETF出现净买入，且宽基ETF当日成交额相对近15个交易日日均成交额放大；量化阈值：放量倍数＝当日成交÷近15日日均成交，30天内显著放量事件逐次对账，四只沪深300 ETF同步性作为确认项；正反辩论：Bull以“净买入+近期无卖出意愿”主张趋势资金入场，Bear以“单日以做T为主、份额变动T+1才披露”质疑仅为维稳；风控一票否决：仅单日做T、四只沪深300不同步或T+1份额未确认净申购时，降级为反弹而非反转，相关信号置信度<3%仓位直接剔除；失效边界：T+1份额数据证伪净申购，则本规则信号翻转并暂停加载。

- **[2026-12-10/科创板估值红线]**: 触发条件：科创板标的起涨点PE处于原文所述七八十倍区间（≥70x）仍出现追涨或加仓信号；量化阈值：PE≥70x为估值否决区，70x以下才恢复常规辩论流程；正反辩论：Bull以“资金持续买入科创板、卖出意愿低”看多，Bear以“起涨点估值已透支”看空；风控一票否决：PE≥70x且无盈利验证证据时，风控官否决该标的全部多头信号，仓位上限0；失效边界：估值回落至70x以下或出现可核验的盈利上修证据后，重新提交多角色辩论。

- **[2026-12-10/半导体设备情绪信号降权]**: 触发条件：出现“半导体设备已强势回本爆赚”类结果性表述；量化阈值：必须同时具备标的、成本、仓位、时间窗口四要素，缺一即判定置信度<3%仓位；正反辩论：Bull以板块强势回本看多，Bear以表述不可复现、无持仓路径看空；风控一票否决：四要素不全的情绪信号不进入回测信号池，权重置0；失效边界：补齐标的、成本、仓位与时间窗口后，可重新评级并纳入回测。

- **[2026-12-10/回测严谨性审查]**: 触发条件：出现“300688次回测中300687次暴涨、仅1次下跌”类非严谨统计表述；量化阈值：回测样本须可复现、有明确数据区间与计算口径，否则视为不可采信样本；正反辩论：Bull引用高胜率回测强化多头，Bear质询样本选择与过拟合；风控一票否决：不可复现的回测结果禁止作为胜率、概率或仓位输入，权重置0；失效边界：提供可复现脚本、数据区间与口径后解除否决。

- **[2026-12-10/情绪采样维度校验]**: 触发条件：对板块公开讨论按L1-L5分层采样，每板块样本≥15条；量化阈值：韭菜浓度＝L1+L2占比，相对热度＝板块讨论热度÷全市场平均，1.0x为平均线；正反辩论：Bull以高相对热度确认主线，Bear以L1+L2浓度过高视为拥挤反向信号；风控一票否决：样本<15条或仅为收盘后快照且未复核时，该情绪维度置信度不足，整体信号按<3%仓位剔除；失效边界：样本不足或非交易时段采样导致数据不可比时，暂停该维度投票。

- **[2026-10-13] ETF放量对账与真国家队三判据（已核验结构化方法）**: 执行步骤：先按“不看阳线看资金”判断：ETF托底资金与主力回补至少来一个，两个都不来则V是画的。 -> 拉平8月中旬以来10只宽基ETF日成交序列，统计30天内显著放量事件并逐次对账后续指数表现。 -> 用今日成交÷近15个交易日日均成交计算放量倍数，并与10/9对比。 -> 用真国家队三指纹复核：公告/官方表态、单日净流入量级与单只ETF放量倍数及四只沪深300是否同步、次日是否多数明确反弹且出手在趋势末端。；失效边界：作者称ETF成交放量≠净申购，份额变动T+1披露，相关判断待明晚数据验证修正；升级为反转还要明天对账。。
- **[2026-10-13] 反弹/反转分级：ETF托底与主力回补双资金验证（已核验结构化方法）**: 执行步骤：将“托底的钱”（ETF）和“抬轿的钱”（主力回补）分开跟踪。 -> 两者至少一个到位才承认反弹；今日仅ETF到位、主力仍为负，故按反弹处理。 -> 升级为反转需明天继续对账。；失效边界：作者称两个资金都不来，V就是画的；未给出量化反转阈值，只称明天对账。。
- **[2026-10-13] 韭菜指数L1-L5情绪采样（已核验结构化方法）**: 执行步骤：从股吧/东财评论/微博公开讨论按板块采样，每板块≥15条。 -> 将发言分为L1小白/韭菜、L2入门、L3经验、L4进阶、L5专业。 -> 计算L1+L2占比作为韭菜浓度。 -> 计算相对热度=板块讨论热度÷全市场平均（1.0x=平均线）。；失效边界：作者称该指标为收盘后快照、非精确统计，每板块≥15条样本。。
- **[2026-10-13] 征集情绪用于量化分析回测（已核验结构化方法）**: 执行步骤：向投资科技的水友询问当前情绪 -> 请他们说出对后面行情的心里话 -> 将收集到的情绪和观点用于量化分析回测；失效边界：未说明。
- **[2026-10-13] 越涨越卖并休息（已核验结构化方法）**: 执行步骤：在持仓上涨过程中逐步卖出 -> 卖出后休息或停止操作；失效边界：未说明。
- **[2026-12-10] 复仇者联盟5：背水一战（最新投研语料增量规则）**: [给心心] 半导体设备已强势回本爆赚
- **[2026-12-10] 12.10国家队昨天做T为主稳定市场（最新投研语料增量规则）**: 只能说确实看不懂，毕竟科创板起涨点都是七八十倍的PE
