---
name: rooftop-official-strategy-skill-8-newest
title: "RoofTop官方推荐策略skill-8-newest"
base_skill_name: "rooftop-official-strategy-skill-8-original"
version_tag: "20270101_0300"
description: 7-Layer cognitive portfolio architecture and 4-dimensional structured investment methodology (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20270101_0300"
architecture: "财报基本面 · 财务陷阱反事实拦截与红利防守风控"
pit_cutoff: "2026-09-15"
updated_at: "2027-01-01 03:00:32+08:00"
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

## 5. 每日最新投研规则增量快照 (`20270101_0300` · 截止 `2027-01-01`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 财务陷阱反事实拦截与红利防守风控）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-8-original` -> 最新每日更新版 `rooftop-official-strategy-skill-8-newest`（版本标识 `20270101_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2027-01-01 03:00:32+08:00`
- **语料参考水位线**: 新增文档 `3` 篇（参考窗口 `3` 篇 + 已预提炼结构化方法 `0` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-31 / 价值陷阱错题封禁·“越跌越买”禁令]**: 全年复盘已验证的高危亏钱情景——年初追高传统价值板块并在下跌途中坚持“越跌越买”，导致全年重亏、直到下半年才勉强回本。触发条件：标的价格处于下行通道且持仓浮亏持续扩大时，一律禁止主动补仓，也不允许以“摊低成本”为由追加。量化阈值：以创业板、科创板当前约5%的浮亏作为对照，未取得基本面修复或相对强度恢复证据前，这类成长敞口只允许保留自动定投，不允许额外加仓。失效边界：标的重新实现盈利（如设备板块由亏转盈）或相对强度明确恢复后，才可把标的退出禁加名单。

- **[2026-12-31 / 散户拥挤度红线·防御底仓不得追高]**: 防御性红利资产（银行、煤炭、红利、低波）是下跌市中的底仓来源，但也是拥挤度风险聚集区。触发条件：某防御或红利板块进入散户拥挤度前三，并且前期累计涨幅较大；此时一律禁止开新仓与追高，只允许持有、不允许加仓。典型案例是银行板块进入拥挤度前三后，市场情绪已明显过热。配套约束：每个防御底仓都必须在“拥挤度排名前三”与“加仓许可”之间互斥：一旦进入前三，加仓许可就自动关闭。失效边界：拥挤度排名回落到前三之外，并且估值经过回撤消化后，才可解锁。

- **[2026-12-31 / 普涨日滞涨背离检测（央国企红利）]**: 触发条件：指数普涨日（当日上证实际涨幅0.76%）中，前期累计涨幅较大的央国企红利板块表现平淡、明显跑输；判定为资金不愿继续推高价格，因此不得用“补涨”逻辑介入。量化阈值：指数上涨日，板块相对强度为负值或显著弱于指数时，即视为滞后确认信号，该板块被列入禁止追高名单。失效边界：板块在指数上涨日重新取得正向相对强度，或者指数回调时表现出超额抗跌性。

- **[2026-12-31 / 红利资产定价锚锁（10年期国债收益率）]**: 红利板块后续估值必须以10年期国债收益率作为定价参照，不应按“资产荒”叙事外推。触发条件与量化阈值：在10年期国债收益率没有进一步下行的前提下，红利或央国企资产估值扩张至前期高位时，仓位上限锁定，禁止一次性追高，只允许通过定投节奏进行配置。适用对象：以“低利率+资产荒”为逻辑的整个红利敞口。失效边界：10年期国债收益率明确向下，才可解除估值扩张限制，并且仍然禁止在单日内追高建仓。

- **[2026-12-31 / 叙事—数据偏差校验与买盘验证门]**: 触发条件：标题或情绪表述使用“全线暴涨”级别措辞，而指数实际涨幅仅0.76%（低于1%）；判定为情绪化夸大，该信号降权，不能作为提升风险偏好或提高仓位的依据。配套验证项：散户情绪滞后、活跃度下滑、买盘来源未获验证之前，禁止提高食品饮料、锂电池、商贸零售、软件等短线方向，以及乳制品、美容护理中小盘股的配置权重。失效边界：买盘来源可被验证，散户活跃度回升，并且指数涨幅与叙事强度相互匹配之后，才可逐级解锁上述谨慎名单中品种的仓位。

- **[2026-12-31 / 冲高回落尾部强控（伦铜）]**: 触发条件：伦铜（LME铜）在3点收盘时涨幅仍达7%，随后盘后涨幅快速收窄至3%。量化阈值：盘中涨幅从峰值回吐的最大幅度超过峰值涨幅的一半（本例回吐4个百分点，约为57%），即确认冲高回落、短线转弱。动作：对以伦铜为定价基准的相关敞口，禁止在冲高回落确认后追多，并按尾部风控要求强制下调仓位。失效边界：日内回吐幅度未超过峰值涨幅的一半，或者收盘仍守住完整涨幅；只有在这些情况下，才解除该强控锁。

- **[2026-12-31] 2026年12.31期A股散户拥挤度观察：上证指数收复3600点，情绪修复与买盘来源仍待验证（最新投研语料增量规则）**: 相对认可银行、煤炭、红利及低波等防御板块的稳健性，对乳制品、美容护理中的小盘股以及食品饮料、锂电池、商贸零售、软件等短线方向偏谨慎；”相对上证指数当日0.76%的实际涨幅带有情绪化夸张色彩；） 2026年12月31日上证指数收盘报3610.97点（上涨27.40点，涨幅0.76%），4758只股票上涨，但股吧负面情绪占比仍达62.4%，有效发帖账号降至90,654个（环比降6.4%），散户样本减少约4%
- **[2026-12-31] 伦铜盘中冲高回落，涨幅由7%大幅收窄至3%（最新投研语料增量规则）**: 原 改写时间：2026-12-31 17:18 **真实立场**：`bearish` — 作者对伦铜在3点收盘后涨幅由7%大幅回落至3%的跳水走势持谨慎偏空态度，担忧盘后涨幅快速回吐带来短线回调压力；**反讽判定**：直述（无明显反讽） 在3点收盘时，伦铜（LME铜）盘中涨幅仍维持在7%；随后伦铜出现大幅冲高回落，涨幅从7%快速收窄至3%
- **[2026-12-31] 12月31日散户拥挤度指数年终收官：切勿追高高位央国企红利股，解析资产荒下红利资产定价锚（最新投研语料增量规则）**: 原 改写时间：2026-12-31 17:11 **真实立场**：`mixed` — 作者明确警示切勿盲目追高前期涨幅过大的央国企红利股，认为红利板块后续估值需以10年期国债收益率走势为定价锚辩证看待；同时对目前浮亏约5%的创业板、科创板及已扭亏为盈的设备板块维持自动定投配置；作者持仓中创业板、科创板浮亏收窄至5%左右，设备板块重新实现盈利，后续采取自动定投策略
