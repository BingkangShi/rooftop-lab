---
name: rooftop-strategy-3-newest-10k-517520
title: "RoofTop官方推荐策略skill-3-newest（1万本金·2000元517520黄金股ETF起点）"
category: strategy_skill
tags: ["黄金股底仓"]
tag_en: "gold-etf-base"
forked_from_official: "rooftop-official-strategy-skill-3-newest-official"
base_skill_name: "rooftop-official-strategy-skill-3-newest"
version_tag: "20261207_0300"
description: "完整照抄RoofTop Lab官方推荐策略 skill-3-newest（版本 20261207_0300 · 三级分层决策树 + 确定性量化规则执行），将初始账户起点锚定为 10,000 元 RMB（已持有 2,000 元 517520 黄金股ETF永赢 [20.0%] + 8,000 元可用现金 [80.0%]）。"
version: "2.3.0-20261207_0300-user-10k-517520"
architecture: "三级分层决策树 + 确定性量化规则执行（1万本金·20%黄金股ETF实盘起点）"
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

> **策略克隆声明（本机用户域专属）**：本策略 **100% 完整照抄** RoofTop Lab官方推荐 **`RoofTop官方推荐策略skill-3-newest`**（版本 `20261207_0300` · 三级分层决策树 + 确定性量化规则执行）的全部 L0 总控路由、3 个 L1 领域模块、6 个 L2 确定性量化算子与每日最新投研语料增量规则，**仅将账户与持仓起点（`t = 0`）修改为您当前的真实持仓状态**。

| 初始账户字段 | 参数设定值 | 执行与风控约束说明 |
| :--- | :--- | :--- |
| **账户初始总资金 (`initial_capital_cny`)** | `¥10,000.00` (`10,000 RMB`) | 本机用户域策略标准起步本金基准 |
| **起点已持仓标的 (`t = 0` Initial Holding)** | `517520`（**黄金股ETF永赢**） | 初始持仓市值 **`¥2,000.00`**，占总资金权重 **`20.00%` (`0.20`)** |
| **起点可用现金 (`t = 0` Initial Cash)** | **`¥8,000.00`** | 占总资金权重 **`80.00%` (`0.80`)**，作为待建仓与轮动安全垫资金 |
| **起点底仓承接机制 (`517520` Binding)** | `M_R03 + M_R06 (20/40/40)` | 天然契合本策略 `M_R06` 全天候 `20% 贵金属/黄金 + 40% 行业科技ETF + 40% 宽基与国债现金` 的 `20%` 黄金标准底仓，并受 `M_R03` MA60 韧性门与 `6.5%` 波段硬止损保护；剩余 `8,000` 元现金按严格因果（无未来函数）节奏切入 `skill-3-newest` 目标组合 |

## 1. 分层能力树 Recursive Capability Tree (`L1 Domain -> L2 Cluster -> L3 Atomic Node`)

- **`L1_Macro_Liquidity`**
  - **`L2_UST_Yield_Decomposition`** -> `L3_ThreeFactor_TermPremium_Gate`
  - **`L2_Fed_BalanceSheet_Plumbing`** -> `L3_Triad_Liquidity_Drain_Detector`
- **`L1_Commodities_PreciousMetals`**
  - **`L2_Sovereign_Gold_Demand`** -> `L3_CentralBank_Floor_And_2Y_Pivot`
- **`L1_Commodities_Energy`**
  - **`L2_Geopolitics_Crude_Transmission`** -> `L3_WTI_ThreeBand_And_Hormuz_Filter`
- **`L1_CrossMarket_Equities`**
  - **`L2_AI_SupplyChain_Rotation`** -> `L3_Semi_ThreeAxes_And_Cloud_Shift`
- **`L1_Portfolio_Risk_Management`**
  - **`L2_AllWeather_Allocation_And_StopLoss`** -> `L3_20_40_40_And_ThreeTier_Cost_Gate`

**Compiled Task Execution DAG**: `M_R01_US10Y_3FACTOR` -> `M_R02_LIQUIDITY_DRAIN_TRIAD` -> `M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT` -> `M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR` -> `M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION` -> `M_R06_PORTFOLIO_20_40_40_DISCIPLINE`

## 2. 分层决策规则树 Triple-Aligned Executable Units (Visual Cue + Logical Trigger + 量化算子 Operator)

### 2.1 [M_R01_US10Y_3FACTOR] 10Y美债名义利率三因子拆解与期限溢价紧缩预警
- **Capability Path**: `L1_Macro_Liquidity / L2_UST_Yield_Decomposition / L3_ThreeFactor_TermPremium_Gate`
- **(1) Visual / Chart & Table Cue**: 双轴折线图：10Y名义收益率与10Y Breakeven通胀预期出现张口发散（喇叭口背离），10Y TIPS实际利率同步突破滚动分位上轨
- **(2) Explicit Logical Trigger Condition**: `IF US10Y_Nominal_20D_Delta > 0 AND 10Y_Breakeven_20D_Delta <= 0 AND (US10Y_TIPS_Real + Term_Premium) / US10Y_Nominal >= 0.45`
- **(3) Deterministic `量化算子` Python Calculator (`calc_us10y_three_factor_regime`)**:
```python
def calc_us10y_three_factor_regime(nominal_10y: float, tips_10y: float, breakeven_10y: float) -> dict:
    implied_breakeven = round(nominal_10y - tips_10y, 4)
    term_premium = round(nominal_10y - tips_10y - breakeven_10y, 4)
    real_plus_tp_share = round((tips_10y + term_premium) / max(nominal_10y, 1e-6), 4)
    tightening_alert = (real_plus_tp_share >= 0.45) and (term_premium >= 0.15)
    return {'implied_breakeven': implied_breakeven, 'term_premium': term_premium, 'real_plus_tp_share': real_plus_tp_share, 'tightening_alert': tightening_alert}
```
- **Verified 量化算子 Execution Trace**: `Input={'nominal_10y': 4.55, 'tips_10y': 2.15, 'breakeven_10y': 2.1}` -> `Output={'implied_breakeven': 2.4, 'term_premium': 0.3, 'real_plus_tp_share': 0.5385, 'tightening_alert': True}`
- **Invalidation Condition**: 央行启动实质性扩表(QE)或收益率曲线控制(YCC)压制长端实际利率与期限溢价

### 2.2 [M_R02_LIQUIDITY_DRAIN_TRIAD] 美元存量流动性“三方抢钱”机制与准备金枯竭预警
- **Capability Path**: `L1_Macro_Liquidity / L2_Fed_BalanceSheet_Plumbing / L3_Triad_Liquidity_Drain_Detector`
- **(1) Visual / Chart & Table Cue**: 堆叠面积图：ON RRP 缓冲层归零后，TGA 抽水直接穿透至银行准备金红线，伴随高Beta科技指数高位双头背离
- **(2) Explicit Logical Trigger Condition**: `IF ON_RRP_Buffer_Ratio <= 0.05 AND TGA_Rebuild_Delta > 0 AND CentralBank_Assets_Slope <= 0`
- **(3) Deterministic `量化算子` Python Calculator (`calc_usd_net_liquidity_drain`)**:
```python
def calc_usd_net_liquidity_drain(walcl_bn: float, tga_bn: float, on_rrp_bn: float, prev_net_liq_bn: float) -> dict:
    net_liq_bn = round(walcl_bn - tga_bn - on_rrp_bn, 2)
    delta_pct = round((net_liq_bn - prev_net_liq_bn) / max(abs(prev_net_liq_bn), 1.0) * 100.0, 3)
    rrp_exhausted = (on_rrp_bn / max(walcl_bn, 1.0)) <= 0.03
    triad_squeeze = rrp_exhausted and (delta_pct < -1.0)
    return {'net_liquidity_bn': net_liq_bn, 'delta_pct': delta_pct, 'rrp_exhausted': rrp_exhausted, 'triad_squeeze': triad_squeeze}
```
- **Verified 量化算子 Execution Trace**: `Input={'walcl_bn': 6720.0, 'tga_bn': 840.0, 'on_rrp_bn': 95.0, 'prev_net_liq_bn': 5910.0}` -> `Output={'net_liquidity_bn': 5785.0, 'delta_pct': -2.115, 'rrp_exhausted': True, 'triad_squeeze': True}`
- **Invalidation Condition**: 央行重启扩表或财政账户大幅释放存款补充银行准备金

### 2.3 [M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT] 实物贵金属央行托底背离识别与短端利率/期限利差主升浪扳机
- **Capability Path**: `L1_Commodities_PreciousMetals / L2_Sovereign_Gold_Demand / L3_CentralBank_Floor_And_2Y_Pivot`
- **(1) Visual / Chart & Table Cue**: 对比面积与K线图：黄金ETF持仓量柱状图连续4周下行，但黄金日K线在60日均线支撑位反复收出长下影线，同时10Y-2Y利差曲线向上拐头
- **(2) Explicit Logical Trigger Condition**: `IF (Gold_ETF_Flow_Delta_4W < 0 AND Gold_Close >= 0.985 * Gold_MA60) OR (Short_2Y_Yield_10D_Slope <= -0.05 AND Spread_10Y_2Y_10D_Delta >= 0.04)`
- **(3) Deterministic `量化算子` Python Calculator (`calc_gold_cb_floor_and_curve_trigger`)**:
```python
def calc_gold_cb_floor_and_curve_trigger(gold_close: float, gold_ma60: float, us2y_delta_10d: float, spread_10y2y_delta_10d: float, etf_flow_delta: float = -1.0) -> dict:
    cb_floor_resilience = (etf_flow_delta <= 0) and (gold_close >= 0.985 * gold_ma60)
    curve_bull_steepening = (us2y_delta_10d <= -0.05) and (spread_10y2y_delta_10d >= 0.04)
    signal_score = (0.55 if cb_floor_resilience else 0.0) + (0.45 if curve_bull_steepening else 0.0)
    return {'cb_floor_resilience': cb_floor_resilience, 'curve_bull_steepening': curve_bull_steepening, 'signal_score': round(signal_score, 3)}
```
- **Verified 量化算子 Execution Trace**: `Input={'gold_close': 4520.0, 'gold_ma60': 4550.0, 'us2y_delta_10d': -0.08, 'spread_10y2y_delta_10d': 0.06, 'etf_flow_delta': -2.4}` -> `Output={'cb_floor_resilience': True, 'curve_bull_steepening': True, 'signal_score': 1.0}`
- **Invalidation Condition**: 贵金属基准收盘有效跌破MA60支撑区（下破后反抽不过再次下杀，非单针探底插针）且短端实际利率继续创出滚动新高

### 2.4 [M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR] 原油边际生产成本带锚定与地缘供给冲击非线性传导三段论
- **Capability Path**: `L1_Commodities_Energy / L2_Geopolitics_Crude_Transmission / L3_WTI_ThreeBand_And_Hormuz_Filter`
- **(1) Visual / Chart & Table Cue**: 三段式归一化成本通道图：1.0x边际成本绿色底仓带、1.08x成本/MA20红色波段止损线、1.30x成本橙色通胀反噬止盈带
- **(2) Explicit Logical Trigger Condition**: `IF Crude_To_Marginal_Cost_Ratio <= 1.05 (Cost Floor) OR (Inventory_Drawdown AND Price >= MA20 AND Crude_To_Marginal_Cost_Ratio in [1.08, 1.28]) OR Crude_To_Marginal_Cost_Ratio >= 1.30`
- **(3) Deterministic `量化算子` Python Calculator (`calc_wti_three_band_regime`)**:
```python
def calc_wti_three_band_regime(wti_price: float, ma20: float, marginal_cost: float = 68.0) -> dict:
    cost_ratio = round(wti_price / max(marginal_cost, 1e-6), 3)
    if cost_ratio <= 1.06:
        band, action, eq_impact = 'shale_cost_floor', 'accumulate_base', 'neutral'
    elif 1.08 <= cost_ratio < 1.28 and wti_price >= ma20:
        band, action, eq_impact = 'restock_breakout', 'hold_with_hard_stop', 'mild_headwind'
    elif cost_ratio >= 1.28:
        band, action, eq_impact = 'supply_shock_overheat', 'take_profit_trim', 'equity_compression'
    else:
        band, action, eq_impact = 'stop_triggered_neutral', 'cut_tactical_keep_base', 'neutral'
    return {'cost_ratio': cost_ratio, 'band': band, 'oil_action': action, 'equity_impact': eq_impact}
```
- **Verified 量化算子 Execution Trace**: `Input={'wti_price': 68.5, 'ma20': 70.2}` -> `Output={'cost_ratio': 1.007, 'band': 'shale_cost_floor', 'oil_action': 'accumulate_base', 'equity_impact': 'neutral'}`
- **Invalidation Condition**: 原油收盘有效跌破波段止损阈值（Price < MA20 且跌破 1.08 倍边际成本线）或主产国大幅增产改变供给曲线

### 2.5 [M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION] 科技产业链“高资本开支硬件向现金流应用轮动”与高Beta硬件风控三板斧
- **Capability Path**: `L1_CrossMarket_Equities / L2_AI_SupplyChain_Rotation / L3_Semi_ThreeAxes_And_Cloud_Shift`
- **(1) Visual / Chart & Table Cue**: 相对强弱比值图（Downstream_Cloud / Upstream_Hardware Ratio）底部金叉向上，同时上游硬件指数日线/周线在60日前高附近呈现双顶量能背离
- **(2) Explicit Logical Trigger Condition**: `IF Hardware_Index_Upside_To_60D_High <= 4.0% AND Software_Cloud_vs_Hardware_20D_Spread >= +2.0%`
- **(3) Deterministic `量化算子` Python Calculator (`calc_semi_three_axes_risk_gate`)**:
```python
def calc_semi_three_axes_risk_gate(semi_close: float, semi_high_60d: float, semi_ret_20d: float, cloud_ret_20d: float) -> dict:
    upside_room_pct = round((semi_high_60d - semi_close) / max(semi_close, 1e-6) * 100.0, 2)
    poor_reward_risk = upside_room_pct <= 4.0 and semi_ret_20d > 8.0
    cloud_outperforming = (cloud_ret_20d - semi_ret_20d) >= 2.0
    trigger_three_axes = poor_reward_risk or (cloud_outperforming and semi_ret_20d > 0)
    return {'upside_room_pct': upside_room_pct, 'poor_reward_risk': poor_reward_risk, 'cloud_outperforming': cloud_outperforming, 'trigger_three_axes': trigger_three_axes}
```
- **Verified 量化算子 Execution Trace**: `Input={'semi_close': 12450.0, 'semi_high_60d': 12680.0, 'semi_ret_20d': 11.2, 'cloud_ret_20d': 14.5}` -> `Output={'upside_room_pct': 1.85, 'poor_reward_risk': True, 'cloud_outperforming': True, 'trigger_three_axes': True}`
- **Invalidation Condition**: 上游硬件板块估值与拥挤度充分回调出清（回落至MA60支撑且盈亏比空间 > 15%）且新一轮资本开支增速上修

### 2.6 [M_R06_PORTFOLIO_20_40_40_DISCIPLINE] 宏观全天候 20/40/40 跨品类分散配置与三档成本铁血止损纪律
- **Capability Path**: `L1_Portfolio_Risk_Management / L2_AllWeather_Allocation_And_StopLoss / L3_20_40_40_And_ThreeTier_Cost_Gate`
- **(1) Visual / Chart & Table Cue**: 投资组合风险敞口雷达图与回撤熔断阶梯图：贵金属20% + 行业权益40% + 宽基/国债现金40%，标注底仓锁仓线与波段硬止损线
- **(2) Explicit Logical Trigger Condition**: `ALWAYS_ACTIVE_PORTFOLIO_GATE: Single_Sector_Weight <= 40% AND Tactical_Position_Has_Hard_Stop == True`
- **(3) Deterministic `量化算子` Python Calculator (`calc_macro_portfolio_allocation`)**:
```python
def calc_macro_portfolio_allocation(tightening_alert: bool, gold_signal: float, semi_risk_alert: bool) -> dict:
    gold_w = 0.25 if gold_signal >= 0.5 else 0.20
    sector_eq_w = 0.20 if (tightening_alert or semi_risk_alert) else 0.40
    broad_bond_cash_w = round(1.0 - gold_w - sector_eq_w, 4)
    return {'gold_weight': gold_w, 'sector_etf_weight': sector_eq_w, 'broad_and_bond_cash_weight': broad_bond_cash_w, 'weights_sum': round(gold_w + sector_eq_w + broad_bond_cash_w, 4)}
```
- **Verified 量化算子 Execution Trace**: `Input={'tightening_alert': True, 'gold_signal': 0.85, 'semi_risk_alert': True}` -> `Output={'gold_weight': 0.25, 'sector_etf_weight': 0.2, 'broad_and_bond_cash_weight': 0.55, 'weights_sum': 1.0}`
- **Invalidation Condition**: 仅当宏观流动性扩张与行业估值出清共振时，允许将国债/现金防守仓位适度向宽基与主线权益倾斜

## 3. 情景记忆 Hard-Case Designer Consolidations

- **`MEM_M_01` (Western Gold ETF Outflow vs Sovereign Central-Bank 60D MA Floor Divergence)**:
  - **Consolidated Rule**: When Western Gold ETFs show multi-week outflows yet physical gold holds within 1.5% of its 60D MA (Price / MA60 >= 0.985), classify as sovereign central-bank accumulation floor; prohibit shorting.
  - **Pruned Misconception**: Pruned naive rule that equates Gold ETF outflows with immediate price breakdown.
- **`MEM_M_02` (Geopolitical Shipping Chokepoint Spike vs Asian Manufacturing USD Squeeze)**:
  - **Consolidated Rule**: Distinguish restock-driven crude rallies (1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25) from prolonged shipping blockades (> 1.35x marginal cost) that starve Asian exporters of USD liquidity and break oil-gold positive correlation.
  - **Pruned Misconception**: Pruned linear extrapolation of crude prices during late-cycle demand slowdowns.

## 5. 每日最新投研规则增量快照 (`20261207_0300` · 截止 `2026-12-07`)

- **投研更新引擎**: `RoofTop官方投研更新引擎`（宏观跨资产 · 分层决策树与确定性规则执行）
- **策略研发团队**: `RoofTop官方投研`
- **版本演进关系**: 基线策略 `rooftop-official-strategy-skill-3-original` -> 最新每日更新版 `rooftop-official-strategy-skill-3-newest`（版本标识 `20261207_0300`）
- **更新模型与思考强度**: `quant-rule-compiler` · 思考强度 `xhigh (thinking=enabled)`
- **回测执行说明**: 数据后端仅执行每日策略规则增量更新与归档；策略回测由客户端用户在客户端回测沙箱中自主执行。
- **更新时间 (北京时间)**: `2026-12-07 03:00:23+08:00`
- **语料参考水位线**: 新增文档 `0` 篇（参考窗口 `6` 篇 + 已预提炼结构化方法 `12` 条）

### 5.1 最新投研语料增量规则
- **[2026-10-02] 通过通胀就业数据、MOVE与CTA仓位判断2年期美债利率回调风险（已核验结构化方法）**: 执行步骤：观察PCE、就业等数据是否弱于预期。 -> 若数据弱于预期，判断加息预期下降、2年期国债利率可能下跌。 -> 观察MOVE美债波动率指数是否偏高，以评估2年期国债利率回调可能性。 -> 观察高盛债券CTA的10年期美债空头头寸是否拉满；若经济数据不支持高利率，判断CTA反转可能推动债券价格上涨、利率下跌。；失效边界：未说明。
- **[2026-09-29] 地产股仓位管理（已核验结构化方法）**: 执行步骤：目前用5%的仓位布局地产公司的股票。 -> 如果股价大幅回调，考虑把5%的仓位扩大至10%以下。 -> 没有大幅回调，就不考虑扩大仓位。；失效边界：未说明。
- **[2026-09-29] 长期布局地产股的选股规则（已核验结构化方法）**: 执行步骤：如果想长期布局地产股，只买国资和央企。；失效边界：未说明。
- **[2026-09-29] 地产股布局与仓位管理（已核验结构化方法）**: 执行步骤：区分地产股与房价，不把布局地产股视为看多房价。 -> 长期布局地产股时只买国资和央企。 -> 当前用5%的仓位布局地产公司股票。 -> 若股价大幅回调，考虑把5%的仓位扩大至10%以下；没有大幅回调则不扩大仓位。；失效边界：没有大幅回调，就不考虑扩大仓位；作者未说明其他失效条件。。
- **[2026-09-29] 黄金与金矿股风险控制（已核验结构化方法）**: 执行步骤：在COMEX黄金期货价格逼近4800、10年期与2年期美债利差已回调时，采取保守策略，不激进、不追高。 -> 对追高金矿股且成本较高者，考虑止盈一部分。 -> 对成本较低者，继续等待市场选择方向。；失效边界：未说明；作者仅给出成本高低和是否追高的条件。。
- **[2026-11-23] 现在是黄仁勋的“日后招安”？（最新投研语料增量规则）**: 当党争全面渗透股市，周末就成了必须躲避的风险；“秋后祭旗，日后招安”，现在走到了“招安”这一步
- **[2026-10-11] 估值水平 vs 盈利预期，市场风险，关注下周走势，美元指数，半导体，黄金 (2-3)（最新投研语料增量规则）**: 未来一周尤其周一至周四较为关键，美国CPI与上证3741、COMEX黄金4259及科创/SOXX回踩共同决定短期方向；上证跌破3741应降低3600以上仓位并关注3600支撑；黄金统一以COMEX/纽约金口径分析，中长期基本面偏看好且处于筑底阶段，但短期受CPI和美元指数扰动
- **[2026-10-09] 估值水平 VS 盈利预期，市场风险，美元指数，半导体，黄金 (1-2)（最新投研语料增量规则）**: OpenAI年化收入显著低于媒体口径，引发美股、美债利率与美元指数同跌，显示市场主线是美债、美股与企业债三方争夺资金；AI盈利不及预期会压跌美股，并推动机构买入美债、压低名义与实际利率；2026年主要杀美股估值，2027年可能转向杀盈利预期
