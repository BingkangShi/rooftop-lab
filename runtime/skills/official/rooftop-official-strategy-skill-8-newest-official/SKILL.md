---
name: rooftop-official-strategy-skill-8-newest
title: "RoofTop官方推荐策略skill-8-newest"
base_skill_name: "rooftop-official-strategy-skill-8-original"
version_tag: "20261214_0300"
description: 7-Layer cognitive portfolio architecture and 4-dimensional structured investment methodology (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20261214_0300"
architecture: "财报基本面 · 财务陷阱反事实拦截与红利防守风控"
pit_cutoff: "2026-09-15"
updated_at: "2026-12-14 03:00:17+08:00"
reasoning_effort: "xhigh"
thinking_mode: "enabled"
backtest_policy: "client_side_only"
---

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
  - 财务三表交叉核验：严格区分扣非归母净利润与归母净利润，单列并加回/剔除财务费用中的汇兑损益还原主业真实盈利
  - 单季环比必查铁律：一季报下滑必须回溯上年Q4单季扣非净利，若连续两季恶化严禁误判为季节性淡季
  - 资产负债表先行排雷：上游核心硬件（ARCHETYPE_L1_UPSTREAM_TECH）看“存货+预付款环比双增”验证锁产能；下游消费与组装模组（ARCHETYPE_L3_DOWNSTREAM_CONSUMER）看“净现比(OCF/NP)<0.7 + 存货周转天数拉长”排查渠道压货
- **Bound Operational Rules**:
  - **`F_R01_CORE_PROFIT_AND_FX_RESTORATION` (扣非归母净利还原、汇兑损益剔除与单季环比真伪淡季鉴别法)**: Trigger `IF Reported_Net_Profit_YoY diverges from Deduct_Net_Profit_QoQ OR |FX_Gain_Loss / Net_Profit| >= 10%` -> Target `ARCHETYPE_EXPORT_MANUFACTURING_EQ, ARCHETYPE_CORE_PROFIT_GROWTH_EQ` (*Invalidation*: 下一份正式财报披露显示单季扣非净利环比转正且经营现金流同步改善)
  - **`F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS` (资产负债表先行排雷：“存货+预付款双验证”与“上游原厂vs下游模组/渠道压货切割法”)**: Trigger `IF (Is_Upstream_Bottleneck AND Inventory_QoQ_Delta >= 15% AND Prepaid_QoQ_Delta >= 20% AND OCF_To_NP >= 0.75) OR (Not_Upstream AND Inventory_Days_Delta >= 12% AND OCF_To_NP < 0.70)` -> Target `ARCHETYPE_L1_UPSTREAM_BOTTLENECK, ARCHETYPE_DOWNSTREAM_CONSUMER_MODULE` (*Invalidation*: 下游终端真实动销加速带动存货周转天数环比下降且净现比恢复至 0.90 以上)
- **Mandatory Diagnostic Checklist**:
  - [x] 核对财报法定披露时间（notice_date <= t_0），提取单季扣非环比增速与净现比
  - [x] 排查应收票据替代现金回款与前五大客户集中度异动

### 2.2 维度二：高阶逻辑分析 (Advanced Logic Analysis) (`D2_advanced_logic` | Mapped to Layer 4)
- **Core Cognitive Principles**:
  - 按 L1/L2/L3 行业商业模式锁死合理顶格 PE 上限（上游芯片/半导体设备35-40x、硬科技宽基中枢50x、中游精密制造20-25x、海外大型互联网平台25x、矿业资源周期10-12x、垄断型高股息红利12-15x）
  - 市值隐含透支年限倒推：用当前市值除以顶格PE倒推所需净利，若已透支未来 2.5~3 年以上最乐观盈利则坚决规避杀估值
  - 散户五级分层（L1-L5）韭菜浓度与六维情绪热力图：韭菜浓度（L1+L2）>=72% 只卖不买，<=40% 且卖压收敛分批低吸
- **Bound Operational Rules**:
  - **`F_R02_FORWARD_PE_IMPLIED_YEARS` (商业模式顶格PE上限锚定与“市值隐含预期透支年限”倒推法)**: Trigger `IF Implied_Overdraft_Years >= 2.5 OR Current_PE_TTM >= 1.45 * Business_Model_Cap_PE` -> Target `ARCHETYPE_L1_UPSTREAM_TECH, ARCHETYPE_L2_MIDSTREAM_MFG, ARCHETYPE_PLATFORM_TECH` (*Invalidation*: 估值回调使 Implied_Years 回落至 1.0 年以内，或已披露单季扣非利润环比加速突破买方预期上限)
  - **`F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT` (散户五级分层“韭菜拥挤度指数（L1+L2浓度）”与宽基ETF放量托底三项指纹对账)**: Trigger `IF Sector_Chive_Concentration >= 72% OR (Price_Drawdown < -15% AND Index_PE_Delta > 0 AND ETF_Shares_At_Peak) OR (Broad_ETF_Vol_Ratio_15D >= 5.0)` -> Target `ARCHETYPE_HIGH_BETA_GROWTH_ETF, ARCHETYPE_OFFSHORE_PLATFORM_ETF, ARCHETYPE_BROAD_INDEX_ETF` (*Invalidation*: 成分股真实盈利预测拐头向上修复分母EPS，或宽基ETF连续多日确认5倍放量净申购)
- **Mandatory Diagnostic Checklist**:
  - [x] 执行保守/中性/买方抢跑三档预期差比对，识别“经营高增但低于股价抢跑隐含门槛”的利好出尽陷阱
  - [x] 对账宽基 ETF 当日成交额 ÷ 15日均量 >= 5倍及 T+1 份额净申购的机构托底三项历史指纹

### 2.3 维度三：跨市场与产业链策略推演 (Cross-Market & Supply-Chain Strategy Deduction) (`D3_cross_market_deduction` | Mapped to Layer 5)
- **Core Cognitive Principles**:
  - 半导体与存储产业链周期切割：严格区分拥有晶圆产能的上游原厂（ARCHETYPE_L1_UPSTREAM_TECH）与外购晶圆的下游模组厂（ARCHETYPE_L2_MIDSTREAM_MFG）；当涨价趋缓、低价库存耗尽转为高价补晶圆时，果断规避模组厂毛利率挤压
  - 周期资源量价传导（ARCHETYPE_CYCLICAL_RESOURCE）：代入矿产产量指引与实时大宗均价测算前瞻动态PE（<10x悲观买点、>12x情绪透支）；动力煤锚定长协安全边际比值与现金流覆盖率
  - 平台型指数“越跌越贵”价值陷阱推演：当成分股内卷亏损导致分母EPS萎缩、指数价格下跌但加权PE升破25x上限且散户ETF份额创套牢峰值时严禁盲目抄底
- **Bound Operational Rules**:
  - **`F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL` (上游周期资源（产量指引×实时大宗均价动态前瞻PE通道）与银行股反转三信号核验)**: Trigger `IF (Upstream_Miner_Forward_PE < 10.2 AND Miner_vs_Commodity_Spread_20D <= 2.0%) OR (Upstream_Miner_Forward_PE > 12.2 AND Miner_vs_Commodity_Spread_20D >= 8.0%) OR Bank_Three_Reversal_Signals_Met` -> Target `ARCHETYPE_UPSTREAM_MINING_RESOURCE, ARCHETYPE_HIGH_YIELD_ENERGY, ARCHETYPE_COMMERCIAL_BANK` (*Invalidation*: 挂钩大宗商品价格破位下跌导致矿企动态前瞻利润下修，或银行贷款不良迁徙率重新抬头)
- **Mandatory Diagnostic Checklist**:
  - [x] 定位标的在 L1/L2/L3 产业链中的议价权（上游垄断晶圆/矿山 vs 中游加工/下游内卷平台）
  - [x] 对比同公司或同赛道跨市场估值折溢价率（优选低估值高安全边际标的类别）

### 2.4 维度四：动态组合诊断与归因 (Dynamic Portfolio Diagnosis & Attribution) (`D4_portfolio_attribution` | Mapped to Layer 6, Layer 7)
- **Core Cognitive Principles**:
  - 高股息红利十年对数回归平行通道分位（div_channel_pos in [0, 1]）：处于下沿 25% 分位以下越跌越买，处于上沿 75% 分位以上越涨越卖
  - 红利—科技跷跷板杠铃配置：日常采用“硬科技宽基(ARCHETYPE_TECH_GROWTH_BETA) + 垄断型高股息红利(ARCHETYPE_HIGH_DIVIDEND_DEFENSE)”杠铃组合，根据通道分位与散户拥挤度在 8:2、7:3、5:5、3:7 间动态切换
  - 持仓穿透聚类归因：识别表面分散在多只股票/ETF、实则高度重叠暴露于单一高估值算力/半导体周期的隐性敞口
- **Bound Operational Rules**:
  - **`F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW` (高股息红利十年4%年化对数平行通道分位数与“红利—科技跷跷板”杠铃动态配比)**: Trigger `IF Dividend_Channel_Percentile <= 0.25 (Accumulate Zone) OR Dividend_Channel_Percentile >= 0.75 (Trim Zone) OR (Dividend_Channel_Percentile <= 0.25 AND Tech_Chive_Concentration >= 72%)` -> Target `ARCHETYPE_HIGH_DIVIDEND_DEFENSE, ARCHETYPE_TECH_GROWTH_BARBELL` (*Invalidation*: 高股息成分股分红率发生结构性下修（整体股息率跌破无风险利率+200bps）)
- **Mandatory Diagnostic Checklist**:
  - [x] 当红利处于十年通道下沿 25% 分位以内且科技散户拥挤度 >72% 时，强制触发向 3:7 防守型杠铃切换
  - [x] 国有大行/金融底仓（ARCHETYPE_STATE_BANK_VALUE）配置必须验证不良生成改善、净息差企稳、连续两季营收转正三信号同时成立

## 3. Dynamic Portfolio Attribution & Drawdown Circuit-Breakers

- **CB-1 [Valuation Overdraft Circuit-Breaker]: Block new long positions when Implied Overdraft Years >= 3.0 or sector PE exceeds business-model ceiling by >45%.**
- **CB-2 [Retail Crowding Circuit-Breaker]: Force profit-taking / trim when Sector Chive Concentration (L1+L2) >= 72%.**
- **CB-3 [Channel-Stuffing Landmine Filter]: Immediately exclude any consumer/module stock with OCF/NP < 0.70 and rising inventory turnover days.**

## 5. 每日最新投研规则增量快照 (`20261214_0300` · 截止 `2026-12-14`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 财务陷阱反事实拦截与红利防守风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-8-original` -> 最新每日更新版 `rooftop-official-strategy-skill-8-newest`（版本标识 `20261214_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-14 03:00:17+08:00`
- **语料参考水位线**: 新增文档 `1` 篇（参考窗口 `1` 篇 + 已预提炼结构化方法 `6` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-13/国家队浮亏分层隔离]**: 建立创业板、沪深300、科创50三指数“国家队浮亏”监控；当创业板浮亏≥10.8%（约170亿）且为全市场最大亏损来源时，触发价值陷阱隔离：回测中不得把“创业板越跌越买/抄底国家队”作为买入信号，暂停该方向新增方向性多头，已有仓位只减不增；失效边界：创业板浮亏回落至10.8%以下或最大亏损来源切换。
- **[2026-12-13/全市场尾部回撤强控门]**: 以全市场国家队浮亏300~500亿作为尾部压力测试门；估算值≥300亿且创业板贡献最大时，启动防御底仓强约束锁：创业板、科创50新增方向性多头暂停，已有仓位只减不增，禁止裸空与加杠杆做空；估算值触及500亿上沿时，空头表达仅限减仓/对冲/现金。失效边界：全市场浮亏回落至300亿以下，或统计口径更新使300~500亿区间失效。
- **[2026-12-13/空头挤压约束]**: 在“全市场浮亏≥300亿、且宽基托底资金或主力回补至少一个到位”的组合下，执行“看空尽量不要做空”：回测禁止裸空与杠杆空单，看空仅通过降低净多头、对冲或现金实现；失效边界：浮亏回落至300亿以下且托底/回补资金均未到位，或次日对账确认趋势反转。
- **[2026-10-13/托底资金反事实对账门]**: 对10只宽基ETF统计30天内显著放量事件，用当日成交÷近15个交易日日均成交计算放量倍数，并与10/9对比；同时复核公告/官方表态、单日净流入量级与单只ETF放量倍数、四只沪深300是否同步、次日是否多数明确反弹；仅ETF到位而主力未回补时只按反弹处理，不升级为反转；ETF放量未确认净申购、四只沪深300不同步或次日未多数反弹时，不追高。失效边界：T+1份额披露确认净申购，且四只沪深300同步、次日多数明确反弹。

- **[2026-10-13] ETF放量对账与真国家队三判据（已核验结构化方法）**: 执行步骤：先按“不看阳线看资金”判断：ETF托底资金与主力回补至少来一个，两个都不来则V是画的。 -> 拉平8月中旬以来10只宽基ETF日成交序列，统计30天内显著放量事件并逐次对账后续指数表现。 -> 用今日成交÷近15个交易日日均成交计算放量倍数，并与10/9对比。 -> 用真国家队三指纹复核：公告/官方表态、单日净流入量级与单只ETF放量倍数及四只沪深300是否同步、次日是否多数明确反弹且出手在趋势末端。；失效边界：作者称ETF成交放量≠净申购，份额变动T+1披露，相关判断待明晚数据验证修正；升级为反转还要明天对账。。
- **[2026-10-13] 反弹/反转分级：ETF托底与主力回补双资金验证（已核验结构化方法）**: 执行步骤：将“托底的钱”（ETF）和“抬轿的钱”（主力回补）分开跟踪。 -> 两者至少一个到位才承认反弹；今日仅ETF到位、主力仍为负，故按反弹处理。 -> 升级为反转需明天继续对账。；失效边界：作者称两个资金都不来，V就是画的；未给出量化反转阈值，只称明天对账。。
- **[2026-10-13] 韭菜指数L1-L5情绪采样（已核验结构化方法）**: 执行步骤：从股吧/东财评论/微博公开讨论按板块采样，每板块≥15条。 -> 将发言分为L1小白/韭菜、L2入门、L3经验、L4进阶、L5专业。 -> 计算L1+L2占比作为韭菜浓度。 -> 计算相对热度=板块讨论热度÷全市场平均（1.0x=平均线）。；失效边界：作者称该指标为收盘后快照、非精确统计，每板块≥15条样本。。
- **[2026-10-13] 征集情绪用于量化分析回测（已核验结构化方法）**: 执行步骤：向投资科技的水友询问当前情绪 -> 请他们说出对后面行情的心里话 -> 将收集到的情绪和观点用于量化分析回测；失效边界：未说明。
- **[2026-10-13] 越涨越卖并休息（已核验结构化方法）**: 执行步骤：在持仓上涨过程中逐步卖出 -> 卖出后休息或停止操作；失效边界：未说明。
- **[2026-12-13] A股国家队筹码跟踪：12月13日（最新投研语料增量规则）**: 队长持仓报告（以下算法有统计口径上的不同，但大差不差）： 创业板越跌越买，浮亏10.8% 大概170亿 沪深300越跌越买，浮亏2% 大概77亿 科创50越跌越买，浮亏2.8% 大概50亿 不同算法下，全市场国家队浮亏大概300~500亿，最大亏损来自创业板，也就是说，你现在买创业板是直接抄底国家队
