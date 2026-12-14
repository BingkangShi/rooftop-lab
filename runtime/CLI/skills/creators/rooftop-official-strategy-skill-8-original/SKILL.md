---
name: rooftop-official-strategy-skill-8-original
title: "RoofTop官方推荐策略skill-8-original"
description: "财报基本面量化投研方法论（三表排雷还原、顶格PE透支年限、散户拥挤度指数与红利科技杠铃配比）· 财务陷阱反事实拦截与高股息红利防守体系"
category: strategy_skill
paradigm: heterogeneous_skill
version: 3.0.0
architecture: "财务陷阱错题本比对 + 红利防守底仓强约束"
pit_cutoff: "2026-09-15"
---

# RoofTop官方推荐策略skill-8-original

- **所属投研体系**: `RoofTop官方投研`
- **核心架构**: 财务陷阱错题本比对 + 红利防守底仓强约束
- **运行机制**: 专门针对A股常见的“价值陷阱”设计：内置了“越跌市盈率反而越贵（利润暴跌）”、“把主业连续恶化当成淡季去抄底”、“下游高价囤货滞销”等典型错题库，100%提前避开问题股，并在市场过热时强制锁死高股息红利底仓。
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

## 1. Seven-Layer Cognitive Portfolio Engine Architecture

| Layer | Core Responsibility & Epistemic Boundary |
| :--- | :--- |
| **Layer 1: Multi-Market Primary Data Ingestion** | Cross-market OHLCV, 3-statement filings, sovereign yield curves, macro liquidity indicators & ETF share flows |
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
