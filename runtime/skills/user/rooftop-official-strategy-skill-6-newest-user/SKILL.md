---
name: rooftop-official-strategy-skill-6-newest
title: "RoofTop官方推荐策略skill-6-newest"
base_skill_name: "rooftop-official-strategy-skill-6-original"
version_tag: "20261229_0300"
description: Atomic dependency-ordered sub-skill routing and pre-delivery verification system (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20261229_0300"
architecture: "财报基本面 · 多角色财报审计与多空辩论风控"
pit_cutoff: "2026-09-15"
selected_subskills: 6
token_reduction_pct: 56.76
updated_at: "2026-12-29 03:00:14+08:00"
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

## 5. 每日最新投研规则增量快照 (`20261229_0300` · 截止 `2026-12-29`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 多角色财报审计与多空辩论风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-6-original` -> 最新每日更新版 `rooftop-official-strategy-skill-6-newest`（版本标识 `20261229_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-29 03:00:14+08:00`
- **语料参考水位线**: 新增文档 `2` 篇（参考窗口 `2` 篇 + 已预提炼结构化方法 `0` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-28/缩量恐慌状态识别]**: 当A股日均成交额约1.13万亿元，且测算显示距极致悲观水平仍有约20%下行空间、散户恐慌情绪浓厚时，判定为“缩量恐慌”状态；此时只允许长期定投或分批建仓，禁止追涨和一次性加仓。失效边界：日均成交额回升并脱离1.13万亿元缩量区间，或“距极致悲观仍有20%空间”的测算被更新证伪。

- **[2026-12-28/国家队逆周期支撑]**: 当国家队累计持仓规模突破1万亿元且持续逆周期买入，同时险资与机构年底停止积极操作、市场缺乏增量资金时，将长期方向标记为看多、短期节奏标记为等待1月成交量缓解；只有上述国家队持仓与买入条件同时成立，才保留多头底仓。失效边界：国家队累计持仓跌破1万亿元或逆周期买入中断，或险资、机构恢复积极操作并出现增量资金。

- **[2026-12-28/事件驱动合规微利好过滤]**: 对长鑫存储从美国国防部第1260H节清单移除类事件，仅归类为合规与舆论层面的微小正面因素；若无法提供可量化的经营影响证据，则按中性处理，不单独触发加仓，相关信号置信度不足时按<3%仓位剔除。失效边界：出现可核验的经营层面量化影响或清单状态再次变化，需重新评估方向与置信度。

- **[2026-12-28/五维专科辩论覆盖]**: 多空辩论必须逐项覆盖政策合规、流动性/增量资金、情绪与交易结构、基本面经营影响、法务/风控五个维度；Bull与Bear双方均需给出可证伪证据和失效条件，任一维度缺失时不得形成高置信度信号。失效边界：五维证据齐全且正反方质询完成，方可进入仓位决策；最终置信度对应仓位<3%的杂音信号自动剔除。

- **[2026-12-28/风控一票否决红线]**: 出现以下任一情形即触发风控否决，禁止新增仓位，并按<3%仓位阈值剔除信号：①仅有合规/舆论微利好且实际商业影响有限；②缩量恐慌且无增量资金、机构年底停止积极操作；③多头论据缺少可量化经营影响或无法给出证伪条件。失效边界：上述任一项被可核验数据解除，且五维辩论与多空质询通过后，才可恢复常规仓位评估。

- **[2026-12-28] 长鑫存储（CXMT）从美国国防部涉军企业清单移除事件评述（最新投研语料增量规则）**: **反讽判定**：直述（无明显反讽） 长鑫存储科技股份有限公司（CXMT）已获美国国防部副部长决定，从第1260H节清单中移除；长鑫存储科技股份有限公司（CXMT）已获美国国防部副部长决定，将其从近期在联邦公告中发布的第1260H节（涉军企业）清单中正式移除
- **[2026-12-28] 2026年12月28日市场简评：缩量恐慌情绪与国家队动向分析（最新投研语料增量规则）**: 根据测算，当前日均成交量1.13万亿，距离极致悲观水平仍有20%的下行空间；国家队持续进行逆周期买入，累计持仓规模已突破万亿元，重点加仓顺序为：沪深300指数 > 科创50指数 > 创业板指数；经测算，当前市场成交量为1.13万亿元，对比924行情启动时约6900亿元的规模，以及924前一个月日均5663亿元的成交量，当前市场距离极致悲观的预期点位仍有20%的空间
