---
name: rooftop-official-strategy-skill-3-original
title: "RoofTop官方推荐策略skill-3-original"
description: "宏观跨资产量化投研方法论（宏观利率拆解、存量流动性监控、实物贵金属、能源成本通道与全天候组合配比）· 三级分层能力树与确定性算子执行体系"
category: strategy_skill
paradigm: heterogeneous_skill
version: 3.0.0
architecture: "三级分层决策树 + 确定性量化规则执行"
pit_cutoff: "2026-09-15"
---

# RoofTop官方推荐策略skill-3-original

- **所属投研体系**: `RoofTop官方投研`
- **核心架构**: 三级分层决策树 + 确定性量化规则执行
- **运行机制**: 把复杂的宏观投资拆成“先看大环境 → 再选大类资产 → 最后按固定公式算买卖点”三步走。所有买卖阈值都固化为清晰的数学规则，不靠临时主观拍脑袋，对高确定性机会重点加码。
- **确定性算子库**: [`operators/strategy_operators.py`](operators/strategy_operators.py)
- **回测执行源码**: [`generated_strategy.py`](generated_strategy.py)

## 0. 分层子模块与算子路由索引

- [`subskills/L1_01_Macro_Liquidity.md`](subskills/L1_01_Macro_Liquidity.md) — L1 领域子 Skill · 宏观长端利率拆解与美元存量流动性抽水监控
- [`subskills/L1_02_Commodities_PreciousMetals_Energy.md`](subskills/L1_02_Commodities_PreciousMetals_Energy.md) — L1 领域子 Skill · 实物贵金属央行底与原油边际生产成本三段论
- [`subskills/L1_03_TechRotation_And_20_40_40_Portfolio.md`](subskills/L1_03_TechRotation_And_20_40_40_Portfolio.md) — L1 领域子 Skill · 科技硬件向现金流应用轮动与 20/40/40 全天候仓位铁律
- [`subskills/L2_M_R01_US10Y_3FACTOR.md`](subskills/L2_M_R01_US10Y_3FACTOR.md) — L2 算子子 Skill · 10Y美债三因子拆解与期限溢价紧缩门 (M_R01)
- [`subskills/L2_M_R02_LIQUIDITY_DRAIN_TRIAD.md`](subskills/L2_M_R02_LIQUIDITY_DRAIN_TRIAD.md) — L2 算子子 Skill · 美元流动性三方抢钱与准备金枯竭检测器 (M_R02)
- [`subskills/L2_M_R03_GOLD_CB_FLOOR.md`](subskills/L2_M_R03_GOLD_CB_FLOOR.md) — L2 算子子 Skill · 实物黄金央行托底背离与2Y利率拐点扳机 (M_R03)
- [`subskills/L2_M_R04_WTI_SHALE_BAND.md`](subskills/L2_M_R04_WTI_SHALE_BAND.md) — L2 算子子 Skill · 原油边际生产成本带与通胀反噬三段论 (M_R04)
- [`subskills/L2_M_R05_SEMI_THREE_AXES.md`](subskills/L2_M_R05_SEMI_THREE_AXES.md) — L2 算子子 Skill · 高Beta半导体三板斧与云软件现金流轮动 (M_R05)
- [`subskills/L2_M_R06_PORTFOLIO_20_40_40.md`](subskills/L2_M_R06_PORTFOLIO_20_40_40.md) — L2 算子子 Skill · 全天候 20/40/40 跨资产配置与三档成本止损门 (M_R06)

## 1. Hierarchical Capability Tree (`L1 Domain -> L2 Cluster -> L3 Atomic Node`)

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

## 2. Triple-Aligned Executable Units (Visual Cue + Logical Trigger + Quantitative Operator)

### 2.1 [M_R01_US10Y_3FACTOR] 10Y美债名义利率三因子拆解与期限溢价紧缩预警
- **Capability Path**: `L1_Macro_Liquidity / L2_UST_Yield_Decomposition / L3_ThreeFactor_TermPremium_Gate`
- **(1) Visual / Chart & Table Cue**: 双轴折线图：10Y名义收益率与10Y Breakeven通胀预期出现张口发散（喇叭口背离），10Y TIPS实际利率同步突破滚动分位上轨
- **(2) Explicit Logical Trigger Condition**: `IF US10Y_Nominal_20D_Delta > 0 AND 10Y_Breakeven_20D_Delta <= 0 AND (US10Y_TIPS_Real + Term_Premium) / US10Y_Nominal >= 0.45`
- **(3) Deterministic Python Quantitative Operator (`calc_us10y_three_factor_regime`)**:
```python
def calc_us10y_three_factor_regime(nominal_10y: float, tips_10y: float, breakeven_10y: float) -> dict:
    implied_breakeven = round(nominal_10y - tips_10y, 4)
    term_premium = round(nominal_10y - tips_10y - breakeven_10y, 4)
    real_plus_tp_share = round((tips_10y + term_premium) / max(nominal_10y, 1e-6), 4)
    tightening_alert = (real_plus_tp_share >= 0.45) and (term_premium >= 0.15)
    return {'implied_breakeven': implied_breakeven, 'term_premium': term_premium, 'real_plus_tp_share': real_plus_tp_share, 'tightening_alert': tightening_alert}
```
- **Verified Operator Execution Trace**: `Input={'nominal_10y': 4.55, 'tips_10y': 2.15, 'breakeven_10y': 2.1}` -> `Output={'implied_breakeven': 2.4, 'term_premium': 0.3, 'real_plus_tp_share': 0.5385, 'tightening_alert': True}`
- **Invalidation Condition**: 央行启动实质性扩表(QE)或收益率曲线控制(YCC)压制长端实际利率与期限溢价

### 2.2 [M_R02_LIQUIDITY_DRAIN_TRIAD] 美元存量流动性“三方抢钱”机制与准备金枯竭预警
- **Capability Path**: `L1_Macro_Liquidity / L2_Fed_BalanceSheet_Plumbing / L3_Triad_Liquidity_Drain_Detector`
- **(1) Visual / Chart & Table Cue**: 堆叠面积图：ON RRP 缓冲层归零后，TGA 抽水直接穿透至银行准备金红线，伴随高Beta科技指数高位双头背离
- **(2) Explicit Logical Trigger Condition**: `IF ON_RRP_Buffer_Ratio <= 0.05 AND TGA_Rebuild_Delta > 0 AND CentralBank_Assets_Slope <= 0`
- **(3) Deterministic Python Quantitative Operator (`calc_usd_net_liquidity_drain`)**:
```python
def calc_usd_net_liquidity_drain(walcl_bn: float, tga_bn: float, on_rrp_bn: float, prev_net_liq_bn: float) -> dict:
    net_liq_bn = round(walcl_bn - tga_bn - on_rrp_bn, 2)
    delta_pct = round((net_liq_bn - prev_net_liq_bn) / max(abs(prev_net_liq_bn), 1.0) * 100.0, 3)
    rrp_exhausted = (on_rrp_bn / max(walcl_bn, 1.0)) <= 0.03
    triad_squeeze = rrp_exhausted and (delta_pct < -1.0)
    return {'net_liquidity_bn': net_liq_bn, 'delta_pct': delta_pct, 'rrp_exhausted': rrp_exhausted, 'triad_squeeze': triad_squeeze}
```
- **Verified Operator Execution Trace**: `Input={'walcl_bn': 6720.0, 'tga_bn': 840.0, 'on_rrp_bn': 95.0, 'prev_net_liq_bn': 5910.0}` -> `Output={'net_liquidity_bn': 5785.0, 'delta_pct': -2.115, 'rrp_exhausted': True, 'triad_squeeze': True}`
- **Invalidation Condition**: 央行重启扩表或财政账户大幅释放存款补充银行准备金

### 2.3 [M_R03_GOLD_CB_FLOOR_AND_2Y_PIVOT] 实物贵金属央行托底背离识别与短端利率/期限利差主升浪扳机
- **Capability Path**: `L1_Commodities_PreciousMetals / L2_Sovereign_Gold_Demand / L3_CentralBank_Floor_And_2Y_Pivot`
- **(1) Visual / Chart & Table Cue**: 对比面积与K线图：黄金ETF持仓量柱状图连续4周下行，但黄金日K线在60日均线支撑位反复收出长下影线，同时10Y-2Y利差曲线向上拐头
- **(2) Explicit Logical Trigger Condition**: `IF (Gold_ETF_Flow_Delta_4W < 0 AND Gold_Close >= 0.985 * Gold_MA60) OR (Short_2Y_Yield_10D_Slope <= -0.05 AND Spread_10Y_2Y_10D_Delta >= 0.04)`
- **(3) Deterministic Python Quantitative Operator (`calc_gold_cb_floor_and_curve_trigger`)**:
```python
def calc_gold_cb_floor_and_curve_trigger(gold_close: float, gold_ma60: float, us2y_delta_10d: float, spread_10y2y_delta_10d: float, etf_flow_delta: float = -1.0) -> dict:
    cb_floor_resilience = (etf_flow_delta <= 0) and (gold_close >= 0.985 * gold_ma60)
    curve_bull_steepening = (us2y_delta_10d <= -0.05) and (spread_10y2y_delta_10d >= 0.04)
    signal_score = (0.55 if cb_floor_resilience else 0.0) + (0.45 if curve_bull_steepening else 0.0)
    return {'cb_floor_resilience': cb_floor_resilience, 'curve_bull_steepening': curve_bull_steepening, 'signal_score': round(signal_score, 3)}
```
- **Verified Operator Execution Trace**: `Input={'gold_close': 4520.0, 'gold_ma60': 4550.0, 'us2y_delta_10d': -0.08, 'spread_10y2y_delta_10d': 0.06, 'etf_flow_delta': -2.4}` -> `Output={'cb_floor_resilience': True, 'curve_bull_steepening': True, 'signal_score': 1.0}`
- **Invalidation Condition**: 贵金属基准收盘有效跌破MA60支撑区（下破后反抽不过再次下杀，非单针探底插针）且短端实际利率继续创出滚动新高

### 2.4 [M_R04_WTI_SHALE_FLOOR_AND_HORMUZ_NONLINEAR] 原油边际生产成本带锚定与地缘供给冲击非线性传导三段论
- **Capability Path**: `L1_Commodities_Energy / L2_Geopolitics_Crude_Transmission / L3_WTI_ThreeBand_And_Hormuz_Filter`
- **(1) Visual / Chart & Table Cue**: 三段式归一化成本通道图：1.0x边际成本绿色底仓带、1.08x成本/MA20红色波段止损线、1.30x成本橙色通胀反噬止盈带
- **(2) Explicit Logical Trigger Condition**: `IF Crude_To_Marginal_Cost_Ratio <= 1.05 (Cost Floor) OR (Inventory_Drawdown AND Price >= MA20 AND Crude_To_Marginal_Cost_Ratio in [1.08, 1.28]) OR Crude_To_Marginal_Cost_Ratio >= 1.30`
- **(3) Deterministic Python Quantitative Operator (`calc_wti_three_band_regime`)**:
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
- **Verified Operator Execution Trace**: `Input={'wti_price': 68.5, 'ma20': 70.2}` -> `Output={'cost_ratio': 1.007, 'band': 'shale_cost_floor', 'oil_action': 'accumulate_base', 'equity_impact': 'neutral'}`
- **Invalidation Condition**: 原油收盘有效跌破波段止损阈值（Price < MA20 且跌破 1.08 倍边际成本线）或主产国大幅增产改变供给曲线

### 2.5 [M_R05_SEMI_THREE_AXES_AND_CLOUD_ROTATION] 科技产业链“高资本开支硬件向现金流应用轮动”与高Beta硬件风控三板斧
- **Capability Path**: `L1_CrossMarket_Equities / L2_AI_SupplyChain_Rotation / L3_Semi_ThreeAxes_And_Cloud_Shift`
- **(1) Visual / Chart & Table Cue**: 相对强弱比值图（Downstream_Cloud / Upstream_Hardware Ratio）底部金叉向上，同时上游硬件指数日线/周线在60日前高附近呈现双顶量能背离
- **(2) Explicit Logical Trigger Condition**: `IF Hardware_Index_Upside_To_60D_High <= 4.0% AND Software_Cloud_vs_Hardware_20D_Spread >= +2.0%`
- **(3) Deterministic Python Quantitative Operator (`calc_semi_three_axes_risk_gate`)**:
```python
def calc_semi_three_axes_risk_gate(semi_close: float, semi_high_60d: float, semi_ret_20d: float, cloud_ret_20d: float) -> dict:
    upside_room_pct = round((semi_high_60d - semi_close) / max(semi_close, 1e-6) * 100.0, 2)
    poor_reward_risk = upside_room_pct <= 4.0 and semi_ret_20d > 8.0
    cloud_outperforming = (cloud_ret_20d - semi_ret_20d) >= 2.0
    trigger_three_axes = poor_reward_risk or (cloud_outperforming and semi_ret_20d > 0)
    return {'upside_room_pct': upside_room_pct, 'poor_reward_risk': poor_reward_risk, 'cloud_outperforming': cloud_outperforming, 'trigger_three_axes': trigger_three_axes}
```
- **Verified Operator Execution Trace**: `Input={'semi_close': 12450.0, 'semi_high_60d': 12680.0, 'semi_ret_20d': 11.2, 'cloud_ret_20d': 14.5}` -> `Output={'upside_room_pct': 1.85, 'poor_reward_risk': True, 'cloud_outperforming': True, 'trigger_three_axes': True}`
- **Invalidation Condition**: 上游硬件板块估值与拥挤度充分回调出清（回落至MA60支撑且盈亏比空间 > 15%）且新一轮资本开支增速上修

### 2.6 [M_R06_PORTFOLIO_20_40_40_DISCIPLINE] 宏观全天候 20/40/40 跨品类分散配置与三档成本铁血止损纪律
- **Capability Path**: `L1_Portfolio_Risk_Management / L2_AllWeather_Allocation_And_StopLoss / L3_20_40_40_And_ThreeTier_Cost_Gate`
- **(1) Visual / Chart & Table Cue**: 投资组合风险敞口雷达图与回撤熔断阶梯图：贵金属20% + 行业权益40% + 宽基/国债现金40%，标注底仓锁仓线与波段硬止损线
- **(2) Explicit Logical Trigger Condition**: `ALWAYS_ACTIVE_PORTFOLIO_GATE: Single_Sector_Weight <= 40% AND Tactical_Position_Has_Hard_Stop == True`
- **(3) Deterministic Python Quantitative Operator (`calc_macro_portfolio_allocation`)**:
```python
def calc_macro_portfolio_allocation(tightening_alert: bool, gold_signal: float, semi_risk_alert: bool) -> dict:
    gold_w = 0.25 if gold_signal >= 0.5 else 0.20
    sector_eq_w = 0.20 if (tightening_alert or semi_risk_alert) else 0.40
    broad_bond_cash_w = round(1.0 - gold_w - sector_eq_w, 4)
    return {'gold_weight': gold_w, 'sector_etf_weight': sector_eq_w, 'broad_and_bond_cash_weight': broad_bond_cash_w, 'weights_sum': round(gold_w + sector_eq_w + broad_bond_cash_w, 4)}
```
- **Verified Operator Execution Trace**: `Input={'tightening_alert': True, 'gold_signal': 0.85, 'semi_risk_alert': True}` -> `Output={'gold_weight': 0.25, 'sector_etf_weight': 0.2, 'broad_and_bond_cash_weight': 0.55, 'weights_sum': 1.0}`
- **Invalidation Condition**: 仅当宏观流动性扩张与行业估值出清共振时，允许将国债/现金防守仓位适度向宽基与主线权益倾斜

## 3. Historical Scenario Consolidations

- **`MEM_M_01` (Western Gold ETF Outflow vs Sovereign Central-Bank 60D MA Floor Divergence)**:
  - **Consolidated Rule**: When Western Gold ETFs show multi-week outflows yet physical gold holds within 1.5% of its 60D MA (Price / MA60 >= 0.985), classify as sovereign central-bank accumulation floor; prohibit shorting.
  - **Pruned Misconception**: Pruned naive rule that equates Gold ETF outflows with immediate price breakdown.
- **`MEM_M_02` (Geopolitical Shipping Chokepoint Spike vs Asian Manufacturing USD Squeeze)**:
  - **Consolidated Rule**: Distinguish restock-driven crude rallies (1.08 <= Crude_To_Marginal_Cost_Ratio <= 1.25) from prolonged shipping blockades (> 1.35x marginal cost) that starve Asian exporters of USD liquidity and break oil-gold positive correlation.
  - **Pruned Misconception**: Pruned linear extrapolation of crude prices during late-cycle demand slowdowns.
