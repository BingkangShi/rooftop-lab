---
name: rooftop-official-strategy-skill-7-newest
title: "RoofTop官方推荐策略skill-7-newest"
base_skill_name: "rooftop-official-strategy-skill-7-original"
version_tag: "20261229_0300"
description: Multimodal triple-aligned strategy compilation (Visual Cues + Logical Triggers + 量化算子 Python Operators) orchestrated via 分层能力树 recursive capability tree (Financial Statement Forensics, Forward PE Implied Years, Retail Crowding (L1-L5) & Dividend-Tech Barbell).
version: "2.3.0-20261229_0300"
architecture: "财报基本面 · 分层财报排雷树与确定性规则执行"
pit_cutoff: "2026-09-15"
compiled_units_count: 6
updated_at: "2026-12-29 03:00:17+08:00"
reasoning_effort: "xhigh"
thinking_mode: "enabled"
backtest_policy: "client_side_only"
---

## 1. 分层能力树 Recursive Capability Tree (`L1 Domain -> L2 Cluster -> L3 Atomic Node`)

- **`L1_Fundamental_Forensics`**
  - **`L2_Earnings_Quality_Restoration`** -> `L3_DeductNP_FX_And_QoQ_Validator`
  - **`L2_BalanceSheet_SupplyChain_Audit`** -> `L3_Inventory_Prepaid_And_ChannelStuffing_Gate`
- **`L1_Valuation_Modeling`**
  - **`L2_Expectation_Gap_And_Implied_Years`** -> `L3_ForwardPE_Overdraft_Calculator`
- **`L1_Market_Microstructure_Sentiment`**
  - **`L2_Retail_Crowding_And_Institutional_Flow`** -> `L3_ChiveIndex_L1L5_And_ETF_Fingerprint`
- **`L1_Portfolio_Risk_Management`**
  - **`L2_Dividend_Tech_Barbell`** -> `L3_CSI_Dividend_10Y_Channel_Allocator`
- **`L1_CrossMarket_Sector_Valuation`**
  - **`L2_Cyclicals_And_Financials_Cycle`** -> `L3_Zijin_PE_Band_And_Bank_Migration_Gate`

**Compiled Task Execution DAG**: `F_R01_CORE_PROFIT_AND_FX_RESTORATION` -> `F_R02_FORWARD_PE_IMPLIED_YEARS` -> `F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS` -> `F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT` -> `F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW` -> `F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL`

## 2. 分层决策规则树 Triple-Aligned Executable Units (Visual Cue + Logical Trigger + 量化算子 Operator)

### 2.1 [F_R01_CORE_PROFIT_AND_FX_RESTORATION] 扣非归母净利还原、汇兑损益剔除与单季环比真伪淡季鉴别法
- **Capability Path**: `L1_Fundamental_Forensics / L2_Earnings_Quality_Restoration / L3_DeductNP_FX_And_QoQ_Validator`
- **(1) Visual / Chart & Table Cue**: 单季利润瀑布拆解图：归母净利 -> 剔除非经常性损益 -> 加回汇兑损失 -> 还原核心主业经营利润，并叠加过去6个单季度QoQ环比柱状图
- **(2) Explicit Logical Trigger Condition**: `IF Reported_Net_Profit_YoY diverges from Deduct_Net_Profit_QoQ OR |FX_Gain_Loss / Net_Profit| >= 10%`
- **(3) Deterministic `量化算子` Python Calculator (`calc_fx_restored_core_profit`)**:
```python
def calc_fx_restored_core_profit(deduct_np: float, prev_deduct_np: float, fx_loss: float = 0.0, prev_q4_deduct_np: float = 1.0) -> dict:
    restored_np = round(deduct_np + fx_loss, 4)
    reported_yoy = round((deduct_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    restored_yoy = round((restored_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    two_quarter_deterioration = (prev_q4_deduct_np <= 0) and (restored_yoy < 0)
    fx_false_drop = (reported_yoy < -15.0) and (restored_yoy > 10.0) and (not two_quarter_deterioration)
    return {'restored_np': restored_np, 'reported_yoy_pct': reported_yoy, 'restored_yoy_pct': restored_yoy, 'fx_false_drop': fx_false_drop, 'two_quarter_deterioration': two_quarter_deterioration}
```
- **Verified 量化算子 Execution Trace**: `Input={'deduct_np': 4.2, 'prev_deduct_np': 5.0, 'fx_loss': 1.6, 'prev_q4_deduct_np': 3.1}` -> `Output={'restored_np': 5.8, 'reported_yoy_pct': -16.0, 'restored_yoy_pct': 16.0, 'fx_false_drop': True, 'two_quarter_deterioration': False}`
- **Invalidation Condition**: 下一份正式财报披露显示单季扣非净利环比转正且经营现金流同步改善

### 2.2 [F_R02_FORWARD_PE_IMPLIED_YEARS] 商业模式顶格PE上限锚定与“市值隐含预期透支年限”倒推法
- **Capability Path**: `L1_Valuation_Modeling / L2_Expectation_Gap_And_Implied_Years / L3_ForwardPE_Overdraft_Calculator`
- **(1) Visual / Chart & Table Cue**: 市值隐含利润阶梯对比图：当前市值除以上限PE倒推的利润红线 vs T+1/T+2/T+3滚动三年盈利预测柱状图，直观标注透支年限（Implied Overdraft Years）
- **(2) Explicit Logical Trigger Condition**: `IF Implied_Overdraft_Years >= 2.5 OR Current_PE_TTM >= 1.45 * Business_Model_Cap_PE`
- **(3) Deterministic `量化算子` Python Calculator (`calc_forward_pe_implied_years`)**:
```python
def calc_forward_pe_implied_years(market_cap: float, current_annual_profit: float, cap_pe: float, cagr_assumed: float = 0.35) -> dict:
    import math
    required_profit = round(market_cap / max(cap_pe, 1.0), 4)
    current_pe = round(market_cap / max(current_annual_profit, 1e-6), 2)
    ratio = max(required_profit / max(current_annual_profit, 1e-6), 0.1)
    implied_years = round(math.log(ratio) / math.log(1.0 + max(cagr_assumed, 0.05)), 2) if ratio > 1.0 else 0.0
    overdraft_alert = (implied_years >= 2.5) or (current_pe >= cap_pe * 1.45)
    return {'current_pe': current_pe, 'cap_pe': cap_pe, 'required_profit': required_profit, 'implied_years': implied_years, 'overdraft_alert': overdraft_alert}
```
- **Verified 量化算子 Execution Trace**: `Input={'market_cap': 1500.0, 'current_annual_profit': 18.0, 'cap_pe': 35.0, 'cagr_assumed': 0.35}` -> `Output={'current_pe': 83.33, 'cap_pe': 35.0, 'required_profit': 42.8571, 'implied_years': 2.89, 'overdraft_alert': True}`
- **Invalidation Condition**: 估值回调使 Implied_Years 回落至 1.0 年以内，或已披露单季扣非利润环比加速突破买方预期上限

### 2.3 [F_R03_BALANCE_SHEET_INVENTORY_PREPAID_FORENSICS] 资产负债表先行排雷：“存货+预付款双验证”与“上游原厂vs下游模组/渠道压货切割法”
- **Capability Path**: `L1_Fundamental_Forensics / L2_BalanceSheet_SupplyChain_Audit / L3_Inventory_Prepaid_And_ChannelStuffing_Gate`
- **(1) Visual / Chart & Table Cue**: 四象限矩阵图：横轴为存货与预付款环比增速，纵轴为经营现金流/净利润比值（OCF/NP），右上角为“锁产能真景气”，右下角为“高价补库/渠道压货爆雷区”
- **(2) Explicit Logical Trigger Condition**: `IF (Is_Upstream_Bottleneck AND Inventory_QoQ_Delta >= 15% AND Prepaid_QoQ_Delta >= 20% AND OCF_To_NP >= 0.75) OR (Not_Upstream AND Inventory_Days_Delta >= 12% AND OCF_To_NP < 0.70)`
- **(3) Deterministic `量化算子` Python Calculator (`calc_inventory_prepaid_forensic_score`)**:
```python
def calc_inventory_prepaid_forensic_score(inv_days_delta_pct: float, prepaid_ratio_delta_pct: float, ocf_to_np: float, is_upstream_fab_or_chip: bool) -> dict:
    supply_chain_lock_bull = is_upstream_fab_or_chip and (prepaid_ratio_delta_pct >= 20.0) and (ocf_to_np >= 0.75)
    channel_stuffing_landmine = (not is_upstream_fab_or_chip) and (inv_days_delta_pct >= 12.0) and (ocf_to_np < 0.70)
    return {'supply_chain_lock_bull': supply_chain_lock_bull, 'channel_stuffing_landmine': channel_stuffing_landmine, 'ocf_to_np': round(ocf_to_np, 3)}
```
- **Verified 量化算子 Execution Trace**: `Input={'inv_days_delta_pct': 18.5, 'prepaid_ratio_delta_pct': -4.0, 'ocf_to_np': 0.52, 'is_upstream_fab_or_chip': False}` -> `Output={'supply_chain_lock_bull': False, 'channel_stuffing_landmine': True, 'ocf_to_np': 0.52}`
- **Invalidation Condition**: 下游终端真实动销加速带动存货周转天数环比下降且净现比恢复至 0.90 以上

### 2.4 [F_R04_CHIVE_INDEX_L1_L5_AND_ETF_FINGERPRINT] 散户五级分层“韭菜拥挤度指数（L1+L2浓度）”与宽基ETF放量托底三项指纹对账
- **Capability Path**: `L1_Market_Microstructure_Sentiment / L2_Retail_Crowding_And_Institutional_Flow / L3_ChiveIndex_L1L5_And_ETF_Fingerprint`
- **(1) Visual / Chart & Table Cue**: 六维拥挤度热力雷达图叠加宽基ETF 15日均量5倍爆量脉冲柱状图，以及指数价格下行与PE上行的剪刀差背离图
- **(2) Explicit Logical Trigger Condition**: `IF Sector_Chive_Concentration >= 72% OR (Price_Drawdown < -15% AND Index_PE_Delta > 0 AND ETF_Shares_At_Peak) OR (Broad_ETF_Vol_Ratio_15D >= 5.0)`
- **(3) Deterministic `量化算子` Python Calculator (`calc_chive_crowding_and_etf_fingerprint`)**:
```python
def calc_chive_crowding_and_etf_fingerprint(ret_10d_pct: float, turnover_ratio_15d: float, broad_etf_vol_ratio_15d: float, official_signal: bool = False) -> dict:
    chive_l1_l2_pct = min(92.0, max(20.0, round(45.0 + 1.8 * ret_10d_pct + 12.0 * (turnover_ratio_15d - 1.0), 1)))
    overcrowded_sell = chive_l1_l2_pct >= 72.0
    washed_out_buy = chive_l1_l2_pct <= 40.0
    national_team_score = (1 if official_signal else 0) + (1 if broad_etf_vol_ratio_15d >= 5.0 else 0) + (1 if ret_10d_pct <= -4.0 else 0)
    return {'chive_l1_l2_pct': chive_l1_l2_pct, 'overcrowded_sell': overcrowded_sell, 'washed_out_buy': washed_out_buy, 'national_team_fingerprint_score': national_team_score}
```
- **Verified 量化算子 Execution Trace**: `Input={'ret_10d_pct': 14.0, 'turnover_ratio_15d': 1.65, 'broad_etf_vol_ratio_15d': 1.2, 'official_signal': False}` -> `Output={'chive_l1_l2_pct': 78.0, 'overcrowded_sell': True, 'washed_out_buy': False, 'national_team_fingerprint_score': 0}`
- **Invalidation Condition**: 成分股真实盈利预测拐头向上修复分母EPS，或宽基ETF连续多日确认5倍放量净申购

### 2.5 [F_R05_DIVIDEND_10Y_CHANNEL_AND_TECH_SEESAW] 高股息红利十年4%年化对数平行通道分位数与“红利—科技跷跷板”杠铃动态配比
- **Capability Path**: `L1_Portfolio_Risk_Management / L2_Dividend_Tech_Barbell / L3_CSI_Dividend_10Y_Channel_Allocator`
- **(1) Visual / Chart & Table Cue**: 十年对数平行通道分位图：标注 0.0 下轨线、0.5 中枢线与 1.0 上轨线，副图显示红利/科技相对强弱跷跷板
- **(2) Explicit Logical Trigger Condition**: `IF Dividend_Channel_Percentile <= 0.25 (Accumulate Zone) OR Dividend_Channel_Percentile >= 0.75 (Trim Zone) OR (Dividend_Channel_Percentile <= 0.25 AND Tech_Chive_Concentration >= 72%)`
- **(3) Deterministic `量化算子` Python Calculator (`calc_dividend_channel_and_barbell_weights`)**:
```python
def calc_dividend_channel_and_barbell_weights(div_channel_pos: float, tech_val_percentile: float, chive_pct: float) -> dict:
    channel_pos = round(max(0.0, min(1.0, div_channel_pos)), 3)
    div_cheap = channel_pos <= 0.25
    tech_overheated = (tech_val_percentile >= 0.80) or (chive_pct >= 72.0)
    if div_cheap and tech_overheated:
        div_w, tech_w, regime = 0.70, 0.30, 'defensive_dividend_overweight'
    elif (not div_cheap) and (tech_val_percentile <= 0.35) and (chive_pct <= 42.0):
        div_w, tech_w, regime = 0.30, 0.70, 'offensive_tech_overweight'
    else:
        div_w, tech_w, regime = 0.50, 0.50, 'balanced_barbell'
    return {'channel_pos': channel_pos, 'div_cheap': div_cheap, 'tech_overheated': tech_overheated, 'dividend_weight': div_w, 'tech_weight': tech_w, 'regime': regime}
```
- **Verified 量化算子 Execution Trace**: `Input={'div_channel_pos': 0.14, 'tech_val_percentile': 0.86, 'chive_pct': 76.5}` -> `Output={'channel_pos': 0.14, 'div_cheap': True, 'tech_overheated': True, 'dividend_weight': 0.7, 'tech_weight': 0.3, 'regime': 'defensive_dividend_overweight'}`
- **Invalidation Condition**: 高股息成分股分红率发生结构性下修（整体股息率跌破无风险利率+200bps）

### 2.6 [F_R06_CYCLICAL_ZIJIN_COAL_BANK_REVERSAL] 上游周期资源（产量指引×实时大宗均价动态前瞻PE通道）与银行股反转三信号核验
- **Capability Path**: `L1_CrossMarket_Sector_Valuation / L2_Cyclicals_And_Financials_Cycle / L3_Zijin_PE_Band_And_Bank_Migration_Gate`
- **(1) Visual / Chart & Table Cue**: 双线归一化拟合图：底层大宗商品净值曲线 vs 上游资源股净值曲线，叠加动态前瞻PE 10x下轨与12x上轨色带
- **(2) Explicit Logical Trigger Condition**: `IF (Upstream_Miner_Forward_PE < 10.2 AND Miner_vs_Commodity_Spread_20D <= 2.0%) OR (Upstream_Miner_Forward_PE > 12.2 AND Miner_vs_Commodity_Spread_20D >= 8.0%) OR Bank_Three_Reversal_Signals_Met`
- **(3) Deterministic `量化算子` Python Calculator (`calc_cyclical_and_bank_valuation_gate`)**:
```python
def calc_cyclical_and_bank_valuation_gate(forward_pe: float, stock_vs_gold_spread_20d: float, bank_npl_2q_down: bool = False, bank_nim_stable: bool = False, bank_rev_2q_pos: bool = False) -> dict:
    miner_undervalued = (forward_pe < 10.2) and (stock_vs_gold_spread_20d <= 2.0)
    miner_overheated = (forward_pe > 12.2) and (stock_vs_gold_spread_20d >= 8.0)
    bank_true_reversal = bank_npl_2q_down and bank_nim_stable and bank_rev_2q_pos
    return {'zijin_undervalued': miner_undervalued, 'zijin_overheated': miner_overheated, 'bank_true_reversal': bank_true_reversal}
```
- **Verified 量化算子 Execution Trace**: `Input={'forward_pe': 9.6, 'stock_vs_gold_spread_20d': -1.2, 'bank_npl_2q_down': True, 'bank_nim_stable': True, 'bank_rev_2q_pos': True}` -> `Output={'zijin_undervalued': True, 'zijin_overheated': False, 'bank_true_reversal': True}`
- **Invalidation Condition**: 挂钩大宗商品价格破位下跌导致矿企动态前瞻利润下修，或银行贷款不良迁徙率重新抬头

## 3. 情景记忆 Hard-Case Designer Consolidations

- **`MEM_F_01` (Q1 Earnings Drop: FX Translation Loss vs Two-Quarter Operational Decay)**:
  - **Consolidated Rule**: Always add back itemized FX losses to Q1 deduct-non-recurring net profit AND inspect prior Q4 single-quarter deduct NP before labeling a drop as 'Q1 seasonality'.
  - **Pruned Misconception**: Pruned blind dip-buying on Q1 earnings misses without prior Q4 single-quarter cross-checking.
- **`MEM_F_02` (Offshore Tech Platform Index 'Cheaper on Price, More Expensive on PE' Value Trap)**:
  - **Consolidated Rule**: When index price falls but constituent earnings revisions cause weighted PE to rise above its 25x business-model ceiling while retail ETF shares hit all-time highs, block contrarian bottom-fishing.
  - **Pruned Misconception**: Pruned price-only drawdown buying on platform indices without checking denominator EPS erosion.

## 5. 每日最新投研规则增量快照 (`20261229_0300` · 截止 `2026-12-29`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（财报基本面 · 分层财报排雷树与确定性规则执行）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-7-original` -> 最新每日更新版 `rooftop-official-strategy-skill-7-newest`（版本标识 `20261229_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-29 03:00:17+08:00`
- **语料参考水位线**: 新增文档 `2` 篇（参考窗口 `2` 篇 + 已预提炼结构化方法 `0` 条）

### 5.1 最新投研语料增量规则
- **[2026-12-28 / 长鑫存储1260H清单移除事件]**: L0总控路由=事件驱动/合规政策子模块；L1=半导体/涉军清单事件；L2=事件影响分级算子：触发条件=美国国防部官方公告确认CXMT从第1260H节涉军企业清单移除；量化阈值=可验证新增商业订单/营收增量证据数量=0（原文未披露增量数字）时，事件影响系数=低，维持中性配置，不因行政移除追高；失效边界=若后续出现可验证的实质性经营增量证据，则重新评估并上调影响等级。

- **[2026-12-28 / 缩量恐慌与国家队逆周期]**: L0总控路由=市场情绪/流动性子模块；L1=A股大盘择时；L2=缩量恐慌算子：当前全市场日均成交额=1.13万亿元，测算极致悲观水平=1.13×(1-20%)=0.904万亿元；触发条件=日均成交额≤1.13万亿元且距0.904万亿元仍有≥20%下行空间，判定为缩量恐慌区间，执行定投/逆周期分批而非追涨；确认条件=国家队累计持仓规模≥1万亿元；失效边界=日均成交额回升至1.13万亿元上方且国家队持仓规模停止增长或出现净卖出迹象。

- **[2026-12-28 / 年底机构停止操作与1月量能修复]**: L0总控路由=流动性/季节性子模块；L1=机构行为；L2=季节性量能阈值算子：触发条件=12月底险资与机构停止积极操作且日均成交额≤1.13万亿元；量化阈值=以12月底日均成交额为基准，预期次年1月成交量缓解；失效边界=次年1月日均成交额未高于12月底基准，或机构继续净卖出，则取消1月量能缓解预期。

- **[2026-12-28 / 散户恐慌情绪与长期定投]**: L0总控路由=情绪/行为子模块；L1=投资者情绪；L2=情绪-仓位算子：触发条件=散户恐慌情绪浓厚且市场处于极致缩量区间（日均成交额≤1.13万亿元，距0.904万亿元极致悲观水平≤20%空间）；长期立场=看多并执行定投；量化阈值=不因恐慌情绪加杠杆，定投仓位按既有计划执行；失效边界=若放量下跌且国家队累计持仓规模不再增长，则暂停定投加码。

- **[2026-12-28] 长鑫存储（CXMT）从美国国防部涉军企业清单移除事件评述（最新投研语料增量规则）**: **反讽判定**：直述（无明显反讽） 长鑫存储科技股份有限公司（CXMT）已获美国国防部副部长决定，从第1260H节清单中移除；长鑫存储科技股份有限公司（CXMT）已获美国国防部副部长决定，将其从近期在联邦公告中发布的第1260H节（涉军企业）清单中正式移除
- **[2026-12-28] 2026年12月28日市场简评：缩量恐慌情绪与国家队动向分析（最新投研语料增量规则）**: 根据测算，当前日均成交量1.13万亿，距离极致悲观水平仍有20%的下行空间；国家队持续进行逆周期买入，累计持仓规模已突破万亿元，重点加仓顺序为：沪深300指数 > 科创50指数 > 创业板指数；经测算，当前市场成交量为1.13万亿元，对比924行情启动时约6900亿元的规模，以及924前一个月日均5663亿元的成交量，当前市场距离极致悲观的预期点位仍有20%的空间
