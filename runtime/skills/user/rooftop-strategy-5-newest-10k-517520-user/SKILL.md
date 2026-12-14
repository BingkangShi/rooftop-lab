---
name: rooftop-strategy-5-newest-10k-517520
title: "RoofTop官方推荐策略skill-5-newest（1万本金·2000元517520黄金股ETF起点）"
category: strategy_skill
tags: ["黄金股底仓"]
tag_en: "gold-etf-base"
forked_from_official: "rooftop-official-strategy-skill-5-newest-official"
base_skill_name: "rooftop-official-strategy-skill-5-newest"
version_tag: "20261207_0300"
description: "完整照抄RoofTop Lab官方推荐策略 skill-5-newest（版本 20261207_0300 · 财报排雷规则自演进 + 市场风格情景记忆调权），将初始账户起点锚定为 10,000 元 RMB（已持有 2,000 元 517520 黄金股ETF永赢 [20.0%] + 8,000 元可用现金 [80.0%]）。"
version: "2.3.0-20261207_0300-user-10k-517520"
architecture: "财报排雷规则自演进 + 市场风格情景记忆调权（1万本金·20%黄金股ETF实盘起点）"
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

> **策略克隆声明（本机用户域专属）**：本策略 **100% 完整照抄** RoofTop Lab官方推荐 **`RoofTop官方推荐策略skill-5-newest`**（版本 `20261207_0300` · 财报排雷规则自演进 + 市场风格情景记忆调权）的全部 L0 总控路由、3 个 L1 领域模块、6 个 L2 确定性量化算子与每日最新投研语料增量规则，**仅将账户与持仓起点（`t = 0`）修改为您当前的真实持仓状态**。

| 初始账户字段 | 参数设定值 | 执行与风控约束说明 |
| :--- | :--- | :--- |
| **账户初始总资金 (`initial_capital_cny`)** | `¥10,000.00` (`10,000 RMB`) | 本机用户域策略标准起步本金基准 |
| **起点已持仓标的 (`t = 0` Initial Holding)** | `517520`（**黄金股ETF永赢**） | 初始持仓市值 **`¥2,000.00`**，占总资金权重 **`20.00%` (`0.20`)** |
| **起点可用现金 (`t = 0` Initial Cash)** | **`¥8,000.00`** | 占总资金权重 **`80.00%` (`0.80`)**，作为待建仓与轮动安全垫资金 |
| **起点底仓承接机制 (`517520` Binding)** | `F_R06 + 7.5% Hard Stop` | 纳入本策略 `F_R06` 上游金矿 10–12x 动态前瞻 PE 通道、金股-金价 20 日偏离度门控与 `7.5%` 波段硬止损保护；剩余 `8,000` 元现金按严格因果（无未来函数）节奏切入 `skill-5-newest` 目标组合 |

## 1. Parametric Skill State & Validation-Gated Execution Contract

| Parameter Field | Value | Enforcement Rule |
| :--- | :--- | :--- |
| **Temporal Epistemic Cutoff (`t_0`)** | `2026-09-15` | Rejects any financial statement, price bar, or document with `timestamp > t_0` |
| **Rule Update Budget** | `ΔL <= 12 lines / ΔT <= 240 tokens` | Blocks full-document rewrites and unbounded instruction bloat |
| **Committed Validation Edits** | `3` | Only edits with held-out chronological validation gain `>= +0.005` are active |
| **Quarantined Rejected Edits** | `1` | Stored in `Rejected-Edit Buffer` to prevent re-introducing overfit heuristics |

## 2. Validation-Gated Core Analytical & Decision Rules

### 2.1 [F_R01_CORE_PROFIT_AND_FX_RESTORATION] 扣非归母净利还原、汇兑损益剔除与单季环比真伪淡季鉴别法
- **Category**: `accounting_red_flag` | **Cognitive Layer**: `D1_fundamental_cognition` | **Prior Weight**: `1.25`
- **Explicit Trigger Condition**: `IF Reported_Net_Profit_YoY diverges from Deduct_Net_Profit_QoQ OR |FX_Gain_Loss / Net_Profit| >= 10%`
- **Required PIT Inputs**: `deduct_net_profit`, `single_quarter_deduct_np_qoq_pct`, `fx_translation_loss`, `gross_margin_pct`, `roe_pct`
- **Target Universe**: `ARCHETYPE_EXPORT_MANUFACTURING_EQ`, `ARCHETYPE_CORE_PROFIT_GROWTH_EQ`
- **Analytical Execution Steps**:
  1. 提取标的最新已披露季报（notice_date <= t_0）的归母净利、扣非归母净利、单季扣非环比增速及财务费用汇兑分项
  2. 计算汇兑还原后主业扣非利润 Restored_Core_NP = Deduct_NP + FX_Loss - FX_Gain
  3. 核查连续两个单季度（t-1季与t季）扣非净利环比与毛利率环比方向，判定属于“汇兑假摔错杀”还是“双季连续恶化排雷”
- **参数化规则自演进 Validation-Committed Patch**: 硬性排雷门控：当一季报或半年报扣非净利同比下滑时，必须回溯上一季度(如上年Q4)单季扣非净利与加回汇兑损益后的主业利润；若连续两个单季度扣非环比恶化且净现比(OCF/NP)<0.70，严禁定性为季节性淡季抄底。
- **Invalidation & Stop-Loss Gate**: 下一份正式财报披露显示单季扣非净利环比转正且经营现金流同步改善

### 2.2 [F_R02_FORWARD_PE_IMPLIED_YEARS] 商业模式顶格PE上限锚定与“市值隐含预期透支年限”倒推法
- **Category**: `valuation_rule` | **Cognitive Layer**: `D2_advanced_logic` | **Prior Weight**: `1.32`
- **Explicit Trigger Condition**: `IF Implied_Overdraft_Years >= 2.5 OR Current_PE_TTM >= 1.45 * Business_Model_Cap_PE`
- **Required PIT Inputs**: `total_mv`, `pe_ttm`, `deduct_net_profit`, `business_model_cap_pe`, `historical_profit_cagr`
- **Target Universe**: `ARCHETYPE_L1_UPSTREAM_TECH`, `ARCHETYPE_L2_MIDSTREAM_MFG`, `ARCHETYPE_PLATFORM_TECH`
- **Analytical Execution Steps**:
  1. 根据标的所属 L1/L2/L3 产业链位置与商业模式属性匹配顶格 PE 上限（Cap_PE）
  2. 用当前总市值除以 Cap_PE 倒推所需年化净利润 Required_Profit，并计算隐含透支年限 Implied_Years
  3. 当 Implied_Years >= 2.5 年或 PE_TTM 超过行业顶格上限 1.45 倍且单季环比增速放缓时，触发高估排雷减仓信号
- **参数化规则自演进 Validation-Committed Patch**: 按商业模式锁死合理顶格PE上限（上游高壁垒芯片/半导体设备35-40x、中游高精密制造20-25x、海外大型互联网平台25x、矿业资源周期10-12x、垄断型高股息红利12-15x），计算隐含透支年限 Implied_Years = ln(MarketCap / CapPE / CurrentProfit) / ln(1 + CAGR)；当 Implied_Years >= 2.5 年时触发预期打满减仓信号。
- **Invalidation & Stop-Loss Gate**: 估值回调使 Implied_Years 回落至 1.0 年以内，或已披露单季扣非利润环比加速突破买方预期上限

### 2.3 [F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS] 资产负债表先行排雷：“存货+预付款双验证”与“上游原厂vs下游模组/渠道压货切割法”
- **Category**: `accounting_red_flag` | **Cognitive Layer**: `D1_fundamental_cognition` | **Prior Weight**: `1.28`
- **Explicit Trigger Condition**: `IF (Is_Upstream_Bottleneck AND Inventory_QoQ_Delta >= 15% AND Prepaid_QoQ_Delta >= 20% AND OCF_To_NP >= 0.75) OR (Not_Upstream AND Inventory_Days_Delta >= 12% AND OCF_To_NP < 0.70)`
- **Required PIT Inputs**: `inventory_turnover_days_delta`, `prepaid_accounts_ratio_delta`, `cashflow_to_profit_ratio`, `supply_chain_tier`
- **Target Universe**: `ARCHETYPE_L1_UPSTREAM_BOTTLENECK`, `ARCHETYPE_DOWNSTREAM_CONSUMER_MODULE`
- **Analytical Execution Steps**:
  1. 提取存货周转天数环比变动（inv_days_delta_pct）、预付款项占比变动（prepaid_ratio_delta_pct）与净现比（ocf_to_np）
  2. 识别标的在产业链中的议价权分类：上游产能瓶颈原厂 vs 下游外购原材料的加工模组/经销商分销消费品
  3. 对满足上游锁产能条件的标的赋予景气加分；对净现比 < 0.70 且存货周转恶化的标的触发一票否决排雷（Landmine）
- **Invalidation & Stop-Loss Gate**: 下游终端真实动销加速带动存货周转天数环比下降且净现比恢复至 0.90 以上

### 2.4 [F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT] 散户五级分层“韭菜拥挤度指数（L1+L2浓度）”与宽基ETF放量托底三项指纹对账
- **Category**: `crowding_sentiment` | **Cognitive Layer**: `D2_advanced_logic` | **Prior Weight**: `1.24`
- **Explicit Trigger Condition**: `IF Sector_Chive_Concentration >= 72% OR (Price_Drawdown < -15% AND Index_PE_Delta > 0 AND ETF_Shares_At_Peak) OR (Broad_ETF_Vol_Ratio_15D >= 5.0)`
- **Required PIT Inputs**: `sector_ret_10d_pct`, `sector_turnover_ratio_15d`, `broad_etf_vol_ratio_15d`, `index_eps_revision_slope`
- **Target Universe**: `ARCHETYPE_HIGH_BETA_GROWTH_ETF`, `ARCHETYPE_OFFSHORE_PLATFORM_ETF`, `ARCHETYPE_BROAD_INDEX_ETF`
- **Analytical Execution Steps**:
  1. 基于近10日动量斜率与近15日换手率比值计算板块散户拥挤度得分（chive_l1_l2_pct）
  2. 检验是否存在“价格下跌但加权PE上升（分母EPS下修）+ 散户份额淤积”的价值陷阱特征
  3. 当拥挤度 >= 72% 或触发分母萎缩型价值陷阱时执行减仓/规避；当拥挤度 <= 40% 且宽基ETF放量倍数 >= 5.0 时确认底部托底信号
- **Invalidation & Stop-Loss Gate**: 成分股真实盈利预测拐头向上修复分母EPS，或宽基ETF连续多日确认5倍放量净申购

### 2.5 [F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW] 高股息红利十年4%年化对数平行通道分位数与“红利—科技跷跷板”杠铃动态配比
- **Category**: `portfolio_risk_control` | **Cognitive Layer**: `D4_portfolio_attribution` | **Prior Weight**: `1.30`
- **Explicit Trigger Condition**: `IF Dividend_Channel_Percentile <= 0.25 (Accumulate Zone) OR Dividend_Channel_Percentile >= 0.75 (Trim Zone) OR (Dividend_Channel_Percentile <= 0.25 AND Tech_Chive_Concentration >= 72%)`
- **Required PIT Inputs**: `dividend_channel_percentile_pit`, `tech_valuation_percentile_pit`, `sector_chive_concentration_pct`
- **Target Universe**: `ARCHETYPE_HIGH_DIVIDEND_DEFENSE`, `ARCHETYPE_TECH_GROWTH_BARBELL`
- **Analytical Execution Steps**:
  1. 基于 <= t_0 的历史序列计算高股息红利指数在4%年化平行通道中的相对位置分位数 Channel_Pos
  2. 提取成长科技宽基的滚动估值分位数（Tech_Valuation_Percentile）与散户拥挤度（chive_pct）
  3. 按无量纲分位数阈值在 7:3（防守）、5:5（均衡）、3:7（进攻）之间动态调整“高股息红利 + 科技成长”杠铃权重
- **参数化规则自演进 Validation-Committed Patch**: 红利—科技跷跷板切换准则：当高股息红利指数处于十年对数回归平行通道下沿25%分位以内（div_channel_pos <= 0.25）且科技板块散户拥挤度(L1+L2)>=72%时，将组合杠铃权重切换至70%高股息红利防守类别(ARCHETYPE_HIGH_DIVIDEND_DEFENSE)+30%宽基对冲。
- **Invalidation & Stop-Loss Gate**: 高股息成分股分红率发生结构性下修（整体股息率跌破无风险利率+200bps）

### 2.6 [F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL] 上游周期资源（产量指引×实时大宗均价动态前瞻PE通道）与银行股反转三信号核验
- **Category**: `valuation_rule` | **Cognitive Layer**: `D3_cross_market_deduction` | **Prior Weight**: `1.20`
- **Explicit Trigger Condition**: `IF (Upstream_Miner_Forward_PE < 10.2 AND Miner_vs_Commodity_Spread_20D <= 2.0%) OR (Upstream_Miner_Forward_PE > 12.2 AND Miner_vs_Commodity_Spread_20D >= 8.0%) OR Bank_Three_Reversal_Signals_Met`
- **Required PIT Inputs**: `cyclical_dynamic_forward_pe`, `stock_vs_commodity_spread_20d`, `bank_npl_2q_trend`, `bank_nim_qoq`, `bank_rev_2q_yoy`
- **Target Universe**: `ARCHETYPE_UPSTREAM_MINING_RESOURCE`, `ARCHETYPE_HIGH_YIELD_ENERGY`, `ARCHETYPE_COMMERCIAL_BANK`
- **Analytical Execution Steps**:
  1. 结合 <= t_0 的挂钩大宗商品价格与已披露产量指引测算上游资源股动态前瞻 PE（forward_pe）
  2. 计算资源股相对底层商品基准的20日超额偏离度（stock_vs_commodity_spread_20d）
  3. 对商业银行标的核查连续两季不良率、净息差（bank_nim）与连续两季单季营收增速是否同时达标
- **Invalidation & Stop-Loss Gate**: 挂钩大宗商品价格破位下跌导致矿企动态前瞻利润下修，或银行贷款不良迁徙率重新抬头

## 3. Committed Bounded Rule Patches & Anti-Overfitting Quarantine

### 3.1 Committed Bounded Edits (`Held-Out Validation Gain > 0`)
- **`F_EDIT_01_ADD_SINGLE_QUARTER_QOQ_GATE` (`Add` on `F_R01_CORE_PROFIT_AND_FX_RESTORATION`, `ΔVal = +0.0410`)**: 硬性排雷门控：当一季报或半年报扣非净利同比下滑时，必须回溯上一季度(如上年Q4)单季扣非净利与加回汇兑损益后的主业利润；若连续两个单季度扣非环比恶化且净现比(OCF/NP)<0.70，严禁定性为季节性淡季抄底。
- **`F_EDIT_02_REPLACE_FORWARD_PE_OVERDRAFT_BOUND` (`Replace` on `F_R02_FORWARD_PE_IMPLIED_YEARS`, `ΔVal = +0.0470`)**: 按商业模式锁死合理顶格PE上限（上游高壁垒芯片/半导体设备35-40x、中游高精密制造20-25x、海外大型互联网平台25x、矿业资源周期10-12x、垄断型高股息红利12-15x），计算隐含透支年限 Implied_Years = ln(MarketCap / CapPE / CurrentProfit) / ln(1 + CAGR)；当 Implied_Years >= 2.5 年时触发预期打满减仓信号。
- **`F_EDIT_04_ADD_DIVIDEND_TECH_SEESAW_BARBELL` (`Add` on `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW`, `ΔVal = +0.0360`)**: 红利—科技跷跷板切换准则：当高股息红利指数处于十年对数回归平行通道下沿25%分位以内（div_channel_pos <= 0.25）且科技板块散户拥挤度(L1+L2)>=72%时，将组合杠铃权重切换至70%高股息红利防守类别(ARCHETYPE_HIGH_DIVIDEND_DEFENSE)+30%宽基对冲。

### 3.2 Rejected-Edit Buffer (Prohibited Overfitting Patterns)
- **`F_EDIT_03_OVERFIT_TICKER_MEMORIZATION` (`sig=0ca0d4810a9a2fdf`)**: Blocked — Validation score degraded (0.7500 -> 0.7020) (In-sample overfitted rule that degrades validation score and must be rejected into RejectedEditBuffer.)

## 4. Point-in-Time Empirical Case Rules (`t <= t_val`)

- **[2026-04-22] 验证毛利率可持续性**: 记录并比较去年全年毛利率45.88%与今年一季度49.09%，以及营收、净利润变化。；判断毛利率提升是软件和AI模块占比提升的产品结构升级，还是渠道淡季提前补货、接受涨价预期。；若为渠道补货，旺季观察渠道库存是否偏高、需求是否跟上；若库存高需求未跟上，毛利率可能下来。（失效条件：作者提出要记着看毛利率能否维持；若旺季渠道库存高、需求没跟上，毛利率会下来。未给出更完整失效条件。）
- **[2026-04-22] 区分并监测护城河变化**: 区分先发优势与护城河：先发优势是二十年前做了并现在领先，护城河是二十年后想超越依然做不到。；看渠道护城河：四千多家经销商、省市县三级覆盖、二十年关系网，甲方换供应商成本高，大华追不上，这条线在加深。；看AI影响：大模型使视频分析门槛降低，新的竞争者更容易进来抢单子，这条线在被挖墙脚。（失效条件：未说明）
- **[2026-04-22] 判断主业天花板是周期问题还是结构问题**: 问下滑是钱没到位还是需求没了。；周期解释：地方预算砍了但工程还在，项目有大小年，回款时间不确定。；结构解释：点位已装完，新增需求本身下降。（失效条件：未说明）
- **[2026-04-22] 跟踪创新业务与外部变量**: 重点盯机器人、热成像等新业务增速；增速继续往上说明创新业务在证明自己，增速放缓则重新评估。；关注主业天花板是周期问题还是结构问题。；关注海外业务37%占比下的地缘政治变量。（失效条件：未说明）
- **[2026-04-27] 质疑方从利润来源区分护城河与行业景气**: 先承认品牌、渠道、技术等护城河事实；追问护城河是否应在外部因素不利时提供抗打击能力；比较同行一季度利润表现（失效条件：未说明）
- **[2026-04-27] 质疑方检查现金流、毛利率与预付款项**: 查看全年经营现金流及同比；查看一季度经营现金流同比变化；查看毛利率同比变化（失效条件：未说明）
- **[2026-04-27] 质疑方观察市值、机构评级与财报披露的时间顺序**: 记录市值从高点下跌的时间；记录机构集体唱多和给出目标价的时间；记录财报披露时间（失效条件：未说明）
- **[2026-05-01] 用合同负债/定金池看经销商打款意愿**: 把合同负债理解为白酒先款后货模式下经销商提前交的定金/预收款。；比较不同期末合同负债规模：视频列2024年末39.8亿、2025年末33.7亿、2026Q1末27.9亿。；若定金池连续缩水，判断为经销商不是不认可品牌，而是打款热情降温、敢冲意愿下降。（失效条件：未说明）

## 5. 每日最新投研规则增量快照 (`20261207_0300` · 截止 `2026-12-07`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 三表排雷自演进与情景记忆调权）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-5-original` -> 最新每日更新版 `rooftop-official-strategy-skill-5-newest`（版本标识 `20261207_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-07 03:00:26+08:00`
- **语料参考水位线**: 新增文档 `2` 篇（参考窗口 `2` 篇 + 已预提炼结构化方法 `6` 条）

### 5.1 最新投研语料增量规则
- **[2026-10-13] ETF放量对账与真国家队三判据（已核验结构化方法）**: 执行步骤：先按“不看阳线看资金”判断：ETF托底资金与主力回补至少来一个，两个都不来则V是画的。 -> 拉平8月中旬以来10只宽基ETF日成交序列，统计30天内显著放量事件并逐次对账后续指数表现。 -> 用今日成交÷近15个交易日日均成交计算放量倍数，并与10/9对比。 -> 用真国家队三指纹复核：公告/官方表态、单日净流入量级与单只ETF放量倍数及四只沪深300是否同步、次日是否多数明确反弹且出手在趋势末端。；失效边界：作者称ETF成交放量≠净申购，份额变动T+1披露，相关判断待明晚数据验证修正；升级为反转还要明天对账。。
- **[2026-10-13] 反弹/反转分级：ETF托底与主力回补双资金验证（已核验结构化方法）**: 执行步骤：将“托底的钱”（ETF）和“抬轿的钱”（主力回补）分开跟踪。 -> 两者至少一个到位才承认反弹；今日仅ETF到位、主力仍为负，故按反弹处理。 -> 升级为反转需明天继续对账。；失效边界：作者称两个资金都不来，V就是画的；未给出量化反转阈值，只称明天对账。。
- **[2026-10-13] 韭菜指数L1-L5情绪采样（已核验结构化方法）**: 执行步骤：从股吧/东财评论/微博公开讨论按板块采样，每板块≥15条。 -> 将发言分为L1小白/韭菜、L2入门、L3经验、L4进阶、L5专业。 -> 计算L1+L2占比作为韭菜浓度。 -> 计算相对热度=板块讨论热度÷全市场平均（1.0x=平均线）。；失效边界：作者称该指标为收盘后快照、非精确统计，每板块≥15条样本。。
- **[2026-10-13] 征集情绪用于量化分析回测（已核验结构化方法）**: 执行步骤：向投资科技的水友询问当前情绪 -> 请他们说出对后面行情的心里话 -> 将收集到的情绪和观点用于量化分析回测；失效边界：未说明。
- **[2026-10-13] 越涨越卖并休息（已核验结构化方法）**: 执行步骤：在持仓上涨过程中逐步卖出 -> 卖出后休息或停止操作；失效边界：未说明。
- **[2026-12-06] 恒生科技极度夸张的接盘史参考（最新投研语料增量规则）**: 注：未带任何观点仅陈述事实，要喷去喷恒生科技自己的编制；智谱接盘之后至今跌了72% minimax也是刚好跌了72% B哥是跌了88.9% 快手跌了94.5% 京东健康跌了78.9% 只有美的和携程是赚钱的，美的涨了41.3%，携程是涨了25.9%；而这两个公司其实跟科技都沾不上太多关系
- **[2026-12-06] 期待美股23小时后对恒生科技的影响（最新投研语料增量规则）**: 恒生科技：靠嫩娘装逼别带我；（法案公布以来跌了41%） 明天开始23小时，港股到底是利空出尽还是继续被虹吸暴跌呢
