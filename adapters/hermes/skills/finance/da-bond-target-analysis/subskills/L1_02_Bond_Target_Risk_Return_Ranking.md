# L1 子技能 02：债基与固收标的综合评分、净值收益、最大回撤与风格属性对比排名

- **所属异构 Skill**：`da-bond-target-analysis`（债基与固收利率期限结构及底层穿透数据分析 Skill）
- **绑定底层算子**：[../operators/bond_target_ops.py](../operators/bond_target_ops.py)（`rank`）

---

## 1. 四维加权固收稳健评分体系（`composite_score`）

不同于股票追求高弹性，固收资产作为全天候组合（如 `20/40/40` 架构中的 40% 安全垫）首要职责是 **在极端股市大跌或流动性冲击时绝不同步爆雷**。因此 `composite_score`（0–100 分）严格按照以下四维权重合成（见 `score_breakdown`）：

$$\text{Composite} = 0.30 \times \text{Yield} + 0.25 \times \text{DrawdownControl} + 0.30 \times \text{CreditPenetration} + 0.15 \times \text{LeverageLiquidity}$$

1. **收益效率分（`yield_score`，权重 30%）**：
   综合评估 `return_20d_pct`、`return_60d_pct`、`return_120d_pct`、`return_1y_pct` 与 `annualized_return_pct`。
2. **回撤与波动控制分（`drawdown_control_score`，权重 25%）**：
   考核近 1 年最大回撤 `max_drawdown_pct`、近 3 年最大回撤 `max_drawdown_3y_pct`、年化波动率 `annualized_volatility_pct` 以及 `sharpe_ratio`、`calmar_ratio`。
3. **底层信用穿透洁净度分（`credit_penetration_score`，权重 30%）**：
   对纯国债/政策性金融债与 AAA 同业存单赋予最高洁净分；对含有银行永续债/二级资本债、低等级信用债或权益/高溢价转债暴露的标的按敞口比例扣减信用风险分。
4. **杠杆与规模流动性分（`leverage_liquidity_score`，权重 15%）**：
   考核基金合并规模 `scale_yi_cny`（防范巨额赎回冲击与清盘风险）及杠杆率 `leverage_ratio_pct`（公募开放式纯债常规法定上限 140%，杠杆过高在资金面收紧时面临正回购融资成本倒挂风险）。

---

## 2. 久期与利率敏感度量化指标

每只入选固收标的均附带利率因子回归特征：
- **`estimated_duration_years`（估算有效久期，年）**：反映利率每平行移动 `100 bps` 对组合净值的近似价格弹性；
- **`rate_sensitivity_beta` 与 `rate_corr_10y`**：标的净值收益率相对 `CNGB.10Y` 收益率变动的历史敏感度系数与相关系数（纯长端利率债通常呈强负相关 `corr < -0.70`，即国债收益率下行时净值显著上涨；而含股二级债基可能呈现正相关，在股熊债牛时削弱对冲效果）。

---

## 3. 多维排序与纯利率安全底仓过滤

在 [../operators/bond_target_ops.py](../operators/bond_target_ops.py) 的 `rank` 子命令中：
- 支持 `--sort-by` 按 `composite`（综合稳健分）、`return_1y`（近1年收益）、`sharpe`（夏普比率）、`calmar`（卡玛比率）、`max_drawdown`（最小回撤控制）、`duration`（久期由长到短）、`credit_penetration`（信用穿透洁净度）排序；
- 支持 `--pure-rate-only` 开关：一键剔除任何包含次级/永续债、股票或可转债敞口的混合品种，仅输出 100% 纯利率债/政金债/存单底仓标的。
